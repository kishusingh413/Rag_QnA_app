from typing import Any, Optional

import numpy as np
from rank_bm25 import BM25Okapi

from .models import Document, Embedding


def hybrid_rank_chunks(
    query_text: str,
    query_embedding: Optional[Any],
    chunks: list[dict],
    alpha: float = 0.5,
    top_k: int = 8,
) -> list[dict]:
    """
    Rank a list of chunk dicts ({text, embedding, ...}) using BM25 + cosine similarity.
    Gracefully degrades to BM25-only if embeddings are missing.
    """
    if not chunks:
        return []

    tokenized_corpus = [(chunk.get("text") or "").lower().split() for chunk in chunks]
    # Guard against empty token lists for BM25Okapi
    if not any(tokenized_corpus):
        return chunks[:top_k]

    bm25 = BM25Okapi(tokenized_corpus)
    query_tokens = (query_text or "").lower().split()
    bm25_scores = np.array(bm25.get_scores(query_tokens), dtype=float)
    if np.max(bm25_scores) > 0:
        bm25_scores = bm25_scores / np.max(bm25_scores)

    has_query_vec = query_embedding is not None
    if has_query_vec:
        q_vec = np.array(query_embedding, dtype=float)
        q_norm = np.linalg.norm(q_vec)
    else:
        q_vec = None
        q_norm = 0.0

    cosine_scores = np.zeros(len(chunks), dtype=float)
    any_chunk_vec = False
    if has_query_vec and q_norm > 0:
        for idx, chunk in enumerate(chunks):
            c_emb = chunk.get("embedding")
            if c_emb is None:
                continue
            c_vec = np.array(c_emb, dtype=float)
            if c_vec.shape != q_vec.shape:
                continue
            c_norm = np.linalg.norm(c_vec)
            if c_norm > 0:
                cosine_scores[idx] = float(np.dot(c_vec, q_vec) / (c_norm * q_norm + 1e-8))
                any_chunk_vec = True

    if any_chunk_vec and np.max(cosine_scores) > 0:
        cosine_scores = np.maximum(cosine_scores, 0.0)
        cosine_scores = cosine_scores / np.max(cosine_scores)
        hybrid_scores = alpha * bm25_scores + (1.0 - alpha) * cosine_scores
    else:
        hybrid_scores = bm25_scores

    limit = min(top_k, len(chunks))
    ranked_indices = np.argsort(hybrid_scores)[::-1][:limit]
    results = []
    for idx in ranked_indices:
        item = dict(chunks[idx])
        item["score"] = round(float(hybrid_scores[idx]), 4)
        results.append(item)
    return results


def retrieve_documents(
    query_text: str,
    query_embedding: Optional[Any],
    alpha: float = 0.5,
    top_k: int = 10,
    document_ids: Optional[list[int]] = None,
) -> list[Document]:
    """
    Retrieve the top-k most relevant Document records using Hybrid Search (BM25 + cosine similarity).
    """
    doc_query = Document.query
    if document_ids is not None:
        if not document_ids:
            return []
        doc_query = doc_query.filter(Document.id.in_(document_ids))

    documents = doc_query.all()
    if not documents:
        return []

    doc_map = {doc.id: doc for doc in documents}
    embeddings_rows = (
        Embedding.query.filter(Embedding.document_id.in_(list(doc_map.keys())))
        .with_entities(Embedding.document_id, Embedding.embedding)
        .all()
    )
    emb_map = {doc_id: emb for doc_id, emb in embeddings_rows}

    chunks = [
        {
            "document_id": doc.id,
            "text": doc.content or "",
            "embedding": emb_map.get(doc.id),
        }
        for doc in documents
    ]
    ranked = hybrid_rank_chunks(query_text, query_embedding, chunks, alpha=alpha, top_k=top_k)
    return [doc_map[item["document_id"]] for item in ranked if item["document_id"] in doc_map]
