from __future__ import annotations

import json
import logging
from typing import Any

from app.core.config import get_settings
from app.schemas.chunk import DocumentChunk, RetrievedChunk
from app.services.embedding_service import embed_texts, hash_embed
from app.services.storage_service import session_processed_dir
from app.utils.text_norm import content_tokens

logger = logging.getLogger(__name__)


def _chunks_path(session_id: str):
    return session_processed_dir(session_id) / "chunks.json"


def save_chunks(session_id: str, chunks: list[DocumentChunk]) -> None:
    path = _chunks_path(session_id)
    path.write_text(
        json.dumps([chunk.model_dump() for chunk in chunks], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_chunks(session_id: str) -> list[DocumentChunk]:
    path = _chunks_path(session_id)
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [DocumentChunk.model_validate(item) for item in payload]


def _lexical_score(query: str, text: str) -> float:
    query_tokens = set(content_tokens(query))
    if not query_tokens:
        return 0.0
    text_tokens = set(content_tokens(text))
    if not text_tokens:
        return 0.0
    overlap = len(query_tokens & text_tokens)
    return overlap / len(query_tokens)


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=False))


def _upsert_chroma(session_id: str, chunks: list[DocumentChunk], embeddings: list[list[float]]) -> None:
    try:
        import chromadb
    except ImportError:
        logger.info("ChromaDB yüklü değil; sözcük tabanlı arama kullanılacak.")
        return
    try:
        client = chromadb.PersistentClient(path=str(get_settings().vector_db_dir))
        name = f"s_{session_id.replace('-', '')[:48]}"
        try:
            client.delete_collection(name)
        except Exception:
            pass
        collection = client.get_or_create_collection(name=name, metadata={"hnsw:space": "cosine"})
        if not chunks:
            return
        collection.add(
            ids=[chunk.chunk_id for chunk in chunks],
            documents=[chunk.text for chunk in chunks],
            embeddings=embeddings,
            metadatas=[
                {
                    "source_file": chunk.source_file,
                    "page_number": chunk.page_number,
                    "article": chunk.article or "",
                    "document_id": chunk.document_id,
                    "document_type": chunk.document_type,
                }
                for chunk in chunks
            ],
        )
    except Exception:
        logger.info("ChromaDB yazılamadı; yerel dizin kullanılacak.")


def delete_collection(session_id: str) -> None:
    try:
        import chromadb

        client = chromadb.PersistentClient(path=str(get_settings().vector_db_dir))
        name = f"s_{session_id.replace('-', '')[:48]}"
        client.delete_collection(name)
    except Exception:
        return


def index_chunks(session_id: str, chunks: list[DocumentChunk]) -> str:
    save_chunks(session_id, chunks)
    if not chunks:
        return "none"
    embeddings, provider = embed_texts([chunk.text for chunk in chunks])
    _upsert_chroma(session_id, chunks, embeddings)
    return provider


def retrieve(session_id: str, query: str, k: int | None = None) -> list[RetrievedChunk]:
    settings = get_settings()
    limit = k or settings.retrieve_k
    chunks = load_chunks(session_id)
    if not chunks:
        return []
    query_vec = hash_embed(query)
    ranked: list[RetrievedChunk] = []
    for chunk in chunks:
        lexical = _lexical_score(query, chunk.text)
        semantic = _cosine(query_vec, hash_embed(chunk.text))
        score = 0.7 * lexical + 0.3 * semantic
        ranked.append(RetrievedChunk(**chunk.model_dump(), score=score))
    ranked.sort(key=lambda item: item.score, reverse=True)
    return [item for item in ranked if item.score > 0][:limit]


def chroma_query(session_id: str, query: str, k: int) -> list[dict[str, Any]]:
    try:
        import chromadb

        client = chromadb.PersistentClient(path=str(get_settings().vector_db_dir))
        name = f"s_{session_id.replace('-', '')[:48]}"
        collection = client.get_collection(name)
        embedding, _ = embed_texts([query])
        return collection.query(query_embeddings=embedding, n_results=k)
    except Exception:
        return []
