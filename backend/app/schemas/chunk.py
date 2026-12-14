from pydantic import BaseModel, Field


class DocumentChunk(BaseModel):
    chunk_id: str
    session_id: str
    document_id: str
    source_file: str
    document_type: str
    page_number: int
    article: str | None = None
    text: str
    char_count: int = 0


class RetrievedChunk(DocumentChunk):
    score: float = 0.0
