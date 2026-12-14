from pydantic import BaseModel, Field


class ErrorResponse(BaseModel):
    code: str
    message: str


class HealthResponse(BaseModel):
    status: str = "ok"
    app: str
    ocr_available: bool
    llm_provider: str


class ExtractedField(BaseModel):
    field: str
    value: str | None = None
    source_file: str | None = None
    page_number: int | None = None
    article: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    note: str | None = "Belgede bulunamadı"
