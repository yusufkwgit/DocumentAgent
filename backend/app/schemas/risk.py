from typing import Literal

from pydantic import BaseModel, Field

RiskSeverity = Literal["yuksek", "orta", "dusuk"]
RiskCategory = Literal["mali", "hukuki", "teknik", "takvim", "belge_celiskisi"]


class RiskSource(BaseModel):
    document_name: str
    document_type: str
    page: int
    quote: str = Field(max_length=500)


class RiskItem(BaseModel):
    code: str
    title: str
    severity: RiskSeverity
    category: RiskCategory
    description: str
    recommendation: str
    sources: list[RiskSource] = Field(default_factory=list)


class RiskAnalysisResult(BaseModel):
    session_id: str
    summary: str
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    risks: list[RiskItem] = Field(default_factory=list)
    llm_used: bool = False
    llm_provider: str | None = None
    warnings: list[str] = Field(default_factory=list)
