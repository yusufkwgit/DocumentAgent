import pymupdf

from app.schemas.common import ExtractedField
from app.services.analysis_service import load_analysis, save_analysis
from tests.helpers import make_pdf_bytes


def _extract_pdf_text(pdf_bytes: bytes) -> str:
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        return "\n".join(page.get_text() for page in doc)
    finally:
        doc.close()


def _create_and_process(client, title: str, files: list[tuple[str, str, str]]) -> str:
    created = client.post("/api/v1/sessions", json={"title": title})
    assert created.status_code == 201
    session_id = created.json()["id"]
    for filename, doc_type, text in files:
        up = client.post(
            f"/api/v1/sessions/{session_id}/documents",
            files=[("files", (filename, make_pdf_bytes(text), "application/pdf"))],
            data={"document_type": doc_type},
        )
        assert up.status_code == 200
    proc = client.post(f"/api/v1/sessions/{session_id}/process")
    assert proc.status_code == 200
    return session_id


def test_report_missing_session_returns_404(client):
    resp = client.get("/api/v1/sessions/non-existent-session/report.pdf")
    assert resp.status_code == 404
    assert resp.json()["code"] == "session_not_found"


def test_report_without_analysis_returns_409(client):
    session_id = _create_and_process(
        client,
        "Analizsiz oturum",
        [("idari.pdf", "idari_sartname", "Ihale adi: Test ihalesi")],
    )
    resp = client.get(f"/api/v1/sessions/{session_id}/report.pdf")
    assert resp.status_code == 409
    assert resp.json()["code"] == "analysis_not_ready"


def test_report_with_analysis_only_generates_valid_pdf(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.extraction_service.llm_client.generate", lambda *args, **kwargs: None
    )
    session_id = _create_and_process(
        client,
        "Sadece analiz oturumu",
        [
            (
                "idari.pdf",
                "idari_sartname",
                "IKN: 2025/111222\nIdare: Agri Belediyesi\nGecici teminat orani: %3\nIsin suresi: 60 gun",
            )
        ],
    )
    assert client.post(f"/api/v1/sessions/{session_id}/analyze").status_code == 200

    resp = client.get(f"/api/v1/sessions/{session_id}/report.pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/pdf")
    assert (
        f'filename="ihale_raporu_{session_id}.pdf"'
        in resp.headers.get("content-disposition", "")
    )
    assert resp.content.startswith(b"%PDF-")

    text = _extract_pdf_text(resp.content)
    assert "AĞRI BELEDİYESİ" in text
    assert "2025/111222" in text
    assert "Risk analizi henüz çalıştırılmadı." in text
    assert "nihai karar için orijinal ihale dokümanları esas alınmalıdır." in text
    assert "Sayfa 1 /" in text


def test_report_with_analysis_and_risks_turkish_unicode(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.extraction_service.llm_client.generate", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        "app.services.risk_service.llm_client.generate", lambda *args, **kwargs: None
    )
    session_id = _create_and_process(
        client,
        "Ağrı Belediyesi Şehir İçi Yol ve Çevre Düzenlemesi İhalesi",
        [
            (
                "idari.pdf",
                "idari_sartname",
                "IKN: 2025/987654\nIdare: Agri Belediyesi\n"
                "Ihale tarihi: 15.06.2025\nSon teklif tarihi: 15.06.2025\n"
                "Isin suresi: 120 gun\nGecici teminat orani: %3\n",
            ),
            (
                "teknik.pdf",
                "teknik_sartname",
                "Isin suresi: 90 gun\n"
                "Cisco Catalyst 9200 model switch temin edilecektir.\n"
                "Gunluk gecikme cezasi %0,10 oranindadir.\n",
            ),
        ],
    )
    assert client.post(f"/api/v1/sessions/{session_id}/analyze").status_code == 200

    # Inject rich Turkish Unicode characters into saved analysis to verify TTF rendering end-to-end
    analysis = load_analysis(session_id)
    assert analysis is not None
    updated_fields = [
        ExtractedField(
            field="ihale_konusu",
            value="Ağrı şehir içi yağmur suyu şebekesi ve çevre düzenleme inşaatı (ğüşİöç ĞÜŞÖÇ)",
            source_file="idari.pdf",
            page_number=1,
            confidence=0.9,
            note=None,
        )
        if f.field == "ihale_konusu"
        else f
        for f in analysis.fields
    ]
    analysis.fields = updated_fields
    save_analysis(analysis)

    assert client.post(f"/api/v1/sessions/{session_id}/risks").status_code == 200

    resp = client.get(f"/api/v1/sessions/{session_id}/report.pdf")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/pdf")
    assert resp.content.startswith(b"%PDF-")

    text = _extract_pdf_text(resp.content)
    assert "AĞRI BELEDİYESİ" in text
    assert "İhale Doküman Analiz ve Risk Raporu" in text
    assert "Ağrı Belediyesi Şehir İçi Yol ve Çevre Düzenlemesi İhalesi" in text
    assert "ğüşİöç ĞÜŞÖÇ" in text
    assert "2025/987654" in text
    assert "BELGE-CELISKI-SURE" in text
    assert "TEKNIK-MARKA-KISIT" in text
    assert "MALI-GECIKME-ORAN" in text
    assert "İdari Şartname" in text
    assert "Teknik Şartname" in text
    assert "idari.pdf" in text
    assert "teknik.pdf" in text
    assert "yapay zekâ destekli ön inceleme" in text

    # Also verify include_risks=false excludes the risk table
    resp_no_risks = client.get(f"/api/v1/sessions/{session_id}/report.pdf?include_risks=false")
    assert resp_no_risks.status_code == 200
    text_no_risks = _extract_pdf_text(resp_no_risks.content)
    assert "TEKNIK-MARKA-KISIT" not in text_no_risks
    assert "dahil edilmemiştir" in text_no_risks
