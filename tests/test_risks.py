from app.models.document import Document
from app.schemas.document import PageExtract
from app.services.llm_service import LLMResult
from app.services.risk_service import rule_based_risks
from app.services.storage_service import save_pages
from tests.helpers import make_pdf_bytes


def _create_session(client, title: str = "Risk testi") -> str:
    resp = client.post("/api/v1/sessions", json={"title": title})
    assert resp.status_code == 201
    return resp.json()["id"]


def _upload_and_process(client, session_id: str, files: list[tuple[str, str, str]]) -> None:
    for filename, doc_type, text in files:
        pdf = make_pdf_bytes(text)
        up = client.post(
            f"/api/v1/sessions/{session_id}/documents",
            files=[("files", (filename, pdf, "application/pdf"))],
            data={"document_type": doc_type},
        )
        assert up.status_code == 200
    proc = client.post(f"/api/v1/sessions/{session_id}/process")
    assert proc.status_code == 200
    assert proc.json()["failed"] == 0


def test_risks_requires_existing_session_and_processed_docs(client):
    assert client.post("/api/v1/sessions/missing-id/risks").status_code == 404
    assert client.get("/api/v1/sessions/missing-id/risks").status_code == 404

    session_id = _create_session(client)
    # No documents yet -> 409 analysis_not_ready
    no_docs = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert no_docs.status_code == 409
    assert no_docs.json()["code"] == "analysis_not_ready"

    # Uploaded but not processed -> 409 analysis_not_ready
    pdf = make_pdf_bytes("İhale adı: Test")
    up = client.post(
        f"/api/v1/sessions/{session_id}/documents",
        files=[("files", ("idari.pdf", pdf, "application/pdf"))],
        data={"document_type": "idari_sartname"},
    )
    assert up.status_code == 200
    not_proc = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert not_proc.status_code == 409
    assert not_proc.json()["code"] == "analysis_not_ready"

    # GET /risks before POST /risks -> 409 analysis_not_ready
    proc = client.post(f"/api/v1/sessions/{session_id}/process")
    assert proc.status_code == 200
    not_run = client.get(f"/api/v1/sessions/{session_id}/risks")
    assert not_run.status_code == 409
    assert not_run.json()["code"] == "analysis_not_ready"


def test_rule_based_detects_all_five_risk_areas(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.risk_service.llm_client.generate", lambda *args, **kwargs: None
    )
    session_id = _create_session(client, "Kapsamlı risk testi")
    idari_text = """
    Ihale adi: Agri Belediyesi Donanim Alimi
    Ihale tarihi: 20.05.2025
    Son teklif tarihi: 25.05.2025
    Ise baslama tarihi: 15.05.2025
    Teslim tarihi: 10.05.2025
    Isin suresi: 5 gun
    Teslim yeri: Agri Merkez Belediye Deposu
    Toplam miktar: 500 adet
    Gecici teminat orani: %1
    Fiyat farki verilmeyecektir.
    """
    teknik_text = """
    Cisco Catalyst 9200 model switch temin edilecektir.
    Isin suresi: 120 gun
    Teslim yeri: Dogubayazit Ilce Santiyesi
    Toplam miktar: 350 adet
    """
    sozlesme_text = """
    Kesin teminat orani: %4
    Gunluk gecikme cezasi sozlesme bedelinin binde bir (%0,10) oraninda uygulanir.
    Fiyat farki verilecektir.
    """
    _upload_and_process(
        client,
        session_id,
        [
            ("idari.pdf", "idari_sartname", idari_text),
            ("teknik.pdf", "teknik_sartname", teknik_text),
            ("sozlesme.pdf", "sozlesme_tasarisi", sozlesme_text),
        ],
    )

    resp = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert resp.status_code == 200
    body = resp.json()
    assert body["session_id"] == session_id
    assert body["llm_used"] is False
    assert body["high_count"] == sum(1 for r in body["risks"] if r["severity"] == "yuksek")
    assert body["medium_count"] == sum(1 for r in body["risks"] if r["severity"] == "orta")
    assert body["low_count"] == sum(1 for r in body["risks"] if r["severity"] == "dusuk")

    codes = {item["code"]: item for item in body["risks"]}
    assert "BELGE-CELISKI-SURE" in codes
    assert "BELGE-CELISKI-YER" in codes
    assert "BELGE-CELISKI-MIKTAR" in codes
    assert "TAKVIM-TARIH-TUTARSIZLIK" in codes
    assert "TAKVIM-BASLAMA-TUTARSIZLIK" in codes
    assert "TAKVIM-KISA-SURE" in codes
    assert "MALI-GECIKME-ORAN" in codes
    assert "MALI-GECICI-TEMINAT" in codes
    assert "MALI-KESIN-TEMINAT" in codes
    assert "MALI-FIYAT-FARKI-CELISKI" in codes
    assert "TEKNIK-MARKA-KISIT" in codes

    brand_risk = codes["TEKNIK-MARKA-KISIT"]
    assert brand_risk["category"] == "teknik"
    assert brand_risk["severity"] == "yuksek"
    assert brand_risk["sources"][0]["document_name"] == "teknik.pdf"
    assert brand_risk["sources"][0]["document_type"] == "teknik_sartname"
    assert brand_risk["sources"][0]["page"] == 1
    assert "Cisco" in brand_risk["sources"][0]["quote"]

    # Persisted GET /risks matches POST /risks
    fetched = client.get(f"/api/v1/sessions/{session_id}/risks")
    assert fetched.status_code == 200
    assert fetched.json() == body


def test_missing_critical_info_and_uncertain_penalty(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.risk_service.llm_client.generate", lambda *args, **kwargs: None
    )
    session_id = _create_session(client, "Eksik bilgi testi")
    _upload_and_process(
        client,
        session_id,
        [
            (
                "taslak.pdf",
                "diger",
                "Ihale adi: Malzeme Alimi\nGecikme halinde idarece belirlenecek ceza uygulanir.",
            )
        ],
    )
    resp = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert resp.status_code == 200
    body = resp.json()
    codes = {item["code"]: item for item in body["risks"]}
    assert "MALI-GECIKME-BELIRSIZ" in codes
    assert "EKSIK-KRITIK-BILGI" in codes
    missing_desc = codes["EKSIK-KRITIK-BILGI"]["description"].lower()
    assert "son başvuru" in missing_desc
    assert "teminat" in missing_desc
    assert "işin süresi" in missing_desc


def test_clean_compliant_documents_and_veya_dengi_pass(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.risk_service.llm_client.generate", lambda *args, **kwargs: None
    )
    session_id = _create_session(client, "Uyumlu ihale")
    idari = """
    Ihale tarihi: 10.05.2025
    Son teklif tarihi: 10.05.2025
    Ise baslama tarihi: 01.06.2025
    Teslim tarihi: 30.08.2025
    Isin suresi: 90 gun
    Teslim yeri: Agri Belediyesi Merkez Deposu
    Toplam miktar: 100 adet
    Gecici teminat orani: %3
    """
    teknik = """
    Isin suresi: 90 gun
    Teslim yeri: Agri Belediyesi Merkez Deposu
    Toplam miktar: 100 adet
    Canon iR-2625i marka veya dengi fotokopi makinesi temin edilecektir.
    """
    sozlesme = """
    Isin suresi: 90 gun
    Kesin teminat orani: %6
    Gunluk gecikme cezasi sozlesme bedelinin %0,05 (on binde bes) oraninda uygulanir.
    Fiyat farki verilecektir.
    """
    _upload_and_process(
        client,
        session_id,
        [
            ("idari.pdf", "idari_sartname", idari),
            ("teknik.pdf", "teknik_sartname", teknik),
            ("sozlesme.pdf", "sozlesme_tasarisi", sozlesme),
        ],
    )
    # Run structured analysis first to also verify compatibility with saved analysis.json
    monkeypatch.setattr(
        "app.services.extraction_service.llm_client.generate", lambda *args, **kwargs: None
    )
    assert client.post(f"/api/v1/sessions/{session_id}/analyze").status_code == 200

    resp = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert resp.status_code == 200
    body = resp.json()
    assert body["risks"] == []
    assert body["high_count"] == 0
    assert body["medium_count"] == 0
    assert body["low_count"] == 0


def test_mock_llm_grounded_vs_hallucinated_and_error_fallback(client, monkeypatch):
    session_id = _create_session(client, "Hibrit LLM testi")
    doc_text = """
    Ihale tarihi: 10.05.2025
    Son teklif tarihi: 10.05.2025
    Isin suresi: 60 gun
    Gecici teminat orani: %3
    Kesin teminat orani: %6
    Gunluk gecikme cezasi %0,04 olarak uygulanir.
    Odeme yuklenicinin talebi halinde belirsiz bir tarihte yapilacaktir.
    """
    _upload_and_process(client, session_id, [("idari.pdf", "idari_sartname", doc_text)])

    mock_json = """
    {
      "summary": "Ödeme takvimi netleştirilmelidir.",
      "risks": [
        {
          "code": "LLM-ODEME-BELIRSIZ",
          "title": "Ödeme takvimi belirsiz",
          "severity": "orta",
          "category": "mali",
          "description": "Ödeme zamanı belirsiz bırakılmıştır.",
          "recommendation": "Hakediş ödeme süresini net gün olarak yazın.",
          "sources": [
            {
              "document_name": "idari.pdf",
              "document_type": "idari_sartname",
              "page": 1,
              "quote": "Odeme yuklenicinin talebi halinde belirsiz bir tarihte yapilacaktir."
            }
          ]
        },
        {
          "code": "LLM-HAYALI-RISK",
          "title": "Uydurma belge riski",
          "severity": "yuksek",
          "category": "hukuki",
          "description": "Olmayan dosyadan risk.",
          "recommendation": "Kontrol edin.",
          "sources": [
            {
              "document_name": "olmayan_dosya.pdf",
              "document_type": "diger",
              "page": 1,
              "quote": "Bu cümle hiçbir belgede yok."
            }
          ]
        }
      ]
    }
    """
    monkeypatch.setattr(
        "app.services.risk_service.llm_client.generate",
        lambda *args, **kwargs: LLMResult(text=mock_json, provider="ollama"),
    )
    resp = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert resp.status_code == 200
    body = resp.json()
    assert body["llm_used"] is True
    assert body["llm_provider"] == "ollama"
    codes = {item["code"] for item in body["risks"]}
    assert "LLM-ODEME-BELIRSIZ" in codes
    assert "LLM-HAYALI-RISK" not in codes
    assert body["medium_count"] == 1

    # Now simulate LLM failure -> falls back cleanly without crashing
    def _boom(*args, **kwargs):
        raise RuntimeError("ollama baglanti hatasi")

    monkeypatch.setattr("app.services.risk_service.llm_client.generate", _boom)
    fallback = client.post(f"/api/v1/sessions/{session_id}/risks")
    assert fallback.status_code == 200
    fb_body = fallback.json()
    assert fb_body["llm_used"] is False
    assert fb_body["warnings"]
    assert "RuntimeError" in fb_body["warnings"][0]


def test_rule_based_unicode_turkish_pages(client):
    session_id = "unicode-risk-session"
    doc1 = Document(
        id="doc-u1",
        session_id=session_id,
        original_filename="idari.pdf",
        stored_filename="doc-u1.pdf",
        document_type="idari_sartname",
        status="processed",
    )
    doc2 = Document(
        id="doc-u2",
        session_id=session_id,
        original_filename="teknik.pdf",
        stored_filename="doc-u2.pdf",
        document_type="teknik_sartname",
        status="processed",
    )
    save_pages(
        session_id,
        doc1.id,
        [
            PageExtract(
                page_number=1,
                text=(
                    "İhale tarihi: 15.06.2025\n"
                    "Son teklif tarihi: 15.06.2025\n"
                    "İşin süresi: 120 gün\n"
                    "Geçici teminat oranı: %3\n"
                    "Günlük gecikme cezası on binde beş oranındadır."
                ),
                extraction_method="native",
                char_count=160,
            )
        ],
    )
    save_pages(
        session_id,
        doc2.id,
        [
            PageExtract(
                page_number=2,
                text=(
                    "İşin süresi: 90 gün\n"
                    "Dell PowerEdge R750 marka sunucu sağlanacaktır."
                ),
                extraction_method="native",
                char_count=70,
            )
        ],
    )
    risks = rule_based_risks(session_id, [doc1, doc2])
    codes = {item.code for item in risks}
    assert "BELGE-CELISKI-SURE" in codes
    assert "TEKNIK-MARKA-KISIT" in codes
    assert "EKSIK-KRITIK-BILGI" not in codes

