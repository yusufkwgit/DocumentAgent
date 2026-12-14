from pydantic import BaseModel, Field

from app.schemas.common import ExtractedField


EXTRACTION_FIELDS = [
    "ihale_adi",
    "ihale_konusu",
    "ikn",
    "ihale_usulu",
    "idare_adi",
    "ihale_tarihi",
    "son_teklif_tarihi",
    "isin_suresi",
    "isin_yeri",
    "gecici_teminat",
    "kesin_teminat",
    "is_deneyim_belgesi",
    "benzer_is",
    "ekonomik_mali_yeterlik",
    "mesleki_teknik_yeterlik",
    "istenen_belgeler",
    "sozlesme_suresi",
    "gecikme_cezalari",
    "diger_yukumlulukler",
]


class AnalysisResult(BaseModel):
    session_id: str
    fields: list[ExtractedField]
    chunk_count: int = 0
    llm_used: bool = False
    llm_provider: str | None = None
    warnings: list[str] = Field(default_factory=list)
