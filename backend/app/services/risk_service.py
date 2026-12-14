from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.agents.prompts import SYSTEM_GUARD, risk_analysis_user_prompt
from app.models.document import Document
from app.schemas.analysis import AnalysisResult
from app.schemas.chunk import DocumentChunk
from app.schemas.document import PageExtract
from app.schemas.risk import (
    RiskAnalysisResult,
    RiskCategory,
    RiskItem,
    RiskSeverity,
    RiskSource,
)
from app.services.analysis_service import load_analysis
from app.services.chunking_service import chunks_from_pages
from app.services.llm_service import llm_client
from app.services.storage_service import load_pages, session_processed_dir

_TR_MAP = str.maketrans(
    {
        "ç": "c",
        "ğ": "g",
        "ı": "i",
        "ö": "o",
        "ş": "s",
        "ü": "u",
    }
)

_NUMBER_WORDS: dict[str, float] = {
    "yarim": 0.5,
    "bir": 1.0,
    "iki": 2.0,
    "uc": 3.0,
    "dort": 4.0,
    "bes": 5.0,
    "alti": 6.0,
    "yedi": 7.0,
    "sekiz": 8.0,
    "dokuz": 9.0,
    "on": 10.0,
}

_VALID_SEVERITIES: set[str] = {"yuksek", "orta", "dusuk"}
_VALID_CATEGORIES: set[str] = {"mali", "hukuki", "teknik", "takvim", "belge_celiskisi"}
_SEVERITY_ORDER: dict[str, int] = {"yuksek": 0, "orta": 1, "dusuk": 2}

_DURATION_RE = re.compile(
    r"(?:isin|teslim|teslimat|tamamlanma|sozlesme)\s+suresi\s*[:.]?\s*"
    r"(\d{1,4})\s*(takvim\s+gunu|is\s+gunu|gun|ay|yil)\b"
)
_DURATION_ALT_RE = re.compile(
    r"sozlesme(?:nin)?\s+imzalanmasindan\s+(?:itibaren\s+)?(\d{1,4})\s*"
    r"(takvim\s+gunu|is\s+gunu|gun|ay|yil)\s*(?:icinde|icerisinde)\b"
)
_LOCATION_RE = re.compile(
    r"(?:isin\s+yapilacagi\s+yer|teslim\s+yeri|teslimat\s+yeri|teslimat\s+adresi)\s*"
    r"[:.]?\s*([^\n.;]{3,120})"
)
_QUANTITY_RE = re.compile(
    r"(?:(?:toplam|alim|isin|teslim\s+edilecek)\s+)?miktar[i]?\s*[:.]?\s*"
    r"(\d+(?:[.,]\d+)?)\s*(adet|ton|m2|m²|m3|m³|metre|km|kg|lt|litre|takim|kutu|paket)\b"
)

_DATE_PATTERNS: dict[str, re.Pattern[str]] = {
    "ihale_tarihi": re.compile(r"ihale(?:nin)?\s+tarihi\s*[:.]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})"),
    "son_teklif_tarihi": re.compile(
        r"(?:son\s+teklif(?:\s+verme)?|son\s+basvuru)\s+tarihi(?:\s+ve\s+saati)?\s*[:.]?\s*"
        r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})"
    ),
    "baslama_tarihi": re.compile(
        r"(?:ise\s+baslama|baslama|yer\s+teslim)\s+tarihi\s*[:.]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})"
    ),
    "bitis_tarihi": re.compile(
        r"(?:is\s+bitim|bitis|son\s+teslim|teslim)\s+tarihi\s*[:.]?\s*(\d{1,2}[./-]\d{1,2}[./-]\d{4})"
    ),
}

_PCT_RE = re.compile(r"(?:%|yuzde\s*)(\d+(?:[.,]\d+)?)")
_PCT_TRAILING_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*%")
_ONBINDE_RE = re.compile(
    r"on\s*binde\s*(\d+(?:[.,]\d+)?|yarim|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on)\b"
)
_BINDE_RE = re.compile(
    r"(?<!on\s)(?<!on)binde\s*(\d+(?:[.,]\d+)?|yarim|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on)\b"
)

_BRAND_TERM_RE = re.compile(
    r"\b(?:marka|markali|markasi|model|modeli|mensei|menseli|katalog\s*no|parca\s*no|urun\s*kodu)\b"
)
_KNOWN_BRAND_RE = re.compile(
    r"\b(?:cisco|hewlett|dell|lenovo|canon|epson|xerox|siemens|bosch|samsung|apple|"
    r"microsoft|caterpillar|mercedes|ford|huawei|asus|toshiba|philips|schneider|abb|"
    r"hilti|makita|toyota|volkswagen|hyundai|ricoh|kyocera|brother|mikrotik|fortinet)\b"
)
_BRAND_NEGATION_RE = re.compile(
    r"\b(?:belirtilmemistir|belirtilemez|yer\s+verilmez|yer\s+verilmemistir|"
    r"aranmaz|zorunlu\s+degildir|olmayacaktir)\b"
)
_EQUIVALENCE_RE = re.compile(
    r"\b(?:veya\s+dengi|ya\s+da\s+dengi|veya\s+muadili|ya\s+da\s+muadili|"
    r"esdegeri|esdeger|muadil\s+urun)\b"
)

_PRICE_ADJ_NEG_RE = re.compile(
    r"fiyat\s+farki\s+(?:verilmeyecek|hesaplanmayacak|odenmeyecek|uygulanmayacak|yoktur)"
)
_PRICE_ADJ_POS_RE = re.compile(
    r"fiyat\s+farki\s+(?:verilecek|hesaplanacak|odenecek|uygulanacak)"
)


@dataclass
class _PageLine:
    page_number: int
    raw: str
    folded: str


@dataclass
class _DocContent:
    document: Document
    pages: list[PageExtract]
    lines: list[_PageLine]


def _risks_path(session_id: str) -> Path:
    return session_processed_dir(session_id) / "risks.json"


def save_risks(result: RiskAnalysisResult) -> None:
    path = _risks_path(result.session_id)
    path.write_text(result.model_dump_json(indent=2, ensure_ascii=False), encoding="utf-8")


def load_risks(session_id: str) -> RiskAnalysisResult | None:
    path = _risks_path(session_id)
    if not path.exists():
        return None
    return RiskAnalysisResult.model_validate_json(path.read_text(encoding="utf-8"))


def _fold_tr(text: str) -> str:
    cleaned = unicodedata.normalize("NFC", text or "")
    cleaned = cleaned.replace("İ", "i").replace("I", "i").lower().replace("\u0307", "")
    cleaned = cleaned.translate(_TR_MAP)
    return re.sub(r"\s+", " ", cleaned).strip()


def _clip_quote(text: str, limit: int = 400) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()[:limit]


def _make_source(doc: Document, page: int, quote: str) -> RiskSource:
    return RiskSource(
        document_name=doc.original_filename,
        document_type=doc.document_type,
        page=page,
        quote=_clip_quote(quote),
    )


def _load_doc_contents(session_id: str, documents: list[Document]) -> list[_DocContent]:
    contents: list[_DocContent] = []
    for doc in documents:
        if doc.status != "processed":
            continue
        pages = load_pages(session_id, doc.id)
        lines: list[_PageLine] = []
        for page in pages:
            for raw_line in (page.text or "").splitlines():
                stripped = raw_line.strip()
                if stripped:
                    lines.append(
                        _PageLine(
                            page_number=page.page_number,
                            raw=stripped,
                            folded=_fold_tr(stripped),
                        )
                    )
        contents.append(_DocContent(document=doc, pages=pages, lines=lines))
    return contents


def _canonical_unit(unit: str) -> str:
    u = _fold_tr(unit)
    if u in {"takvim gunu", "gun"}:
        return "gun"
    if u == "is gunu":
        return "is_gunu"
    if u in {"m²", "m2"}:
        return "m2"
    if u in {"m³", "m3"}:
        return "m3"
    if u in {"lt", "litre"}:
        return "lt"
    return u


def _to_days(num: int, unit: str) -> int | None:
    if unit in {"gun", "is_gunu"}:
        return num
    if unit == "ay":
        return num * 30
    if unit == "yil":
        return num * 365
    return None


def _parse_float(raw: str) -> float | None:
    token = raw.strip().lower()
    if token in _NUMBER_WORDS:
        return _NUMBER_WORDS[token]
    try:
        return float(token.replace(",", "."))
    except ValueError:
        return None


def _parse_date(raw: str) -> date | None:
    parts = re.split(r"[./-]", raw.strip())
    if len(parts) != 3:
        return None
    try:
        day, month, year = int(parts[0]), int(parts[1]), int(parts[2])
        return date(year, month, day)
    except ValueError:
        return None


def _extract_doc_durations(contents: list[_DocContent]) -> list[tuple[_DocContent, _PageLine, int, str]]:
    found: list[tuple[_DocContent, _PageLine, int, str]] = []
    for doc_content in contents:
        matched_line = None
        for line in doc_content.lines:
            match = _DURATION_RE.search(line.folded) or _DURATION_ALT_RE.search(line.folded)
            if match:
                num = int(match.group(1))
                unit = _canonical_unit(match.group(2))
                matched_line = (doc_content, line, num, unit)
                break
        if matched_line:
            found.append(matched_line)
    return found


def _check_cross_document_conflicts(contents: list[_DocContent]) -> list[RiskItem]:
    risks: list[RiskItem] = []

    durations = _extract_doc_durations(contents)
    if len(durations) >= 2:
        # Treat "3 ay" and "90 gun" as compatible only when month*30 equals days;
        # treat "90 gun" vs "90 is_gunu" as conflicting because calendar vs business days differ.
        distinct_signatures: set[tuple[int, str]] = {(num, unit) for _, _, num, unit in durations}
        compatible = False
        if len(distinct_signatures) > 1:
            units = {u for _, u in distinct_signatures}
            if units == {"gun", "ay"}:
                day_equivs = {_to_days(num, unit) for num, unit in distinct_signatures}
                compatible = len(day_equivs) == 1
        if len(distinct_signatures) > 1 and not compatible:
            sources = [_make_source(dc.document, ln.page_number, ln.raw) for dc, ln, _, _ in durations]
            summary_vals = ", ".join(
                f"{dc.document.original_filename}: {num} {unit.replace('_', ' ')}"
                for dc, _, num, unit in durations
            )
            risks.append(
                RiskItem(
                    code="BELGE-CELISKI-SURE",
                    title="Belgeler arasında işin/teslim süresi çelişkisi",
                    severity="yuksek",
                    category="belge_celiskisi",
                    description=(
                        "İhale dokümanları arasında işin veya teslim süresi farklı belirtilmiştir "
                        f"({summary_vals}). 4734 ve 4735 sayılı Kanunlar uyarınca şartnameler ve "
                        "sözleşme tasarısı birbiriyle uyumlu olmalıdır."
                    ),
                    recommendation=(
                        "İdari Şartname, Teknik Şartname ve Sözleşme Tasarısındaki işin süresi "
                        "maddelerini tek bir kesin süre üzerinde eşitleyin."
                    ),
                    sources=sources,
                )
            )

    locations: list[tuple[_DocContent, _PageLine, str]] = []
    for doc_content in contents:
        for line in doc_content.lines:
            match = _LOCATION_RE.search(line.folded)
            if match:
                val = match.group(1).strip(" :.-")
                if len(val) >= 3:
                    locations.append((doc_content, line, val))
                    break
    if len(locations) >= 2:
        conflict = False
        base_tokens = set(re.findall(r"[a-z0-9]{2,}", locations[0][2]))
        for _, _, loc in locations[1:]:
            if loc in locations[0][2] or locations[0][2] in loc:
                continue
            other_tokens = set(re.findall(r"[a-z0-9]{2,}", loc))
            union = base_tokens | other_tokens
            jaccard = len(base_tokens & other_tokens) / max(len(union), 1)
            if jaccard < 0.5:
                conflict = True
                break
        if conflict:
            sources = [_make_source(dc.document, ln.page_number, ln.raw) for dc, ln, _ in locations]
            risks.append(
                RiskItem(
                    code="BELGE-CELISKI-YER",
                    title="Belgeler arasında teslim/iş yeri uyuşmazlığı",
                    severity="yuksek",
                    category="belge_celiskisi",
                    description=(
                        "Dokümanlar arasında işin yapılacağı yer veya teslimat adresi farklı "
                        "görülmektedir. 4735 sayılı Kanun kapsamındaki sözleşme uygulamasında "
                        "teslim yeri ihtilafına yol açabilir."
                    ),
                    recommendation=(
                        "İdari Şartname, Teknik Şartname ve Sözleşme Tasarısındaki teslim yeri "
                        "bilgilerini karşılaştırarak tutarsızlığı giderin."
                    ),
                    sources=sources,
                )
            )

    quantities_by_unit: dict[str, list[tuple[_DocContent, _PageLine, float]]] = {}
    for doc_content in contents:
        seen_units: set[str] = set()
        for line in doc_content.lines:
            match = _QUANTITY_RE.search(line.folded)
            if not match:
                continue
            qty = _parse_float(match.group(1))
            unit = _canonical_unit(match.group(2))
            if qty is None or unit in seen_units:
                continue
            seen_units.add(unit)
            quantities_by_unit.setdefault(unit, []).append((doc_content, line, qty))
    for unit, items in quantities_by_unit.items():
        if len(items) >= 2 and len({qty for _, _, qty in items}) > 1:
            sources = [_make_source(dc.document, ln.page_number, ln.raw) for dc, ln, _ in items]
            risks.append(
                RiskItem(
                    code="BELGE-CELISKI-MIKTAR",
                    title="Belgeler arasında iş miktarı çelişkisi",
                    severity="yuksek",
                    category="belge_celiskisi",
                    description=(
                        f"Aynı ölçü birimi ({unit}) için dokümanlarda farklı miktarlar "
                        "belirtilmiştir. 4734 sayılı Kanun uyarınca tekliflerin sağlıklı "
                        "karşılaştırılabilmesi için miktarlar tüm belgelerde aynı olmalıdır."
                    ),
                    recommendation=(
                        "Birim fiyat teklif cetveli, teknik şartname ve sözleşme tasarısındaki "
                        "miktar değerlerini doğrulayıp düzeltin."
                    ),
                    sources=sources,
                )
            )
            break

    return risks


def _check_schedule_risks(
    contents: list[_DocContent],
    analysis: AnalysisResult | None,
) -> list[RiskItem]:
    risks: list[RiskItem] = []
    dates: dict[str, tuple[date, _DocContent, _PageLine]] = {}
    for doc_content in contents:
        for line in doc_content.lines:
            for key, pattern in _DATE_PATTERNS.items():
                if key in dates:
                    continue
                match = pattern.search(line.folded)
                if not match:
                    continue
                parsed = _parse_date(match.group(1))
                if parsed is not None:
                    dates[key] = (parsed, doc_content, line)

    if analysis:
        for field_name, target_key in (
            ("ihale_tarihi", "ihale_tarihi"),
            ("son_teklif_tarihi", "son_teklif_tarihi"),
        ):
            if target_key in dates:
                continue
            for field in analysis.fields:
                if field.field == field_name and field.value:
                    m = re.search(r"(\d{1,2}[./-]\d{1,2}[./-]\d{4})", field.value)
                    if m:
                        parsed = _parse_date(m.group(1))
                        if parsed and contents:
                            dc = next(
                                (c for c in contents if c.document.original_filename == field.source_file),
                                contents[0],
                            )
                            dates[target_key] = (
                                parsed,
                                dc,
                                _PageLine(
                                    page_number=field.page_number or 1,
                                    raw=field.value,
                                    folded=_fold_tr(field.value),
                                ),
                            )

    ihale = dates.get("ihale_tarihi")
    son_teklif = dates.get("son_teklif_tarihi")
    baslama = dates.get("baslama_tarihi")
    bitis = dates.get("bitis_tarihi")

    if bitis:
        for ref_label, ref in (("işe başlama", baslama), ("ihale", ihale), ("son teklif", son_teklif)):
            if ref and bitis[0] <= ref[0]:
                risks.append(
                    RiskItem(
                        code="TAKVIM-TARIH-TUTARSIZLIK",
                        title="Teslim/bitiş tarihi başlangıç veya ihale tarihinden önce",
                        severity="yuksek",
                        category="takvim",
                        description=(
                            f"Teslim/bitiş tarihi ({bitis[0].strftime('%d.%m.%Y')}), {ref_label} "
                            f"tarihinden ({ref[0].strftime('%d.%m.%Y')}) önce veya aynı gün olarak "
                            "görünmektedir. 4734 ve 4735 sayılı Kanunlar kapsamında takvim uygulanamaz."
                        ),
                        recommendation=(
                            "İhale, işe başlama ve iş bitim/teslim tarihlerini kronolojik olarak "
                            "kontrol edip zeyilname veya düzeltme yapın."
                        ),
                        sources=[
                            _make_source(ref[1].document, ref[2].page_number, ref[2].raw),
                            _make_source(bitis[1].document, bitis[2].page_number, bitis[2].raw),
                        ],
                    )
                )
                break

    if baslama:
        for ref_label, ref in (("ihale", ihale), ("son teklif", son_teklif)):
            if ref and baslama[0] < ref[0]:
                risks.append(
                    RiskItem(
                        code="TAKVIM-BASLAMA-TUTARSIZLIK",
                        title="İşe başlama tarihi ihale/son teklif tarihinden önce",
                        severity="yuksek",
                        category="takvim",
                        description=(
                            f"İşe başlama tarihi ({baslama[0].strftime('%d.%m.%Y')}), {ref_label} "
                            f"tarihinden ({ref[0].strftime('%d.%m.%Y')}) öncedir. Sözleşme imzalanmadan "
                            "işe başlanması 4735 sayılı Kanuna aykırıdır."
                        ),
                        recommendation=(
                            "İşe başlama ve yer teslimi tarihlerini sözleşme imza süreci sonrası "
                            "olacak şekilde güncelleyin."
                        ),
                        sources=[
                            _make_source(ref[1].document, ref[2].page_number, ref[2].raw),
                            _make_source(baslama[1].document, baslama[2].page_number, baslama[2].raw),
                        ],
                    )
                )
                break

    if ihale and son_teklif and ihale[0] != son_teklif[0]:
        severity: RiskSeverity = "yuksek" if son_teklif[0] > ihale[0] else "orta"
        risks.append(
            RiskItem(
                code="TAKVIM-IHALE-TEKLIF-FARKI",
                title="İhale tarihi ile son teklif tarihi uyuşmuyor",
                severity=severity,
                category="takvim",
                description=(
                    f"İhale tarihi ({ihale[0].strftime('%d.%m.%Y')}) ile son teklif verme tarihi "
                    f"({son_teklif[0].strftime('%d.%m.%Y')}) farklıdır. 4734 sayılı Kanun uyarınca "
                    "son teklif verme saati ve tarihi ihale zamanıyla tutarlı olmalıdır."
                ),
                recommendation="İlan, İdari Şartname ve EKAP tarih bilgilerini eşleştirin.",
                sources=[
                    _make_source(ihale[1].document, ihale[2].page_number, ihale[2].raw),
                    _make_source(son_teklif[1].document, son_teklif[2].page_number, son_teklif[2].raw),
                ],
            )
        )

    durations = _extract_doc_durations(contents)
    if baslama and bitis and bitis[0] > baslama[0] and durations:
        span_days = (bitis[0] - baslama[0]).days
        dc, ln, num, unit = durations[0]
        dur_days = _to_days(num, unit)
        if dur_days and unit in {"gun", "ay", "yil"} and abs(span_days - dur_days) > 5:
            risks.append(
                RiskItem(
                    code="TAKVIM-SURE-TARIH-UYUMSUZLUK",
                    title="Belirtilen iş süresi ile başlangıç-bitiş tarihleri uyuşmuyor",
                    severity="yuksek",
                    category="takvim",
                    description=(
                        f"Başlama ve bitiş tarihleri arasındaki fark {span_days} gün iken belgelerde "
                        f"işin süresi {num} {unit} olarak belirtilmiştir."
                    ),
                    recommendation="Takvim tarihleri ile gün cinsinden iş süresini tutarlı hale getirin.",
                    sources=[
                        _make_source(baslama[1].document, baslama[2].page_number, baslama[2].raw),
                        _make_source(bitis[1].document, bitis[2].page_number, bitis[2].raw),
                        _make_source(dc.document, ln.page_number, ln.raw),
                    ],
                )
            )

    short_candidates: list[tuple[_DocContent, _PageLine, int, str]] = []
    for item in durations:
        days = _to_days(item[2], item[3])
        if days is not None and days <= 15:
            short_candidates.append(item)
    if short_candidates:
        shortest = min(short_candidates, key=lambda x: _to_days(x[2], x[3]) or 999)
        days = _to_days(shortest[2], shortest[3]) or 0
        severity = "yuksek" if days <= 7 else "orta"
        risks.append(
            RiskItem(
                code="TAKVIM-KISA-SURE",
                title="Aşırı kısa iş/teslim süresi",
                severity=severity,
                category="takvim",
                description=(
                    f"İşin/teslimin süresi {shortest[2]} {shortest[3].replace('_', ' ')} olarak "
                    "belirlenmiştir. Aşırı kısa süreler 4734 sayılı Kanun Md. 5'teki rekabet ve "
                    "katılım ilkelerini zedeleyebilir veya gecikme riski doğurabilir."
                ),
                recommendation=(
                    "Tedarik, imalat ve lojistik sürelerini teknik birimle doğrulayarak makul "
                    "teslim süresi belirlenip belirlenmediğini kontrol edin."
                ),
                sources=[_make_source(shortest[0].document, shortest[1].page_number, shortest[1].raw)],
            )
        )

    return risks


def _parse_penalty_percent(folded_text: str) -> float | None:
    onbinde = _ONBINDE_RE.search(folded_text)
    if onbinde:
        val = _parse_float(onbinde.group(1))
        if val is not None:
            return round(val * 0.01, 4)
    binde = _BINDE_RE.search(folded_text)
    if binde:
        val = _parse_float(binde.group(1))
        if val is not None:
            return round(val * 0.1, 4)
    pct = _PCT_RE.search(folded_text) or _PCT_TRAILING_RE.search(folded_text)
    if pct:
        return _parse_float(pct.group(1))
    return None


def _check_financial_risks(contents: list[_DocContent]) -> list[RiskItem]:
    risks: list[RiskItem] = []

    penalty_lines: list[tuple[_DocContent, _PageLine]] = []
    penalty_rates: list[tuple[_DocContent, _PageLine, float]] = []
    for doc_content in contents:
        for idx, line in enumerate(doc_content.lines):
            has_penalty_ctx = (
                ("gecikme" in line.folded and "ceza" in line.folded)
                or ("gunluk" in line.folded and "ceza" in line.folded)
                or "cezai sart" in line.folded
            )
            if not has_penalty_ctx:
                continue
            penalty_lines.append((doc_content, line))
            window = line.folded
            if idx + 1 < len(doc_content.lines) and doc_content.lines[idx + 1].page_number == line.page_number:
                window = f"{window} {doc_content.lines[idx + 1].folded}"
            rate = _parse_penalty_percent(window)
            if rate is not None:
                penalty_rates.append((doc_content, line, rate))

    out_of_range = [item for item in penalty_rates if item[2] < 0.03 or item[2] > 0.06]
    if out_of_range:
        sev: RiskSeverity = (
            "yuksek" if any(rate > 0.06 or rate < 0.01 for _, _, rate in out_of_range) else "orta"
        )
        rates_desc = ", ".join(f"%{rate:g}" for _, _, rate in out_of_range[:3])
        risks.append(
            RiskItem(
                code="MALI-GECIKME-ORAN",
                title="Günlük gecikme cezası oranı standart aralığın (%0,03 - %0,06) dışında",
                severity=sev,
                category="mali",
                description=(
                    f"Günlük gecikme cezası oranı ({rates_desc}) kamu ihale uygulamalarındaki "
                    "standart %0,03 (on binde üç) - %0,06 (on binde altı) aralığının dışındadır. "
                    "4735 sayılı Kanun ve Tip Sözleşmeler açısından ölçülülük veya idare menfaati riski taşır."
                ),
                recommendation=(
                    "Sözleşme Tasarısındaki günlük gecikme cezası oranını KİK Tip Sözleşme "
                    "hükümleriyle karşılaştırın."
                ),
                sources=[_make_source(dc.document, ln.page_number, ln.raw) for dc, ln, _ in out_of_range[:4]],
            )
        )
    elif penalty_lines and not penalty_rates:
        risks.append(
            RiskItem(
                code="MALI-GECIKME-BELIRSIZ",
                title="Günlük gecikme cezası oranı belirsiz",
                severity="yuksek",
                category="mali",
                description=(
                    "Belgelerde gecikme cezası ifadesi yer almakla birlikte günlük net bir oran "
                    "(ör. %0,03 - %0,06) tespit edilememiştir. 4735 sayılı Kanun uyarınca ceza oranı "
                    "sözleşmede açıkça belirlenmelidir."
                ),
                recommendation="Sözleşme Tasarısına günlük kesin gecikme cezası oranını ekleyin.",
                sources=[_make_source(dc.document, ln.page_number, ln.raw) for dc, ln in penalty_lines[:3]],
            )
        )

    for doc_content in contents:
        found_temp_issue = False
        for line in doc_content.lines:
            if "gecici teminat" not in line.folded:
                continue
            if any(w in line.folded for w in ("alinmayacak", "istenmeyecek", "muaftir")):
                risks.append(
                    RiskItem(
                        code="MALI-GECICI-TEMINAT",
                        title="Geçici teminat alınmayacağı veya muafiyet hükmü belirtilmiş",
                        severity="orta",
                        category="mali",
                        description=(
                            "Belgelerde geçici teminat alınmayacağı ifade edilmektedir. 4734 sayılı "
                            "Kanun Md. 33 uyarınca istisnai haller dışında %3'ten az olmamak üzere "
                            "geçici teminat alınması esastır."
                        ),
                        recommendation="İhale usulünün geçici teminatsız istisna kapsamında olup olmadığını doğrulayın.",
                        sources=[_make_source(doc_content.document, line.page_number, line.raw)],
                    )
                )
                found_temp_issue = True
                break
            pct = _PCT_RE.search(line.folded) or _PCT_TRAILING_RE.search(line.folded)
            if pct:
                val = _parse_float(pct.group(1))
                if val is not None and (val < 3.0 or val > 5.0):
                    risks.append(
                        RiskItem(
                            code="MALI-GECICI-TEMINAT",
                            title="Geçici teminat oranı mevzuat standardından farklı",
                            severity="yuksek" if val < 3.0 else "orta",
                            category="mali",
                            description=(
                                f"Geçici teminat oranı %{val:g} olarak belirtilmiştir. 4734 sayılı Kanun "
                                "Md. 33'e göre teklif edilen bedelin %3'ünden az olmamak üzere istekli "
                                "tarafından belirlenir."
                            ),
                            recommendation="İdari Şartnamedeki geçici teminat oranını 4734 Md. 33 ile uyumlu hale getirin.",
                            sources=[_make_source(doc_content.document, line.page_number, line.raw)],
                        )
                    )
                    found_temp_issue = True
                    break
        if found_temp_issue:
            break

    for doc_content in contents:
        found_perf_issue = False
        for line in doc_content.lines:
            if "kesin teminat" not in line.folded:
                continue
            if any(w in line.folded for w in ("alinmayacak", "istenmeyecek")):
                risks.append(
                    RiskItem(
                        code="MALI-KESIN-TEMINAT",
                        title="Kesin teminat alınmayacağı belirtilmiş",
                        severity="yuksek",
                        category="mali",
                        description=(
                            "Belgelerde kesin teminat alınmayacağı belirtilmektedir. 4734 sayılı Kanun "
                            "Md. 43 gereğince sözleşme bedelinin %6'sı oranında kesin teminat alınır."
                        ),
                        recommendation="Kesin teminat muafiyetinin yasal dayanağını kontrol edin.",
                        sources=[_make_source(doc_content.document, line.page_number, line.raw)],
                    )
                )
                found_perf_issue = True
                break
            pct = _PCT_RE.search(line.folded) or _PCT_TRAILING_RE.search(line.folded)
            if pct:
                val = _parse_float(pct.group(1))
                if val is not None and abs(val - 6.0) > 0.01:
                    risks.append(
                        RiskItem(
                            code="MALI-KESIN-TEMINAT",
                            title="Kesin teminat oranı %6 standardından farklı",
                            severity="yuksek" if (val < 6.0 or val > 12.0) else "orta",
                            category="mali",
                            description=(
                                f"Kesin teminat oranı %{val:g} olarak görülmektedir. 4734 sayılı Kanun "
                                "Md. 43 uyarınca kesin teminat ihale bedelinin %6'sı olarak belirlenir."
                            ),
                            recommendation="Kesin teminat oranının yasal sınır (%6 / sınır değer istisnası) içinde olduğunu kontrol edin.",
                            sources=[_make_source(doc_content.document, line.page_number, line.raw)],
                        )
                    )
                    found_perf_issue = True
                    break
        if found_perf_issue:
            break

    price_pos: list[tuple[_DocContent, _PageLine]] = []
    price_neg: list[tuple[_DocContent, _PageLine]] = []
    for doc_content in contents:
        for line in doc_content.lines:
            if "fiyat farki" not in line.folded:
                continue
            if _PRICE_ADJ_NEG_RE.search(line.folded):
                price_neg.append((doc_content, line))
            elif _PRICE_ADJ_POS_RE.search(line.folded):
                price_pos.append((doc_content, line))

    if price_pos and price_neg:
        risks.append(
            RiskItem(
                code="MALI-FIYAT-FARKI-CELISKI",
                title="Fiyat farkı hükümlerinde belgeler arası çelişki",
                severity="yuksek",
                category="mali",
                description=(
                    "Dokümanların bir kısmında fiyat farkı verileceği, bir kısmında ise fiyat farkı "
                    "verilmeyeceği belirtilmiştir. 4735 sayılı Kanun Md. 8 uyarınca fiyat farkı esasları "
                    "şartname ve sözleşmede çelişkisiz tanımlanmalıdır."
                ),
                recommendation="İdari Şartname ve Sözleşme Tasarısındaki fiyat farkı maddelerini uyumlu hale getirin.",
                sources=[
                    _make_source(price_pos[0][0].document, price_pos[0][1].page_number, price_pos[0][1].raw),
                    _make_source(price_neg[0][0].document, price_neg[0][1].page_number, price_neg[0][1].raw),
                ],
            )
        )
    elif price_neg:
        durations = _extract_doc_durations(contents)
        days = _to_days(durations[0][2], durations[0][3]) if durations else None
        sev = "orta" if (days is None or days > 90) else "dusuk"
        risks.append(
            RiskItem(
                code="MALI-FIYAT-FARKI-YOK",
                title="Sözleşmede fiyat farkı ödenmeyeceği öngörülmüş",
                severity=sev,
                category="mali",
                description=(
                    "Dokümanlarda fiyat farkı verilmeyeceği belirtilmektedir. 4735 sayılı Kanun Md. 8 "
                    "çerçevesinde özellikle uzun süreli işlerde maliyet artışı teklif fiyatlarını "
                    "yükseltebilir veya yüklenici temerrüt riskini artırabilir."
                ),
                recommendation="İşin süresi ve piyasa koşullarını dikkate alarak fiyat farkı kararını gözden geçirin.",
                sources=[_make_source(price_neg[0][0].document, price_neg[0][1].page_number, price_neg[0][1].raw)],
            )
        )

    return risks


def _check_restrictive_specs(contents: list[_DocContent]) -> list[RiskItem]:
    sources: list[RiskSource] = []
    seen_pages: set[tuple[str, int]] = set()
    ordered = sorted(
        contents,
        key=lambda c: 0 if c.document.document_type == "teknik_sartname" else 1,
    )
    for doc_content in ordered:
        lines = doc_content.lines
        is_tech = doc_content.document.document_type == "teknik_sartname"
        for idx, line in enumerate(lines):
            if _BRAND_NEGATION_RE.search(line.folded):
                continue
            has_brand_term = bool(_BRAND_TERM_RE.search(line.folded))
            has_known_brand = bool(_KNOWN_BRAND_RE.search(line.folded))
            if not (has_brand_term or (is_tech and has_known_brand)):
                continue

            window_parts = [line.folded]
            if idx > 0 and lines[idx - 1].page_number == line.page_number:
                window_parts.append(lines[idx - 1].folded)
            if idx + 1 < len(lines) and lines[idx + 1].page_number == line.page_number:
                window_parts.append(lines[idx + 1].folded)
            window = " ".join(window_parts)

            if _EQUIVALENCE_RE.search(window):
                continue

            key = (doc_content.document.original_filename, line.page_number)
            if key in seen_pages:
                continue
            seen_pages.add(key)
            sources.append(_make_source(doc_content.document, line.page_number, line.raw))
            if len(sources) >= 4:
                break
        if len(sources) >= 4:
            break

    if not sources:
        return []

    return [
        RiskItem(
            code="TEKNIK-MARKA-KISIT",
            title="'Veya dengi' ibaresi olmadan marka/model belirtilmiş (4734 Md. 12)",
            severity="yuksek",
            category="teknik",
            description=(
                "Teknik veya ihale dokümanlarında 'veya dengi' ifadesine yer verilmeksizin "
                "belirli marka, model veya menşei belirtildiği görülmektedir. Bu durum 4734 sayılı "
                "Kamu İhale Kanunu Madde 12'ye aykırı olup rekabeti kısıtlar ve itiraz/iptal riski doğurur."
            ),
            recommendation=(
                "Belirtilen marka/model ifadelerini çıkararak genel teknik standartları tanımlayın; "
                "zorunlu hallerde mutlaka 'veya dengi' ibaresini ekleyin."
            ),
            sources=sources,
        )
    ]


def _check_missing_critical_info(
    contents: list[_DocContent],
    analysis: AnalysisResult | None,
) -> list[RiskItem]:
    blob = " ".join(line.folded for doc_content in contents for line in doc_content.lines)
    field_values = (
        {item.field: item.value for item in analysis.fields if item.value} if analysis else {}
    )

    missing: list[str] = []
    if not (
        re.search(r"(?:son\s+(?:teklif|basvuru)(?:\s+verme)?|ihale(?:nin)?)\s+tarihi", blob)
        or field_values.get("son_teklif_tarihi")
        or field_values.get("ihale_tarihi")
    ):
        missing.append("son başvuru / teklif tarihi")

    if not (
        re.search(r"(?:gecici|kesin)\s+teminat", blob)
        or field_values.get("gecici_teminat")
        or field_values.get("kesin_teminat")
    ):
        missing.append("teminat oranı")

    if not (
        _DURATION_RE.search(blob)
        or _DURATION_ALT_RE.search(blob)
        or field_values.get("isin_suresi")
        or field_values.get("sozlesme_suresi")
    ):
        missing.append("işin süresi")

    if not (
        re.search(r"(?:gecikme\s+cezasi|cezai\s+sart|gecikme\s+halinde)", blob)
        or field_values.get("gecikme_cezalari")
    ):
        missing.append("cezai şart / gecikme cezası")

    if not missing:
        return []

    sev: RiskSeverity = (
        "yuksek"
        if (len(missing) >= 2 or "son başvuru / teklif tarihi" in missing or "teminat oranı" in missing)
        else "orta"
    )
    missing_str = ", ".join(missing)
    return [
        RiskItem(
            code="EKSIK-KRITIK-BILGI",
            title="Belgelerde kritik ihale bilgileri eksik",
            severity=sev,
            category="hukuki",
            description=(
                f"Yüklenen belgelerde şu temel ihale bilgilerine ulaşılamamıştır: {missing_str}. "
                "4734 sayılı Kanun Md. 27 ve 4735 sayılı Kanun Md. 7 kapsamında zorunlu unsurların "
                "eksikliği ihale iptal riskine yol açar."
            ),
            recommendation=(
                f"İlgili dokümanlarda ({missing_str}) bilgilerinin eksiksiz ve açıkça yer aldığını "
                "kontrol edin; eksik doküman varsa oturuma yükleyin."
            ),
            sources=[],
        )
    ]


def rule_based_risks(
    session_id: str,
    documents: list[Document],
    analysis: AnalysisResult | None = None,
) -> list[RiskItem]:
    contents = _load_doc_contents(session_id, documents)
    if not contents:
        return []
    risks: list[RiskItem] = []
    risks.extend(_check_cross_document_conflicts(contents))
    risks.extend(_check_schedule_risks(contents, analysis))
    risks.extend(_check_financial_risks(contents))
    risks.extend(_check_restrictive_specs(contents))
    risks.extend(_check_missing_critical_info(contents, analysis))
    return risks


def _sample_chunks_for_risks(
    session_id: str,
    documents: list[Document],
    limit: int = 12,
) -> list[DocumentChunk]:
    per_doc: list[list[DocumentChunk]] = []
    for doc in documents:
        if doc.status != "processed":
            continue
        pages = load_pages(session_id, doc.id)
        doc_chunks = chunks_from_pages(session_id, doc, pages)
        if doc_chunks:
            per_doc.append(doc_chunks)
    sampled: list[DocumentChunk] = []
    idx = 0
    while len(sampled) < limit and per_doc:
        progressed = False
        for group in per_doc:
            if idx < len(group):
                sampled.append(group[idx])
                progressed = True
                if len(sampled) >= limit:
                    break
        if not progressed:
            break
        idx += 1
    return sampled


def _parse_llm_risks(raw: str) -> tuple[str | None, list[dict[str, Any]]]:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).removesuffix("```").strip()
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            return None, []
        try:
            payload = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None, []
    if not isinstance(payload, dict):
        return None, []
    summary = payload.get("summary")
    items = payload.get("risks")
    return (
        str(summary).strip() if isinstance(summary, str) and summary.strip() else None,
        items if isinstance(items, list) else [],
    )


def _ground_llm_sources(
    raw_sources: Any,
    contents: list[_DocContent],
) -> list[RiskSource]:
    if not isinstance(raw_sources, list):
        return []
    by_name = {c.document.original_filename.casefold(): c for c in contents}
    grounded: list[RiskSource] = []
    for src in raw_sources:
        if not isinstance(src, dict):
            continue
        doc_name = str(src.get("document_name") or "").strip()
        doc_content = by_name.get(doc_name.casefold())
        if doc_content is None:
            continue
        try:
            page_num = int(src.get("page") or 1)
        except (TypeError, ValueError):
            continue
        if page_num < 1 or page_num > len(doc_content.pages):
            continue
        page_text = _fold_tr(doc_content.pages[page_num - 1].text)
        quote = str(src.get("quote") or "").strip()
        folded_quote = _fold_tr(quote)
        if not folded_quote:
            continue
        words = [w for w in re.findall(r"[a-z0-9]{3,}", folded_quote)]
        if not words:
            continue
        if folded_quote not in page_text:
            hits = sum(1 for w in set(words) if w in page_text)
            if hits / len(set(words)) < 0.6:
                continue
        grounded.append(
            _make_source(doc_content.document, page_num, quote)
        )
    return grounded


def _merge_llm_risks(
    base_risks: list[RiskItem],
    raw: str,
    contents: list[_DocContent],
) -> tuple[str | None, list[RiskItem]]:
    llm_summary, raw_items = _parse_llm_risks(raw)
    merged = list(base_risks)
    existing_codes = {item.code for item in merged}
    existing_titles = {_fold_tr(item.title) for item in merged}

    for index, item in enumerate(raw_items, start=1):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        description = str(item.get("description") or "").strip()
        recommendation = str(item.get("recommendation") or "").strip()
        if not (title and description and recommendation):
            continue

        severity_raw = _fold_tr(str(item.get("severity") or "orta"))
        severity: RiskSeverity = severity_raw if severity_raw in _VALID_SEVERITIES else "orta"  # type: ignore[assignment]
        category_raw = _fold_tr(str(item.get("category") or "hukuki")).replace(" ", "_")
        category: RiskCategory = category_raw if category_raw in _VALID_CATEGORIES else "hukuki"  # type: ignore[assignment]

        code = str(item.get("code") or f"LLM-RISK-{index:02d}").strip()[:40]
        sources = _ground_llm_sources(item.get("sources"), contents)
        is_missing_type = "eksik" in _fold_tr(code) or "eksik" in _fold_tr(title)
        if not sources and not is_missing_type:
            continue

        if code in existing_codes or _fold_tr(title) in existing_titles:
            continue
        if is_missing_type and "EKSIK-KRITIK-BILGI" in existing_codes:
            continue

        existing_codes.add(code)
        existing_titles.add(_fold_tr(title))
        merged.append(
            RiskItem(
                code=code,
                title=title,
                severity=severity,
                category=category,
                description=description,
                recommendation=recommendation,
                sources=sources,
            )
        )
    return llm_summary, merged


def _build_summary(risks: list[RiskItem], high: int, medium: int, low: int) -> str:
    if not risks:
        return "İncelenen belgelerde kritik bir ihale riski veya belgeler arası çelişki tespit edilmedi."
    tail = (
        "Yüksek öncelikli bulguların ihale onayından önce düzeltilmesi önerilir."
        if high > 0
        else "Tespit edilen bulguların ihale komisyonunca gözden geçirilmesi önerilir."
    )
    return f"Toplam {len(risks)} risk tespit edildi ({high} yüksek, {medium} orta, {low} düşük). {tail}"


def _format_analysis_summary(analysis: AnalysisResult | None) -> str:
    if not analysis:
        return ""
    populated = [
        f"{item.field}: {item.value}"
        for item in analysis.fields
        if item.value
    ]
    return "\n".join(populated)


def run_risk_analysis(
    session_id: str,
    documents: list[Document],
    *,
    allow_external: bool,
) -> RiskAnalysisResult:
    warnings: list[str] = []
    analysis = load_analysis(session_id)
    contents = _load_doc_contents(session_id, documents)
    risks = rule_based_risks(session_id, documents, analysis=analysis)

    llm_used = False
    provider: str | None = None
    llm_summary: str | None = None

    sample = _sample_chunks_for_risks(session_id, documents, limit=12)
    if sample:
        try:
            prompt = risk_analysis_user_prompt(sample, _format_analysis_summary(analysis))
            llm_result = llm_client.generate(
                SYSTEM_GUARD,
                prompt,
                allow_external=allow_external,
            )
            if llm_result:
                llm_summary, risks = _merge_llm_risks(risks, llm_result.text, contents)
                llm_used = True
                provider = llm_result.provider
        except Exception as exc:
            warnings.append(f"LLM risk analizi atlandı: {exc.__class__.__name__}")

    risks.sort(key=lambda r: _SEVERITY_ORDER.get(r.severity, 9))
    high_count = sum(1 for item in risks if item.severity == "yuksek")
    medium_count = sum(1 for item in risks if item.severity == "orta")
    low_count = sum(1 for item in risks if item.severity == "dusuk")
    summary = _build_summary(risks, high_count, medium_count, low_count)
    if llm_summary and not (risks and any(w in _fold_tr(llm_summary) for w in ("bulunamadi", "tespit edilmedi"))):
        summary = f"{summary} {llm_summary}"

    result = RiskAnalysisResult(
        session_id=session_id,
        summary=summary,
        high_count=high_count,
        medium_count=medium_count,
        low_count=low_count,
        risks=risks,
        llm_used=llm_used,
        llm_provider=provider,
        warnings=warnings,
    )
    save_risks(result)
    return result
