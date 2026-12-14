from pathlib import Path

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import (
    FileTooLargeError,
    InvalidPdfError,
    UnsupportedFileError,
)

PDF_MAGIC = b"%PDF"
ALLOWED_SUFFIX = ".pdf"


def sanitize_filename(name: str) -> str:
    base = Path(name or "belge.pdf").name.replace("\x00", "")
    if not base.lower().endswith(ALLOWED_SUFFIX):
        base = f"{base}.pdf"
    return base[:200]


def validate_upload_meta(file: UploadFile) -> str:
    filename = sanitize_filename(file.filename or "")
    suffix = Path(filename).suffix.lower()
    content_type = (file.content_type or "").lower()
    if suffix != ALLOWED_SUFFIX:
        raise UnsupportedFileError(filename)
    if content_type and content_type not in {
        "application/pdf",
        "application/octet-stream",
        "application/x-pdf",
        "",
    }:
        if "pdf" not in content_type:
            raise UnsupportedFileError(filename)
    return filename


def ensure_size_limit(data: bytes, filename: str) -> None:
    settings = get_settings()
    if len(data) > settings.max_upload_bytes:
        raise FileTooLargeError(filename, settings.max_upload_mb)
    if len(data) < 5:
        raise InvalidPdfError(filename, "Dosya boş.")


def ensure_pdf_magic(data: bytes, filename: str) -> None:
    head = data[:8].lstrip()
    if not head.startswith(PDF_MAGIC):
        raise InvalidPdfError(filename, "PDF imzası (sihirli bayt) bulunamadı.")
