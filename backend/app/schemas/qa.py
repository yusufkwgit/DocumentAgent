from pydantic import BaseModel, Field


class Citation(BaseModel):
    source_file: str
    page_number: int
    article: str | None = None
    excerpt: str = Field(max_length=500)


class QaRequest(BaseModel):
    question: str = Field(min_length=2, max_length=2000)


class QaResponse(BaseModel):
    answer: str
    found: bool
    citations: list[Citation] = Field(default_factory=list)
    provider: str
    question: str


class ConsentUpdate(BaseModel):
    allow_external_llm: bool
