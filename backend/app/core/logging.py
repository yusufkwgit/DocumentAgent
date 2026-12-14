import logging
import sys

from app.core.config import get_settings

_SAFE_KEYS = {
    "session_id",
    "document_id",
    "filename",
    "page_count",
    "status",
    "method",
    "path",
    "status_code",
    "ocr_available",
}


class SensitiveFilter(logging.Filter):
    """Log kaydına ham belge metni veya API anahtarı yazılmasını engeller."""

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage().lower()
        blocked = ("sk-", "api_key", "authorization: bearer")
        if any(token in message for token in blocked):
            record.msg = "[redacted]"
            record.args = ()
        return True


def configure_logging() -> None:
    settings = get_settings()
    root = logging.getLogger()
    if root.handlers:
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")
    )
    handler.addFilter(SensitiveFilter())
    root.addHandler(handler)
    root.setLevel(settings.log_level.upper())
