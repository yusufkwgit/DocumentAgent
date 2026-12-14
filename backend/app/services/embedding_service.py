from __future__ import annotations

import hashlib
import logging
import math

from app.core.config import get_settings

logger = logging.getLogger(__name__)
EMBED_DIM = 256


def hash_embed(text: str) -> list[float]:
    vector = [0.0] * EMBED_DIM
    tokens = text.casefold().split()
    if not tokens:
        return vector
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:2], "little") % EMBED_DIM
        vector[index] += 1.0
        index2 = int.from_bytes(digest[2:4], "little") % EMBED_DIM
        vector[index2] += 0.5
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]


def ollama_embed(texts: list[str]) -> list[list[float]] | None:
    settings = get_settings()
    try:
        import httpx
    except ImportError:
        return None
    url = settings.ollama_base_url.rstrip("/") + "/api/embed"
    try:
        with httpx.Client(timeout=settings.llm_timeout_seconds) as client:
            response = client.post(
                url,
                json={"model": settings.ollama_embed_model, "input": texts},
            )
            response.raise_for_status()
            payload = response.json()
            embeddings = payload.get("embeddings")
            if embeddings and len(embeddings) == len(texts):
                return embeddings
    except Exception:
        logger.info("Ollama gömme kullanılamadı; yerel hash gömme devrede.")
    return None


def embed_texts(texts: list[str]) -> tuple[list[list[float]], str]:
    settings = get_settings()
    provider = settings.embedding_provider.lower()
    if provider in {"auto", "ollama"}:
        ollama = ollama_embed(texts)
        if ollama:
            return ollama, "ollama"
        if provider == "ollama":
            return [hash_embed(text) for text in texts], "hash"
    return [hash_embed(text) for text in texts], "hash"
