from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.document import DocumentRead


class SessionCreate(BaseModel):
    title: str = Field(default="Yeni ihale analizi", max_length=255)
    notes: str | None = Field(default=None, max_length=4000)


class SessionRead(BaseModel):
    id: str
    title: str
    notes: str | None
    allow_external_llm: bool
    created_at: datetime
    document_count: int = 0

    model_config = {"from_attributes": True}


class SessionDetail(SessionRead):
    documents: list[DocumentRead] = []
