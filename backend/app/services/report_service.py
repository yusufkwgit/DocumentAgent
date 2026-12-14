from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    HRFlowable,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.config import get_settings
from app.models.session import AnalysisSession
from app.schemas.analysis import AnalysisResult
from app.schemas.risk import RiskAnalysisResult, RiskItem

_FONT_REGULAR = "DocAgentTR"
_FONT_BOLD = "DocAgentTR-Bold"

_FONT_CANDIDATES: list[tuple[Path, Path]] = [
    (Path(r"C:\Windows\Fonts\arial.ttf"), Path(r"C:\Windows\Fonts\arialbd.ttf")),
    (Path(r"C:\Windows\Fonts\calibri.ttf"), Path(r"C:\Windows\Fonts\calibrib.ttf")),
    (Path(r"C:\Windows\Fonts\tahoma.ttf"), Path(r"C:\Windows\Fonts\tahomabd.ttf")),
    (Path(r"C:\Windows\Fonts\segoeui.ttf"), Path(r"C:\Windows\Fonts\segoeuib.ttf")),
    (
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ),
]

_FIELD_LABELS: dict[str, str] = {
    "ihale_adi": "İhale Adı",
    "ihale_konusu": "İhale Konusu",
    "ikn": "İhale Kayıt No (İKN)",
    "ihale_usulu": "İhale Usulü",
    "idare_adi": "İdare Adı",
    "ihale_tarihi": "İhale Tarihi",
    "son_teklif_tarihi": "Son Teklif / Başvuru Tarihi",
    "isin_suresi": "İşin Süresi",
    "isin_yeri": "İşin Yapılacağı Yer",
    "gecici_teminat": "Geçici Teminat",
    "kesin_teminat": "Kesin Teminat",
    "is_deneyim_belgesi": "İş Deneyim Belgesi",
    "benzer_is": "Benzer İş",
    "ekonomik_mali_yeterlik": "Ekonomik ve Mali Yeterlik",
    "mesleki_teknik_yeterlik": "Mesleki ve Teknik Yeterlik",
    "istenen_belgeler": "İstenen Belgeler",
    "sozlesme_suresi": "Sözleşme Süresi",
    "gecikme_cezalari": "Gecikme Cezaları",
    "diger_yukumlulukler": "Diğer Yükümlülükler",
}

_DOC_TYPE_LABELS: dict[str, str] = {
    "idari_sartname": "İdari Şartname",
    "teknik_sartname": "Teknik Şartname",
    "sozlesme_tasarisi": "Sözleşme Tasarısı",
    "diger": "Diğer",
}

_CATEGORY_LABELS: dict[str, str] = {
    "mali": "Mali",
    "hukuki": "Hukuki",
    "teknik": "Teknik",
    "takvim": "Takvim",
    "belge_celiskisi": "Belge Çelişkisi",
}

_SEVERITY_LABELS: dict[str, str] = {
    "yuksek": "Yüksek",
    "orta": "Orta",
    "dusuk": "Düşük",
}

_SEVERITY_COLORS: dict[str, colors.Color] = {
    "yuksek": colors.HexColor("#B91C1C"),
    "orta": colors.HexColor("#B45309"),
    "dusuk": colors.HexColor("#1D4ED8"),
}

_NAVY = colors.HexColor("#1B365D")
_SLATE = colors.HexColor("#475569")
_LIGHT_BG = colors.HexColor("#F4F6F9")
_BORDER = colors.HexColor("#CBD5E1")

_FOOTER_DISCLAIMER = (
    "Bu rapor yapay zekâ destekli ön inceleme amacıyla üretilmiştir; "
    "nihai karar için orijinal ihale dokümanları esas alınmalıdır."
)


def _ensure_turkish_fonts() -> tuple[str, str]:
    registered = set(pdfmetrics.getRegisteredFontNames())
    if _FONT_REGULAR in registered and _FONT_BOLD in registered:
        return _FONT_REGULAR, _FONT_BOLD

    for regular_path, bold_path in _FONT_CANDIDATES:
        if regular_path.exists():
            resolved_bold = bold_path if bold_path.exists() else regular_path
            pdfmetrics.registerFont(TTFont(_FONT_REGULAR, str(regular_path)))
            pdfmetrics.registerFont(TTFont(_FONT_BOLD, str(resolved_bold)))
            pdfmetrics.registerFontFamily(_FONT_REGULAR, normal=_FONT_REGULAR, bold=_FONT_BOLD)
            return _FONT_REGULAR, _FONT_BOLD

    return "Helvetica", "Helvetica-Bold"


class _NumberedCanvas(canvas.Canvas):
    """Two-pass canvas to render total page counts and disclaimer footer on every page."""

    def __init__(self, *args, font_name: str = _FONT_REGULAR, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states: list[dict] = []
        self._footer_font = font_name

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        width, _height = A4
        left = 18 * mm
        right = width - 18 * mm
        line_y = 16 * mm

        self.saveState()
        self.setStrokeColor(_BORDER)
        self.setLineWidth(0.5)
        self.line(left, line_y, right, line_y)

        self.setFont(self._footer_font, 7.5)
        self.setFillColor(_SLATE)
        self.drawString(left, line_y - 4.5 * mm, _FOOTER_DISCLAIMER)
        self.drawRightString(right, line_y - 4.5 * mm, f"Sayfa {self._pageNumber} / {total_pages}")
        self.restoreState()


def _esc(value: str | None) -> str:
    return escape(value or "")


def _engine_label(analysis: AnalysisResult, risks: RiskAnalysisResult | None) -> str:
    parts: list[str] = []
    if analysis.llm_used and analysis.llm_provider:
        parts.append(f"Çıkarım: {analysis.llm_provider.capitalize()}")
    else:
        parts.append("Çıkarım: Kural Tabanlı")

    if risks is not None:
        if risks.llm_used and risks.llm_provider:
            parts.append(f"Risk: {risks.llm_provider.capitalize()} + Kural Tabanlı")
        else:
            parts.append("Risk: Kural Tabanlı")
    return " | ".join(parts)


def _build_styles(font_regular: str, font_bold: str) -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()["Normal"]
    return {
        "title": ParagraphStyle(
            "ReportTitle",
            parent=base,
            fontName=font_bold,
            fontSize=15,
            leading=20,
            textColor=colors.white,
        ),
        "subtitle": ParagraphStyle(
            "ReportSubtitle",
            parent=base,
            fontName=font_regular,
            fontSize=10,
            leading=14,
            textColor=colors.HexColor("#E2E8F0"),
        ),
        "section": ParagraphStyle(
            "SectionHeading",
            parent=base,
            fontName=font_bold,
            fontSize=11.5,
            leading=16,
            textColor=_NAVY,
            spaceBefore=8,
            spaceAfter=4,
        ),
        "body": ParagraphStyle(
            "BodyTextTR",
            parent=base,
            fontName=font_regular,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#1E293B"),
        ),
        "body_bold": ParagraphStyle(
            "BodyBoldTR",
            parent=base,
            fontName=font_bold,
            fontSize=9,
            leading=13,
            textColor=colors.HexColor("#0F172A"),
        ),
        "cell": ParagraphStyle(
            "TableCellTR",
            parent=base,
            fontName=font_regular,
            fontSize=8.5,
            leading=11.5,
            textColor=colors.HexColor("#1E293B"),
        ),
        "cell_bold": ParagraphStyle(
            "TableCellBoldTR",
            parent=base,
            fontName=font_bold,
            fontSize=8.5,
            leading=11.5,
            textColor=colors.white,
        ),
        "muted": ParagraphStyle(
            "MutedTR",
            parent=base,
            fontName=font_regular,
            fontSize=8.5,
            leading=12,
            textColor=_SLATE,
        ),
    }


def _build_risk_card(item: RiskItem, styles: dict[str, ParagraphStyle], content_width: float) -> Table:
    sev_label = _SEVERITY_LABELS.get(item.severity, item.severity)
    sev_color = _SEVERITY_COLORS.get(item.severity, _NAVY)
    cat_label = _CATEGORY_LABELS.get(item.category, item.category)

    header_html = (
        f"<b>[{_esc(item.code)}] {_esc(item.title)}</b>"
    )
    meta_html = (
        f"<b>Önem:</b> <font color='{sev_color.hexval()}'><b>{_esc(sev_label)}</b></font>"
        f" &nbsp;|&nbsp; <b>Kategori:</b> {_esc(cat_label)}"
    )
    desc_html = f"<b>Açıklama:</b> {_esc(item.description)}"
    rec_html = f"<b>Öneri:</b> {_esc(item.recommendation)}"

    if item.sources:
        src_lines = []
        for src in item.sources:
            doc_type_lbl = _DOC_TYPE_LABELS.get(src.document_type, src.document_type)
            src_lines.append(
                f"• <b>{_esc(src.document_name)}</b> ({_esc(doc_type_lbl)}, Sayfa {src.page}): "
                f"\"{_esc(src.quote)}\""
            )
        src_html = "<b>Kaynaklar:</b><br/>" + "<br/>".join(src_lines)
    else:
        src_html = "<b>Kaynaklar:</b> İncelenen belgelerde ilgili ifade bulunamadı."

    rows = [
        [Paragraph(header_html, styles["body_bold"])],
        [Paragraph(meta_html, styles["cell"])],
        [Paragraph(desc_html, styles["cell"])],
        [Paragraph(rec_html, styles["cell"])],
        [Paragraph(src_html, styles["cell"])],
    ]
    card = Table(rows, colWidths=[content_width])
    card.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, 0), _LIGHT_BG),
                ("BOX", (0, 0), (-1, -1), 0.6, _BORDER),
                ("LINEABOVE", (0, 0), (-1, 0), 2.0, sev_color),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 7),
                ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return card


def generate_report_pdf(
    session: AnalysisSession,
    analysis: AnalysisResult,
    risks: RiskAnalysisResult | None = None,
    *,
    include_risks: bool = True,
) -> bytes:
    font_regular, font_bold = _ensure_turkish_fonts()
    styles = _build_styles(font_regular, font_bold)

    buffer = BytesIO()
    margin = 18 * mm
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=16 * mm,
        bottomMargin=22 * mm,
        title=f"İhale Analiz Raporu - {session.title}",
        author="Ağrı Belediyesi DocumentAgent",
    )
    content_width = A4[0] - 2 * margin
    story: list = []

    # 1. Kapak / Üst Bilgi
    banner = Table(
        [
            [Paragraph("AĞRI BELEDİYESİ", styles["title"])],
            [Paragraph("İhale Doküman Analiz ve Risk Raporu", styles["subtitle"])],
        ],
        colWidths=[content_width],
    )
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), _NAVY),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story.append(banner)
    story.append(Spacer(1, 5 * mm))

    generated_at = datetime.now().strftime("%d.%m.%Y %H:%M")
    effective_risks = risks if include_risks else None
    meta_rows = [
        [Paragraph("<b>Oturum Başlığı</b>", styles["cell"]), Paragraph(_esc(session.title), styles["cell"])],
        [Paragraph("<b>Oturum ID</b>", styles["cell"]), Paragraph(_esc(session.id), styles["cell"])],
        [Paragraph("<b>Rapor Tarihi</b>", styles["cell"]), Paragraph(generated_at, styles["cell"])],
        [
            Paragraph("<b>Analiz Motoru</b>", styles["cell"]),
            Paragraph(_esc(_engine_label(analysis, effective_risks)), styles["cell"]),
        ],
    ]
    meta_table = Table(meta_rows, colWidths=[content_width * 0.28, content_width * 0.72])
    meta_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), _LIGHT_BG),
                ("GRID", (0, 0), (-1, -1), 0.5, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(meta_table)
    story.append(Spacer(1, 5 * mm))

    # 2. İhale Künyesi ve Yapılandırılmış Çıkarım Tablosu
    story.append(Paragraph("1. İhale Künyesi ve Yapılandırılmış Çıkarım Tablosu", styles["section"]))
    story.append(HRFlowable(width="100%", thickness=0.8, color=_NAVY, spaceAfter=4))

    field_rows = [
        [
            Paragraph("Alan", styles["cell_bold"]),
            Paragraph("Tespit Edilen Değer", styles["cell_bold"]),
            Paragraph("Kaynak / Sayfa", styles["cell_bold"]),
        ]
    ]
    for field in analysis.fields:
        label = _FIELD_LABELS.get(field.field, field.field)
        val_text = field.value if field.value else (field.note or "Belgede bulunamadı")
        if field.source_file and field.page_number:
            src_text = f"{field.source_file} (Sayfa {field.page_number})"
            if field.article:
                src_text = f"{src_text} - {field.article}"
        else:
            src_text = "-"
        field_rows.append(
            [
                Paragraph(f"<b>{_esc(label)}</b>", styles["cell"]),
                Paragraph(_esc(val_text), styles["cell"] if field.value else styles["muted"]),
                Paragraph(_esc(src_text), styles["cell"]),
            ]
        )

    extraction_table = Table(
        field_rows,
        colWidths=[content_width * 0.27, content_width * 0.48, content_width * 0.25],
        repeatRows=1,
    )
    extraction_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(extraction_table)
    story.append(Spacer(1, 6 * mm))

    # 3. Risk Analizi Özeti ve Detay Tablosu
    story.append(Paragraph("2. Risk Analizi Özeti ve Detayları", styles["section"]))
    story.append(HRFlowable(width="100%", thickness=0.8, color=_NAVY, spaceAfter=4))

    if not include_risks:
        story.append(
            Paragraph("Risk analizi isteğe bağlı olarak rapora dahil edilmemiştir.", styles["muted"])
        )
    elif risks is None:
        story.append(Paragraph("Risk analizi henüz çalıştırılmadı.", styles["muted"]))
    else:
        summary_counts = Table(
            [
                [
                    Paragraph(f"<b>Yüksek Risk:</b> {risks.high_count}", styles["cell"]),
                    Paragraph(f"<b>Orta Risk:</b> {risks.medium_count}", styles["cell"]),
                    Paragraph(f"<b>Düşük Risk:</b> {risks.low_count}", styles["cell"]),
                ]
            ],
            colWidths=[content_width / 3] * 3,
        )
        summary_counts.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), _LIGHT_BG),
                    ("GRID", (0, 0), (-1, -1), 0.5, _BORDER),
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(summary_counts)
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph(f"<b>Genel Özet:</b> {_esc(risks.summary)}", styles["body"]))
        story.append(Spacer(1, 3 * mm))

        if not risks.risks:
            story.append(
                Paragraph(
                    "İncelenen belgelerde kritik bir ihale riski veya belgeler arası çelişki tespit edilmedi.",
                    styles["muted"],
                )
            )
        else:
            for item in risks.risks:
                card = _build_risk_card(item, styles, content_width)
                story.append(KeepTogether([card, Spacer(1, 3 * mm)]))

    story.append(Spacer(1, 5 * mm))

    # 4. İncelenen Belgeler Listesi
    story.append(Paragraph("3. İncelenen Belgeler Listesi", styles["section"]))
    story.append(HRFlowable(width="100%", thickness=0.8, color=_NAVY, spaceAfter=4))

    doc_rows = [
        [
            Paragraph("Dosya Adı", styles["cell_bold"]),
            Paragraph("Belge Türü", styles["cell_bold"]),
            Paragraph("Durum", styles["cell_bold"]),
            Paragraph("Sayfa Sayısı", styles["cell_bold"]),
        ]
    ]
    for item in session.documents:
        doc_type_lbl = _DOC_TYPE_LABELS.get(item.document_type, item.document_type)
        pages_lbl = str(item.page_count) if item.page_count is not None else "-"
        doc_rows.append(
            [
                Paragraph(_esc(item.original_filename), styles["cell"]),
                Paragraph(_esc(doc_type_lbl), styles["cell"]),
                Paragraph(_esc(item.status), styles["cell"]),
                Paragraph(pages_lbl, styles["cell"]),
            ]
        )

    docs_table = Table(
        doc_rows,
        colWidths=[content_width * 0.44, content_width * 0.26, content_width * 0.15, content_width * 0.15],
        repeatRows=1,
    )
    docs_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), _NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _LIGHT_BG]),
                ("GRID", (0, 0), (-1, -1), 0.4, _BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(docs_table)

    doc.build(
        story,
        canvasmaker=lambda *args, **kwargs: _NumberedCanvas(*args, font_name=font_regular, **kwargs),
    )
    pdf_bytes = buffer.getvalue()

    report_dir = get_settings().reports_dir / session.id
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / f"ihale_raporu_{session.id}.pdf").write_bytes(pdf_bytes)
    return pdf_bytes
