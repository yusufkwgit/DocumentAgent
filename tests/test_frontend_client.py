import httpx
import pytest

from frontend.api_client import ApiClientError, DocumentAgentClient
from tests.helpers import make_pdf_bytes


def test_client_end_to_end_with_fastapi(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.extraction_service.llm_client.generate", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        "app.services.risk_service.llm_client.generate", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(
        "app.services.qa_service.llm_client.generate", lambda *args, **kwargs: None
    )

    api = DocumentAgentClient(client=client)

    # Health
    health = api.health()
    assert health["status"] == "ok"

    # Session CRUD & consent
    created = api.create_session("Arayüz İhalesi", notes="Ön inceleme")
    session_id = created["id"]
    assert created["allow_external_llm"] is False

    sessions = api.list_sessions()
    assert any(item["id"] == session_id for item in sessions)

    detail = api.get_session(session_id)
    assert detail["title"] == "Arayüz İhalesi"

    consented = api.update_consent(session_id, True)
    assert consented["allow_external_llm"] is True

    # Upload, list, process, pages
    pdf_bytes = make_pdf_bytes(
        "IKN: 2025/445566\n"
        "Idare: Agri Belediyesi\n"
        "Ihale tarihi: 10.07.2025\n"
        "Son teklif tarihi: 10.07.2025\n"
        "Isin suresi: 5 gun\n"
        "Gecici teminat orani: %3\n"
        "Gunluk gecikme cezasi %0,05 oranindadir.\n"
    )
    uploaded = api.upload_documents(
        session_id,
        [("idari.pdf", pdf_bytes)],
        document_type="idari_sartname",
    )
    assert len(uploaded) == 1
    doc_id = uploaded[0]["id"]

    docs = api.list_documents(session_id)
    assert len(docs) == 1

    processed = api.process_documents(session_id)
    assert processed["processed"] == 1
    assert processed["failed"] == 0

    pages = api.get_document_pages(session_id, doc_id)
    assert len(pages["pages"]) == 1

    # Analyze & GET analysis
    analyzed = api.analyze_session(session_id)
    assert analyzed["session_id"] == session_id
    fetched_analysis = api.get_analysis(session_id)
    fields = {item["field"]: item for item in fetched_analysis["fields"]}
    assert fields["ikn"]["value"] == "2025/445566"

    # Risks & GET risks
    risks = api.analyze_risks(session_id)
    assert risks["session_id"] == session_id
    assert any(item["code"] == "TAKVIM-KISA-SURE" for item in risks["risks"])
    assert api.get_risks(session_id) == risks

    # Q&A
    qa = api.ask_question(session_id, "Gecici teminat orani nedir?")
    assert qa["found"] is True
    assert "%3" in qa["answer"]

    # PDF Report
    report_pdf = api.download_report_pdf(session_id)
    assert report_pdf.startswith(b"%PDF-")

    # Delete session & verify 404 error translation
    api.delete_session(session_id)
    with pytest.raises(ApiClientError) as exc_info:
        api.get_session(session_id)
    assert exc_info.value.status_code == 404
    assert exc_info.value.code == "session_not_found"
    assert "bulunamadı" in exc_info.value.message


def test_client_error_translation_409_and_connection_errors(client):
    api = DocumentAgentClient(client=client)
    created = api.create_session("Boş Oturum")
    session_id = created["id"]

    with pytest.raises(ApiClientError) as not_ready:
        api.get_analysis(session_id)
    assert not_ready.value.status_code == 409
    assert not_ready.value.code == "analysis_not_ready"

    def _connect_error(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    offline_http = httpx.Client(
        transport=httpx.MockTransport(_connect_error),
        base_url="http://127.0.0.1:8000",
    )
    offline_api = DocumentAgentClient(client=offline_http)
    with pytest.raises(ApiClientError) as conn_exc:
        offline_api.health()
    assert conn_exc.value.code == "connection_error"
    assert "bağlanılamadı" in conn_exc.value.message.lower()

    def _timeout_error(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    slow_http = httpx.Client(
        transport=httpx.MockTransport(_timeout_error),
        base_url="http://127.0.0.1:8000",
    )
    slow_api = DocumentAgentClient(client=slow_http)
    with pytest.raises(ApiClientError) as timeout_exc:
        slow_api.health()
    assert timeout_exc.value.code == "timeout_error"
    assert "zaman aşımına" in timeout_exc.value.message.lower()


def test_frontend_app_imports_cleanly():
    import frontend.app as app_module

    assert hasattr(app_module, "main")
