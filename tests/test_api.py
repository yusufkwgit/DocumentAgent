from tests.helpers import make_encrypted_pdf_bytes, make_pdf_bytes


def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert "ocr_available" in body


def test_session_crud_and_pdf_pipeline(client):
    created = client.post("/api/v1/sessions", json={"title": "Test ihalesi"})
    assert created.status_code == 201
    session_id = created.json()["id"]

    listed = client.get("/api/v1/sessions")
    assert any(item["id"] == session_id for item in listed.json())

    pdf = make_pdf_bytes("Madde 12 Son teklif tarihi 20.01.2025 saat 14:00.")
    upload = client.post(
        f"/api/v1/sessions/{session_id}/documents",
        files=[("files", ("idari.pdf", pdf, "application/pdf"))],
        data={"document_type": "idari_sartname"},
    )
    assert upload.status_code == 200
    document = upload.json()[0]
    assert document["page_count"] == 1
    assert document["status"] == "uploaded"

    processed = client.post(f"/api/v1/sessions/{session_id}/process")
    assert processed.status_code == 200
    assert processed.json()["processed"] == 1
    assert processed.json()["failed"] == 0

    pages = client.get(
        f"/api/v1/sessions/{session_id}/documents/{document['id']}/pages"
    )
    assert pages.status_code == 200
    text = pages.json()["pages"][0]["text"]
    assert "Son teklif" in text
    assert "14:00" in text

    deleted = client.delete(f"/api/v1/sessions/{session_id}")
    assert deleted.status_code == 204
    missing = client.get(f"/api/v1/sessions/{session_id}")
    assert missing.status_code == 404


def test_reject_non_pdf(client):
    created = client.post("/api/v1/sessions", json={"title": "Red testi"})
    session_id = created.json()["id"]
    response = client.post(
        f"/api/v1/sessions/{session_id}/documents",
        files=[("files", ("notlar.txt", b"hello", "text/plain"))],
    )
    assert response.status_code == 400
    assert response.json()["code"] == "unsupported_file"


def test_reject_encrypted_pdf(client):
    created = client.post("/api/v1/sessions", json={"title": "Sifreli"})
    session_id = created.json()["id"]
    response = client.post(
        f"/api/v1/sessions/{session_id}/documents",
        files=[("files", ("gizli.pdf", make_encrypted_pdf_bytes(), "application/pdf"))],
    )
    assert response.status_code == 400
    assert response.json()["code"] == "encrypted_pdf"


def test_missing_session(client):
    response = client.get("/api/v1/sessions/not-a-real-id")
    assert response.status_code == 404
