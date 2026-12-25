import os

import PyPDF2
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required
from werkzeug.utils import secure_filename

from .embeddings import try_generate_embedding
from .models import Document, Embedding, SelectedDocument, db
from .retrieval import retrieve_documents

main = Blueprint("main", __name__)


@main.route("/upload", methods=["POST"])
@jwt_required()
def upload_document():
    user_id = int(get_jwt_identity())

    if "file" not in request.files or not request.files["file"].filename:
        return jsonify({"error": "No selected file"}), 400

    file = request.files["file"]
    filename = secure_filename(file.filename)

    if not filename.lower().endswith(".pdf"):
        return jsonify({"error": "Only PDF files are allowed"}), 400

    upload_folder = current_app.config.get("UPLOAD_FOLDER")
    os.makedirs(upload_folder, exist_ok=True)
    file_path = os.path.join(upload_folder, f"{user_id}_{filename}")

    try:
        file.save(file_path)
    except Exception as exc:
        return jsonify({"error": f"File saving failed: {str(exc)}"}), 500

    try:
        with open(file_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            content = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
    except Exception as exc:
        return jsonify({"error": f"Failed to read file: {str(exc)}"}), 500

    title = request.form.get("title", filename)
    document = Document(user_id=user_id, title=title, content=content, file_path=file_path)
    db.session.add(document)
    db.session.commit()

    embedding_vector = try_generate_embedding(document.content)
    embedding_entry = Embedding(document_id=document.id, embedding=embedding_vector or [])
    db.session.add(embedding_entry)
    db.session.commit()

    return (
        jsonify(
            {
                "message": "Document stored successfully",
                "document_id": document.id,
                "title": document.title,
            }
        ),
        201,
    )


@main.route("/documents", methods=["GET"])
@jwt_required()
def get_documents():
    user_id = int(get_jwt_identity())
    documents = Document.query.filter_by(user_id=user_id).order_by(Document.created_at.desc()).all()
    return (
        jsonify(
            [
                {
                    "id": doc.id,
                    "title": doc.title,
                    "created_at": doc.created_at.isoformat() if doc.created_at else None,
                }
                for doc in documents
            ]
        ),
        200,
    )


@main.route("/documents/<int:document_id>", methods=["DELETE"])
@jwt_required()
def delete_document(document_id):
    user_id = int(get_jwt_identity())
    doc = Document.query.filter_by(id=document_id, user_id=user_id).first()
    if not doc:
        return jsonify({"error": "Document not found"}), 404

    Embedding.query.filter_by(document_id=doc.id).delete()
    SelectedDocument.query.filter_by(document_id=doc.id, user_id=user_id).delete()
    if doc.file_path and os.path.exists(doc.file_path):
        try:
            os.remove(doc.file_path)
        except OSError:
            pass

    db.session.delete(doc)
    db.session.commit()
    return jsonify({"message": "Document deleted successfully"}), 200


@main.route("/select-documents", methods=["POST"])
@jwt_required()
def select_documents():
    user_id = int(get_jwt_identity())
    data = request.get_json()
    if not data or "document_ids" not in data:
        return jsonify({"error": "Document IDs are required"}), 400

    doc_ids = data["document_ids"] or []
    selected_docs = Document.query.filter(Document.user_id == user_id, Document.id.in_(doc_ids)).all()
    if not selected_docs:
        return jsonify({"error": "No valid documents found"}), 404

    SelectedDocument.query.filter_by(user_id=user_id).delete()
    for doc in selected_docs:
        db.session.add(SelectedDocument(user_id=user_id, document_id=doc.id))

    db.session.commit()
    return jsonify({"selected_documents": [doc.id for doc in selected_docs]}), 200


@main.route("/ask", methods=["POST"])
@jwt_required()
def ask_question():
    user_id = int(get_jwt_identity())
    data = request.get_json()
    if not data or not data.get("question"):
        return jsonify({"error": "Question is required"}), 400

    selected_doc_ids = [sd.document_id for sd in SelectedDocument.query.filter_by(user_id=user_id).all()]
    if not selected_doc_ids:
        return jsonify({"error": "No documents selected. Please select documents first."}), 400

    question_embedding = try_generate_embedding(data["question"])
    retrieved_docs = retrieve_documents(
        data["question"],
        question_embedding,
        document_ids=selected_doc_ids,
    )

    if not retrieved_docs:
        return jsonify({"error": "No relevant document found in selected documents"}), 404

    answers = [{"id": doc.id, "title": doc.title, "content": doc.content[:300]} for doc in retrieved_docs]
    return jsonify(answers=answers), 200
