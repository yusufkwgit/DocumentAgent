from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

DocumentType = Literal[
    "idari_sartname",
    "teknik_sartname",
    "sozlesme_tasarisi",
    "diger",
]


class TableBlock(BaseModel):
    n_rows: int
    n_cols: int
    text: str


class PageExtract(BaseModel):
    page_number: int
    text: str
    extraction_method: Literal["native", "ocr", "mixed", "empty"]
    article_hints: list[str] = []
    tables: list[TableBlock] = []
    char_count: int = 0
    ocr_error: str | None = None


class DocumentRead(BaseModel):
    id: str
    session_id: str
    original_filename: str
    document_type: str
    status: str
    page_count: int | None
    text_extractable: bool | None
    ocr_page_count: int
    error_message: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentPagesResponse(BaseModel):
    document: DocumentRead
    pages: list[PageExtract] = []


class ProcessResult(BaseModel):
    session_id: str
    processed: int
    failed: int
    documents: list[DocumentRead]
    warnings: list[str] = Field(default_factory=list)
