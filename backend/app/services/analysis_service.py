from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.document import Document
from app.schemas.analysis import AnalysisResult
from app.schemas.chunk import DocumentChunk
from app.services.chunking_service import chunks_from_pages
from app.services.extraction_service import extract_fields
from app.services.storage_service import load_pages, session_processed_dir
from app.services.vector_store import index_chunks, load_chunks, save_chunks


def _analysis_path(session_id: str):
    return session_processed_dir(session_id) / "analysis.json"


def save_analysis(result: AnalysisResult) -> None:
    path = _analysis_path(result.session_id)
    path.write_text(result.model_dump_json(indent=2, ensure_ascii=False), encoding="utf-8")


def load_analysis(session_id: str) -> AnalysisResult | None:
    path = _analysis_path(session_id)
    if not path.exists():
        return None
    return AnalysisResult.model_validate_json(path.read_text(encoding="utf-8"))


def build_chunks_for_session(session_id: str, documents: list[Document]) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for document in documents:
        if document.status != "processed":
            continue
        pages = load_pages(session_id, document.id)
        chunks.extend(chunks_from_pages(session_id, document, pages))
    return chunks


def index_session(session_id: str, documents: list[Document]) -> tuple[list[DocumentChunk], str]:
    chunks = build_chunks_for_session(session_id, documents)
    save_chunks(session_id, chunks)
    provider = index_chunks(session_id, chunks)
    return chunks, provider


def run_analysis(db: Session, session_id: str, documents: list[Document], allow_external: bool) -> AnalysisResult:
    chunks, _provider = index_session(session_id, documents)
    result = extract_fields(session_id, chunks, allow_external=allow_external)
    save_analysis(result)
    return result
