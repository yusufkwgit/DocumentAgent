class AppError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "app_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class SessionNotFoundError(AppError):
    def __init__(self, session_id: str):
        super().__init__(
            f"Analiz oturumu bulunamadı: {session_id}",
            status_code=404,
            code="session_not_found",
        )


class DocumentNotFoundError(AppError):
    def __init__(self, document_id: str):
        super().__init__(
            f"Belge bulunamadı: {document_id}",
            status_code=404,
            code="document_not_found",
        )


class UnsupportedFileError(AppError):
    def __init__(self, filename: str):
        super().__init__(
            f"Yalnızca PDF dosyaları kabul edilir: {filename}",
            status_code=400,
            code="unsupported_file",
        )


class FileTooLargeError(AppError):
    def __init__(self, filename: str, max_mb: int):
        super().__init__(
            f"Dosya boyutu sınırı aşıldı ({filename}). En fazla {max_mb} MB yüklenebilir.",
            status_code=413,
            code="file_too_large",
        )


class InvalidPdfError(AppError):
    def __init__(self, filename: str, reason: str = "Dosya bozuk veya PDF değil."):
        super().__init__(
            f"PDF okunamadı ({filename}): {reason}",
            status_code=400,
            code="invalid_pdf",
        )


class EncryptedPdfError(AppError):
    def __init__(self, filename: str):
        super().__init__(
            f"Şifreli PDF işlenemez: {filename}",
            status_code=400,
            code="encrypted_pdf",
        )


class FileLimitError(AppError):
    def __init__(self, max_files: int):
        super().__init__(
            f"Bu oturuma en fazla {max_files} dosya yüklenebilir.",
            status_code=400,
            code="file_limit",
        )


class AnalysisNotReadyError(AppError):
    def __init__(self):
        super().__init__(
            "Bu oturumda işlenmiş belge yok. Önce PDF yükleyip analizi başlatın.",
            status_code=409,
            code="analysis_not_ready",
        )


class ExternalLlmDeniedError(AppError):
    def __init__(self):
        super().__init__(
            "Bulut LLM kullanımı için hem sistem ayarında hem oturumda açık onay gerekir.",
            status_code=403,
            code="external_llm_denied",
        )


class LlmNotConfiguredError(AppError):
    def __init__(self, provider: str):
        super().__init__(
            f"LLM sağlayıcısı yapılandırılmamış veya erişilemiyor: {provider}",
            status_code=503,
            code="llm_not_configured",
        )
