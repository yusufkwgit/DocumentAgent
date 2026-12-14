from uuid import uuid4

from app.core.config import get_settings
from app.models.document import Document
from app.schemas.chunk import DocumentChunk
from app.schemas.document import PageExtract


def _split_page(text: str, chunk_size: int, overlap: int) -> list[str]:
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]
    parts: list[str] = []
    start = 0
    while start < len(cleaned):
        end = min(len(cleaned), start + chunk_size)
        if end < len(cleaned):
            window = cleaned[start:end]
            break_at = max(window.rfind("\n"), window.rfind(". "), window.rfind(" "))
            if break_at >= chunk_size // 3:
                end = start + break_at + 1
        piece = cleaned[start:end].strip()
        if piece:
            parts.append(piece)
        if end >= len(cleaned):
            break
        start = max(0, end - overlap)
    return parts


def chunks_from_pages(
    session_id: str,
    document: Document,
    pages: list[PageExtract],
) -> list[DocumentChunk]:
    settings = get_settings()
    chunks: list[DocumentChunk] = []
    for page in pages:
        article = page.article_hints[0] if page.article_hints else None
        for piece in _split_page(page.text, settings.chunk_size, settings.chunk_overlap):
            chunks.append(
                DocumentChunk(
                    chunk_id=str(uuid4()),
                    session_id=session_id,
                    document_id=document.id,
                    source_file=document.original_filename,
                    document_type=document.document_type,
                    page_number=page.page_number,
                    article=article,
                    text=piece,
                    char_count=len(piece),
                )
            )
    return chunks
