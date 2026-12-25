from datetime import datetime
import json
from typing import Any

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from .db_connectors import (
    SUPPORTED_DB_TYPES,
    derive_source_label,
    detect_source_type,
    execute_readonly_sql,
    format_source_metadata,
    inspect_and_index_source,
)
from .embeddings import try_generate_embedding
from .llm_helper import synthesize_rag_answer
from .models import ChatMessage, ChatSession, Document, SelectedDocument, SessionDataSource, db
from .retrieval import hybrid_rank_chunks, retrieve_documents
from .security import decrypt_secret, encrypt_secret, is_read_only_sql, mask_connection_url

sessions_bp = Blueprint("sessions", __name__)

DEFAULT_SESSION_TITLES = {"New Chat", "New Document Chat", "New DB Chat"}


def _serialize_message(msg: ChatMessage) -> dict[str, Any]:
    return {
        "id": msg.id,
        "session_id": msg.session_id,
        "role": msg.role,
        "content": msg.content,
        "sources_meta": msg.sources_meta or [],
        "created_at": msg.created_at.isoformat() if msg.created_at else None,
    }


def _serialize_session_summary(session: ChatSession) -> dict[str, Any]:
    messages = session.messages or []
    sources = session.sources or []
    last_msg = messages[-1] if messages else None
    return {
        "id": session.id,
        "title": session.title,
        "session_type": session.session_type,
        "document_ids": session.document_ids or [],
        "source_count": len(sources),
        "sources": [
            {
                "id": s.id,
                "source_type": s.source_type,
                "label": s.label,
                "masked_url": s.masked_url,
                "status": s.status,
            }
            for s in sources
        ],
        "message_count": len(messages),
        "last_message_preview": (last_msg.content[:120] if last_msg else None),
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
    }


def _serialize_session_detail(session: ChatSession) -> dict[str, Any]:
    data = _serialize_session_summary(session)
    data["sources"] = [format_source_metadata(s) for s in (session.sources or [])]
    data["messages"] = [_serialize_message(m) for m in (session.messages or [])]
    if session.session_type == "document":
        doc_ids = session.document_ids or []
        docs = Document.query.filter(Document.user_id == session.user_id, Document.id.in_(doc_ids)).all() if doc_ids else []
        data["documents"] = [{"id": d.id, "title": d.title} for d in docs]
    else:
        data["documents"] = []
    return data


def _attach_and_index_source(session: ChatSession, payload: dict[str, Any]) -> SessionDataSource:
    raw_url = (payload.get("url") or "").strip()
    if not raw_url:
        raise ValueError("Connection URL is required.")

    source_type = detect_source_type(raw_url, payload.get("source_type"))
    label = derive_source_label(source_type, raw_url, payload.get("label"))
    credentials = payload.get("credentials") or {}
    if not isinstance(credentials, dict):
        raise ValueError("Credentials must be a JSON object.")

    encrypted_url = encrypt_secret(raw_url)
    masked_url = mask_connection_url(raw_url)
    encrypted_creds = encrypt_secret(json.dumps(credentials)) if credentials else None

    source = SessionDataSource(
        session_id=session.id,
        source_type=source_type,
        label=label,
        encrypted_url=encrypted_url,
        masked_url=masked_url,
        encrypted_credentials=encrypted_creds,
        status="pending",
    )

    try:
        schema_summary, chunks = inspect_and_index_source(source_type, raw_url, credentials)
        source.schema_summary = schema_summary
        source.indexed_chunks = chunks
        source.status = "connected"
        source.error_message = None
        source.last_indexed_at = datetime.utcnow()
    except Exception as exc:
        source.status = "error"
        source.error_message = str(exc)
        source.indexed_chunks = []

    db.session.add(source)
    return source


@sessions_bp.route("/db-types", methods=["GET"])
def list_db_types():
    return jsonify({"db_types": SUPPORTED_DB_TYPES}), 200


@sessions_bp.route("/sessions", methods=["GET"])
@jwt_required()
def list_sessions():
    user_id = int(get_jwt_identity())
    session_type = request.args.get("session_type")

    query = ChatSession.query.filter_by(user_id=user_id)
    if session_type in {"document", "database"}:
        query = query.filter_by(session_type=session_type)

    sessions = query.order_by(ChatSession.updated_at.desc(), ChatSession.id.desc()).all()
    return jsonify({"sessions": [_serialize_session_summary(s) for s in sessions]}), 200


@sessions_bp.route("/sessions", methods=["POST"])
@jwt_required()
def create_session():
    user_id = int(get_jwt_identity())
    data = request.get_json() or {}

    session_type = (data.get("session_type") or "document").strip().lower()
    if session_type not in {"document", "database"}:
        return jsonify({"error": "session_type must be 'document' or 'database'"}), 400

    custom_title = (data.get("title") or "").strip()
    sources_payload = data.get("sources") or []
    document_ids = data.get("document_ids")

    valid_doc_ids: list[int] = []
    if session_type == "document":
        if document_ids is None:
            valid_doc_ids = [sd.document_id for sd in SelectedDocument.query.filter_by(user_id=user_id).all()]
        elif document_ids:
            valid_docs = Document.query.filter(
                Document.user_id == user_id,
                Document.id.in_(document_ids),
            ).all()
            valid_doc_ids = [d.id for d in valid_docs]

    default_title = "New DB Chat" if session_type == "database" else "New Document Chat"
    if not custom_title and session_type == "database" and sources_payload:
        type_names = []
        for item in sources_payload:
            t = detect_source_type(item.get("url", ""), item.get("source_type"))
            if t not in type_names:
                type_names.append(t)
        if type_names:
            default_title = f"DB Chat ({', '.join(type_names[:3])})"

    session = ChatSession(
        user_id=user_id,
        title=(custom_title or default_title)[:255],
        session_type=session_type,
        document_ids=valid_doc_ids if session_type == "document" else None,
    )
    db.session.add(session)
    db.session.flush()

    if session_type == "database" and sources_payload:
        for src_payload in sources_payload:
            if not isinstance(src_payload, dict) or not (src_payload.get("url") or "").strip():
                db.session.rollback()
                return jsonify({"error": "Each source must be an object with a non-empty 'url'."}), 400
            _attach_and_index_source(session, src_payload)

    db.session.commit()
    return jsonify({"session": _serialize_session_detail(session)}), 201


@sessions_bp.route("/sessions/<int:session_id>", methods=["GET"])
@jwt_required()
def get_session(session_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    return jsonify({"session": _serialize_session_detail(session)}), 200


@sessions_bp.route("/sessions/<int:session_id>", methods=["PATCH"])
@jwt_required()
def update_session(session_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    data = request.get_json() or {}
    if "title" in data and (data["title"] or "").strip():
        session.title = data["title"].strip()[:255]

    if session.session_type == "document" and "document_ids" in data:
        req_ids = data["document_ids"] or []
        valid_docs = (
            Document.query.filter(Document.user_id == user_id, Document.id.in_(req_ids)).all()
            if req_ids
            else []
        )
        session.document_ids = [d.id for d in valid_docs]

    session.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"session": _serialize_session_detail(session)}), 200


@sessions_bp.route("/sessions/<int:session_id>", methods=["DELETE"])
@jwt_required()
def delete_session(session_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    db.session.delete(session)
    db.session.commit()
    return jsonify({"message": "Session deleted successfully"}), 200


@sessions_bp.route("/sessions/<int:session_id>/sources", methods=["POST"])
@jwt_required()
def add_session_sources(session_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404
    if session.session_type != "database":
        return jsonify({"error": "Data sources can only be added to 'database' chat sessions."}), 400

    data = request.get_json() or {}
    sources_list = data.get("sources") if isinstance(data.get("sources"), list) else [data]
    if not sources_list or not any((s.get("url") or "").strip() for s in sources_list if isinstance(s, dict)):
        return jsonify({"error": "At least one source with a 'url' is required."}), 400

    added = []
    for src_payload in sources_list:
        try:
            src = _attach_and_index_source(session, src_payload)
            added.append(src)
        except ValueError as exc:
            db.session.rollback()
            return jsonify({"error": str(exc)}), 400

    session.updated_at = datetime.utcnow()
    db.session.commit()
    return (
        jsonify(
            {
                "added_sources": [format_source_metadata(s) for s in added],
                "session": _serialize_session_detail(session),
            }
        ),
        201,
    )


@sessions_bp.route("/sessions/<int:session_id>/sources/<int:source_id>/refresh", methods=["POST"])
@jwt_required()
def refresh_session_source(session_id, source_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    source = SessionDataSource.query.filter_by(id=source_id, session_id=session.id).first()
    if not source:
        return jsonify({"error": "Data source not found"}), 404

    raw_url = decrypt_secret(source.encrypted_url)
    credentials = json.loads(decrypt_secret(source.encrypted_credentials)) if source.encrypted_credentials else {}

    try:
        schema_summary, chunks = inspect_and_index_source(source.source_type, raw_url, credentials)
        source.schema_summary = schema_summary
        source.indexed_chunks = chunks
        source.status = "connected"
        source.error_message = None
        source.last_indexed_at = datetime.utcnow()
    except Exception as exc:
        source.status = "error"
        source.error_message = str(exc)

    session.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"source": format_source_metadata(source)}), 200


@sessions_bp.route("/sessions/<int:session_id>/sources/<int:source_id>", methods=["DELETE"])
@jwt_required()
def delete_session_source(session_id, source_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    source = SessionDataSource.query.filter_by(id=source_id, session_id=session.id).first()
    if not source:
        return jsonify({"error": "Data source not found"}), 404

    db.session.delete(source)
    session.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"message": "Data source removed", "session": _serialize_session_detail(session)}), 200


@sessions_bp.route("/sessions/<int:session_id>/chat", methods=["POST"])
@jwt_required()
def chat_in_session(session_id):
    user_id = int(get_jwt_identity())
    session = ChatSession.query.filter_by(id=session_id, user_id=user_id).first()
    if not session:
        return jsonify({"error": "Session not found"}), 404

    data = request.get_json() or {}
    question = (data.get("question") or data.get("message") or "").strip()
    if not question:
        return jsonify({"error": "Question is required"}), 400

    history = [{"role": m.role, "content": m.content} for m in (session.messages or [])]
    user_msg = ChatMessage(session_id=session.id, role="user", content=question)
    db.session.add(user_msg)

    if session.title in DEFAULT_SESSION_TITLES:
        session.title = question[:70] + ("..." if len(question) > 70 else "")

    question_embedding = try_generate_embedding(question)
    retrieved_items: list[dict[str, Any]] = []
    sources_meta: list[dict[str, Any]] = []

    if session.session_type == "document":
        doc_ids = session.document_ids or [
            sd.document_id for sd in SelectedDocument.query.filter_by(user_id=user_id).all()
        ]
        if not doc_ids:
            db.session.rollback()
            return jsonify({"error": "No documents attached to this session. Select documents first."}), 400

        session.document_ids = doc_ids
        retrieved_docs = retrieve_documents(question, question_embedding, top_k=5, document_ids=doc_ids)
        for doc in retrieved_docs:
            retrieved_items.append(
                {
                    "title": doc.title,
                    "source_label": "PDF Document",
                    "text": doc.content or "",
                }
            )
            sources_meta.append(
                {
                    "kind": "document",
                    "document_id": doc.id,
                    "title": doc.title,
                    "excerpt": (doc.content or "")[:300],
                }
            )
    else:
        sources = session.sources or []
        if not sources:
            db.session.rollback()
            return jsonify({"error": "No database or storage links attached to this session yet."}), 400

        all_chunks: list[dict[str, Any]] = []
        for src in sources:
            for chunk in (src.indexed_chunks or []):
                enriched = dict(chunk)
                enriched["source_id"] = src.id
                enriched["source_type"] = src.source_type
                enriched["source_label"] = src.label
                enriched["masked_url"] = src.masked_url
                all_chunks.append(enriched)

        # If user enters a direct read-only SQL query, execute it safely on SQL sources too
        if is_read_only_sql(question):
            for src in sources:
                if src.source_type in {"postgresql", "mysql", "sqlite", "snowflake", "bigquery", "other"}:
                    try:
                        raw_url = decrypt_secret(src.encrypted_url)
                        rows = execute_readonly_sql(raw_url, src.source_type, question, limit=20)
                        rows_json = json.dumps(rows, default=str)
                        live_item = {
                            "title": f"Live Read-Only Query Result ({src.label})",
                            "source_label": src.label,
                            "source_type": src.source_type,
                            "text": f"Query: {question}\nRows ({len(rows)}):\n{rows_json}",
                            "score": 1.0,
                        }
                        retrieved_items.append(live_item)
                        sources_meta.append(
                            {
                                "kind": "live_sql",
                                "source_id": src.id,
                                "source_type": src.source_type,
                                "source_label": src.label,
                                "title": live_item["title"],
                                "excerpt": rows_json[:400],
                                "score": 1.0,
                            }
                        )
                    except Exception as exc:
                        sources_meta.append(
                            {
                                "kind": "live_sql_error",
                                "source_id": src.id,
                                "source_type": src.source_type,
                                "source_label": src.label,
                                "title": f"Query Error ({src.label})",
                                "excerpt": str(exc),
                            }
                        )

        ranked_chunks = hybrid_rank_chunks(question, question_embedding, all_chunks, alpha=0.5, top_k=6)
        for chunk in ranked_chunks:
            retrieved_items.append(chunk)
            sources_meta.append(
                {
                    "kind": chunk.get("metadata", {}).get("kind", "db_chunk"),
                    "source_id": chunk.get("source_id"),
                    "source_type": chunk.get("source_type"),
                    "source_label": chunk.get("source_label"),
                    "masked_url": chunk.get("masked_url"),
                    "title": chunk.get("title"),
                    "score": chunk.get("score"),
                    "excerpt": (chunk.get("text") or "")[:400],
                }
            )

    synthesis = synthesize_rag_answer(
        question=question,
        retrieved_items=retrieved_items,
        history=history,
        mode=session.session_type,
    )

    assistant_msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=synthesis["answer"],
        sources_meta=sources_meta,
    )
    db.session.add(assistant_msg)
    session.updated_at = datetime.utcnow()
    db.session.commit()

    return (
        jsonify(
            {
                "used_llm": synthesis["used_llm"],
                "user_message": _serialize_message(user_msg),
                "assistant_message": _serialize_message(assistant_msg),
                "session": _serialize_session_summary(session),
            }
        ),
        200,
    )
