from __future__ import annotations

from typing import Any

import httpx

_DEFAULT_ERROR_BY_STATUS: dict[int, str] = {
    400: "Geçersiz istek veya desteklenmeyen dosya biçimi.",
    403: "Bulut LLM kullanımı için sistem ve oturum onayı gereklidir.",
    404: "İstenen ihale oturumu veya belge bulunamadı.",
    409: "İşlem henüz hazır değil. Önce belgeleri yükleyip işleyin veya analizi başlatın.",
    413: "Yüklenen dosya boyutu izin verilen sınırı aşıyor.",
    422: "Gönderilen veriler doğrulanamadı. Lütfen alanları kontrol edin.",
    503: "Yapay zekâ servisi şu anda yapılandırılmamış veya erişilemiyor.",
}

_FRIENDLY_BY_CODE: dict[str, str] = {
    "session_not_found": "Seçili ihale oturumu bulunamadı (silinmiş olabilir).",
    "document_not_found": "İstenen belge bu oturumda bulunamadı.",
    "analysis_not_ready": "İşlem henüz hazır değil. Önce PDF belgelerini yükleyip işleyin veya analizi başlatın.",
}


class ApiClientError(Exception):
    """Turkish user-friendly exception raised for backend HTTP or connection failures."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class DocumentAgentClient:
    """Thin HTTP client wrapping all DocumentAgent FastAPI v1 endpoints."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        timeout: float = 120.0,
        client: httpx.Client | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._owns_client = client is None
        self._client = client or httpx.Client(base_url=self.base_url, timeout=timeout)

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self._client.request(method, f"/api/v1{path}", **kwargs)
        except httpx.ConnectError as exc:
            raise ApiClientError(
                "API sunucusuna bağlanılamadı. Lütfen arka uç (uvicorn) sunucusunun çalıştığından emin olun.",
                code="connection_error",
            ) from exc
        except httpx.TimeoutException as exc:
            raise ApiClientError(
                "Sunucu yanıtı zaman aşımına uğradı. Lütfen tekrar deneyin.",
                code="timeout_error",
            ) from exc
        except httpx.RequestError as exc:
            raise ApiClientError(
                f"Ağ bağlantı hatası oluştu: {exc}",
                code="request_error",
            ) from exc

        if response.status_code >= 400:
            self._raise_http_error(response)
        return response

    def _raise_http_error(self, response: httpx.Response) -> None:
        code: str | None = None
        detail: str | None = None
        try:
            payload = response.json()
            if isinstance(payload, dict):
                raw_code = payload.get("code")
                code = str(raw_code) if raw_code else None
                raw_msg = payload.get("message") or payload.get("detail")
                if isinstance(raw_msg, str) and raw_msg.strip():
                    detail = raw_msg.strip()
        except Exception:
            detail = None

        if detail:
            message = detail
        elif code and code in _FRIENDLY_BY_CODE:
            message = _FRIENDLY_BY_CODE[code]
        else:
            message = _DEFAULT_ERROR_BY_STATUS.get(
                response.status_code,
                f"Sunucu beklenmeyen bir hata döndürdü (HTTP {response.status_code}).",
            )

        raise ApiClientError(
            message,
            status_code=response.status_code,
            code=code,
        )

    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health").json()

    def list_sessions(self) -> list[dict[str, Any]]:
        return self._request("GET", "/sessions").json()

    def create_session(self, title: str, notes: str | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {"title": title}
        if notes is not None:
            payload["notes"] = notes
        return self._request("POST", "/sessions", json=payload).json()

    def get_session(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/sessions/{session_id}").json()

    def delete_session(self, session_id: str) -> None:
        self._request("DELETE", f"/sessions/{session_id}")

    def update_consent(self, session_id: str, allow_external_llm: bool) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/sessions/{session_id}/consent",
            json={"allow_external_llm": allow_external_llm},
        ).json()

    def upload_documents(
        self,
        session_id: str,
        files: list[tuple[str, bytes]],
        document_type: str = "diger",
    ) -> list[dict[str, Any]]:
        multipart = [
            ("files", (filename, content, "application/pdf"))
            for filename, content in files
        ]
        return self._request(
            "POST",
            f"/sessions/{session_id}/documents",
            files=multipart,
            data={"document_type": document_type},
        ).json()

    def list_documents(self, session_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/sessions/{session_id}/documents").json()

    def get_document_pages(self, session_id: str, document_id: str) -> dict[str, Any]:
        return self._request(
            "GET", f"/sessions/{session_id}/documents/{document_id}/pages"
        ).json()

    def process_documents(self, session_id: str) -> dict[str, Any]:
        return self._request("POST", f"/sessions/{session_id}/process").json()

    def analyze_session(self, session_id: str) -> dict[str, Any]:
        return self._request("POST", f"/sessions/{session_id}/analyze").json()

    def get_analysis(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/sessions/{session_id}/analysis").json()

    def analyze_risks(self, session_id: str) -> dict[str, Any]:
        return self._request("POST", f"/sessions/{session_id}/risks").json()

    def get_risks(self, session_id: str) -> dict[str, Any]:
        return self._request("GET", f"/sessions/{session_id}/risks").json()

    def ask_question(self, session_id: str, question: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/sessions/{session_id}/qa",
            json={"question": question},
        ).json()

    def download_report_pdf(self, session_id: str, *, include_risks: bool = True) -> bytes:
        response = self._request(
            "GET",
            f"/sessions/{session_id}/report.pdf",
            params={"include_risks": str(include_risks).lower()},
        )
        return response.content
