from __future__ import annotations

import json
import re
from typing import Any

from app.agents.prompts import SYSTEM_GUARD, extraction_user_prompt
from app.schemas.analysis import EXTRACTION_FIELDS, AnalysisResult
from app.schemas.chunk import DocumentChunk
from app.schemas.common import ExtractedField
from app.services.llm_service import llm_client
from app.utils.text_norm import normalize

MISSING = "Belgede bulunamadı"

_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ikn", re.compile(r"(?i)(?:i[kK]n|ihale kay[ıi]t no[.:]*)\s*[:.]?\s*([0-9]{4}/[0-9]+)")),
    ("idare_adi", re.compile(r"(?i)(?:idare(?:nin adı)?|idare)\s*[:]\s*(.+)")),
    ("ihale_usulu", re.compile(r"(?i)(açık ihale usulü|belli istekliler arasında|pazarlık usulü)")),
    ("ihale_tarihi", re.compile(r"(?i)ihale(?:nin)? tarihi\s*[:.]?\s*(\d{1,2}[./]\d{1,2}[./]\d{2,4})")),
    (
        "son_teklif_tarihi",
        re.compile(
            r"(?i)son teklif(?: verme)? tarih(?:i|i ve saati)?\s*[:.]?\s*"
            r"(\d{1,2}[./]\d{1,2}[./]\d{2,4}(?:\s+saat\s+\d{1,2}[:.]\d{2})?)"
        ),
    ),
    ("isin_suresi", re.compile(r"(?i)işin süresi\s*[:.]?\s*([^\n.]{3,80})")),
    (
        "gecici_teminat",
        re.compile(r"(?i)ge[cç]ici teminat(?: oran[ıi]| tutar[ıi])?\s*[:.]?\s*([^\n.]{2,80})"),
    ),
    ("kesin_teminat", re.compile(r"(?i)kesin teminat(?: oranı| tutarı)?\s*[:.]?\s*([^\n.]{2,80})")),
    ("is_deneyim_belgesi", re.compile(r"(?i)iş deneyim belgesi[^\n]{0,120}")),
    ("benzer_is", re.compile(r"(?i)benzer iş[^\n]{0,160}")),
    ("gecikme_cezalari", re.compile(r"(?i)gecikme(?: cezası| halinde)[^\n]{0,160}")),
    ("isin_yeri", re.compile(r"(?i)işin yapılacağı yer\s*[:.]?\s*([^\n.]{3,80})")),
    ("ihale_adi", re.compile(r"(?i)ihale adı\s*[:.]?\s*(.+)")),
    ("ihale_konusu", re.compile(r"(?i)(?:işin adı|ihale konusu)\s*[:.]?\s*(.+)")),
]


def _empty_field(name: str) -> ExtractedField:
    return ExtractedField(field=name, value=None, note=MISSING, confidence=0)


def _value_in_sources(value: str, chunks: list[DocumentChunk]) -> DocumentChunk | None:
    needle = normalize(value)
    if len(needle) < 3:
        return None
    for chunk in chunks:
        if needle in normalize(chunk.text):
            return chunk
    return None


def heuristic_extract(chunks: list[DocumentChunk]) -> list[ExtractedField]:
    found: dict[str, ExtractedField] = {name: _empty_field(name) for name in EXTRACTION_FIELDS}
    for chunk in chunks:
        text = chunk.text
        for field, pattern in _PATTERNS:
            if found[field].value:
                continue
            match = pattern.search(text)
            if not match:
                continue
            value = (match.group(1) if match.lastindex else match.group(0)).strip(" :.-")
            value = re.sub(r"\s+", " ", value)[:240]
            found[field] = ExtractedField(
                field=field,
                value=value,
                source_file=chunk.source_file,
                page_number=chunk.page_number,
                article=chunk.article,
                confidence=0.6,
                note=None,
            )
    return [found[name] for name in EXTRACTION_FIELDS]


def _parse_llm_fields(raw: str) -> list[dict[str, Any]]:
    text = raw.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).removesuffix("```").strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return []
        try:
            payload = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return []
    items = payload.get("fields") if isinstance(payload, dict) else payload
    return items if isinstance(items, list) else []


def _merge_llm(fields: list[ExtractedField], raw: str, chunks: list[DocumentChunk]) -> list[ExtractedField]:
    by_name = {item.field: item for item in fields}
    for item in _parse_llm_fields(raw):
        name = item.get("field")
        if name not in by_name:
            continue
        value = item.get("value")
        if value in (None, "", MISSING):
            continue
        value_str = str(value).strip()
        source = _value_in_sources(value_str, chunks)
        if source is None:
            continue
        by_name[name] = ExtractedField(
            field=name,
            value=value_str,
            source_file=item.get("source_file") or source.source_file,
            page_number=item.get("page_number") or source.page_number,
            article=item.get("article") or source.article,
            confidence=min(float(item.get("confidence") or 0.7), 1.0),
            note=None,
        )
    return [by_name[name] for name in EXTRACTION_FIELDS]


def extract_fields(
    session_id: str,
    chunks: list[DocumentChunk],
    *,
    allow_external: bool,
) -> AnalysisResult:
    warnings: list[str] = []
    fields = heuristic_extract(chunks)
    llm_used = False
    provider: str | None = None
    sample = chunks[:12]
    if sample:
        try:
            result = llm_client.generate(
                SYSTEM_GUARD,
                extraction_user_prompt(sample, EXTRACTION_FIELDS),
                allow_external=allow_external,
            )
            if result:
                fields = _merge_llm(fields, result.text, chunks)
                llm_used = True
                provider = result.provider
        except Exception as exc:
            warnings.append(f"LLM çıkarımı atlandı: {exc.__class__.__name__}")
    return AnalysisResult(
        session_id=session_id,
        fields=fields,
        chunk_count=len(chunks),
        llm_used=llm_used,
        llm_provider=provider,
        warnings=warnings,
    )
