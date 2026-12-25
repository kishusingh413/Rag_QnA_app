import os
import time
from typing import Optional

import numpy as np
from dotenv import load_dotenv
from flask import current_app

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

_tokenizer = None
_model = None
_device = None


def _log_error(message: str) -> None:
    try:
        current_app.logger.error(message)
    except RuntimeError:
        pass


def _get_embedding_model():
    """Lazily load and cache the Hugging Face tokenizer and model."""
    global _tokenizer, _model, _device
    if _tokenizer is not None and _model is not None:
        return _tokenizer, _model, _device

    import torch
    from transformers import AutoModel, AutoTokenizer

    _tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
    _model = AutoModel.from_pretrained(MODEL_NAME)
    _device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    _model.to(_device)
    _model.eval()
    return _tokenizer, _model, _device


def generate_embedding(text: str, max_retries: int = 3, delay: int = 1) -> np.ndarray:
    """
    Generate a mean-pooled embedding vector for text using sentence-transformers/all-MiniLM-L6-v2.
    """
    import torch

    for attempt in range(max_retries):
        try:
            tokenizer, model, device = _get_embedding_model()
            inputs = tokenizer(text or "", return_tensors="pt", truncation=True, max_length=512)
            inputs = {k: v.to(device) for k, v in inputs.items()}

            with torch.no_grad():
                outputs = model(**inputs)

            token_embeddings = outputs.last_hidden_state
            attention_mask = inputs["attention_mask"].unsqueeze(-1)
            masked_embeddings = token_embeddings * attention_mask.float()
            summed = torch.sum(masked_embeddings, dim=1)
            summed_mask = torch.clamp(attention_mask.sum(dim=1), min=1e-9)
            mean_embedding = summed / summed_mask
            return mean_embedding.squeeze(0).cpu().numpy()
        except Exception as exc:
            _log_error(f"Embedding generation error: {exc}. Retrying {attempt + 1}/{max_retries}...")
            if attempt + 1 < max_retries:
                time.sleep(delay)

    raise RuntimeError("Failed to generate embedding after multiple attempts.")


def try_generate_embedding(text: str) -> Optional[list[float]]:
    """
    Best-effort wrapper that returns a Python list of floats, or None if embeddings are unavailable.
    """
    if os.getenv("DISABLE_LOCAL_EMBEDDINGS", "").lower() in {"1", "true", "yes"}:
        return None
    try:
        vec = generate_embedding(text, max_retries=1, delay=0)
        return vec.tolist()
    except Exception as exc:
        _log_error(f"Falling back to BM25-only search (embedding unavailable): {exc}")
        return None
