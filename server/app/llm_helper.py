import os
from typing import Any, Optional

from flask import current_app


PLACEHOLDER_PREFIXES = ("your_", "sk-your", "placeholder", "changeme")


def get_openai_api_key() -> str:
    try:
        key = current_app.config.get("OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY", "")
    except RuntimeError:
        key = os.getenv("OPENAI_API_KEY", "")
    cleaned = (key or "").strip()
    if not cleaned or cleaned.lower().startswith(PLACEHOLDER_PREFIXES):
        return ""
    return cleaned


def has_usable_openai_key() -> bool:
    return bool(get_openai_api_key())


def synthesize_rag_answer(
    question: str,
    retrieved_items: list[dict[str, Any]],
    history: Optional[list[dict[str, str]]] = None,
    mode: str = "document",
) -> dict[str, Any]:
    """
    Generate an answer from retrieved context. Uses OpenAI when a valid OPENAI_API_KEY is configured,
    and otherwise returns a structured deterministic summary from the top retrieved chunks.
    """
    if not retrieved_items:
        empty_msg = (
            "No matching data was found across the connected data sources for your question."
            if mode == "database"
            else "No relevant passages were found in the selected documents."
        )
        return {"answer": empty_msg, "used_llm": False}

    api_key = get_openai_api_key()
    context_blocks = []
    for idx, item in enumerate(retrieved_items[:6], start=1):
        label = item.get("source_label") or item.get("title") or f"Source {idx}"
        title = item.get("title") or label
        text = (item.get("text") or "")[:1800]
        context_blocks.append(f"[{idx}] {label} — {title}\n{text}")
    context_str = "\n\n---\n\n".join(context_blocks)

    if api_key:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)
            model_name = current_app.config.get("OPENAI_CHAT_MODEL", "gpt-4o-mini")
            system_prompt = (
                "You are a helpful data & RAG assistant. Answer the user's question strictly using "
                "the retrieved schema, sample rows, S3 object snippets, or document excerpts below. "
                "Cite which source/table/collection/file supports each point. If the retrieved context "
                "does not contain enough data to answer fully, state clearly what is visible and what is missing."
            )
            messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
            if history:
                for msg in history[-6:]:
                    if msg.get("role") in {"user", "assistant"} and msg.get("content"):
                        messages.append({"role": msg["role"], "content": msg["content"][:1200]})
            messages.append(
                {
                    "role": "user",
                    "content": f"Question: {question}\n\nRetrieved Context:\n{context_str}",
                }
            )
            resp = client.chat.completions.create(
                model=model_name,
                messages=messages,
                temperature=0.2,
                max_tokens=700,
            )
            answer_text = (resp.choices[0].message.content or "").strip()
            if answer_text:
                return {"answer": answer_text, "used_llm": True}
        except Exception as exc:
            try:
                current_app.logger.warning(f"LLM synthesis unavailable, falling back to retrieval summary: {exc}")
            except RuntimeError:
                pass

    # Deterministic fallback when no LLM API key is configured
    header = (
        "Here are the most relevant matches across your connected data sources:"
        if mode == "database"
        else "Here are the most relevant matches from your selected documents:"
    )
    lines = [header]
    for idx, item in enumerate(retrieved_items[:4], start=1):
        source_label = item.get("source_label")
        title = item.get("title") or f"Match {idx}"
        prefix = f"{source_label} -> {title}" if source_label and source_label != title else title
        snippet = (item.get("text") or "").strip().replace("\r\n", "\n")
        if len(snippet) > 450:
            snippet = snippet[:450].rstrip() + "..."
        score = item.get("score")
        score_str = f" (relevance {score:.2f})" if isinstance(score, (int, float)) else ""
        lines.append(f"\n**{idx}. {prefix}**{score_str}\n{snippet}")

    return {"answer": "\n".join(lines), "used_llm": False}
