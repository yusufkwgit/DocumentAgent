from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_WINDOWS_TESSERACT_CANDIDATES = [
    Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
    Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
]


def _configure_tesseract_cmd() -> str | None:
    settings = get_settings()
    try:
        import pytesseract
    except ImportError:
        return None

    if settings.tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd
        return settings.tesseract_cmd
    for candidate in _WINDOWS_TESSERACT_CANDIDATES:
        if candidate.exists():
            pytesseract.pytesseract.tesseract_cmd = str(candidate)
            return str(candidate)
    return None


def ocr_available() -> bool:
    try:
        import pytesseract
    except ImportError:
        return False
    _configure_tesseract_cmd()
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def ocr_image(image: Image.Image) -> tuple[str, str | None]:
    """Görüntüden metin çıkarır. Tesseract yoksa hata mesajı döner, çökmez."""
    settings = get_settings()
    try:
        import pytesseract
    except ImportError:
        return "", "pytesseract yüklü değil."

    _configure_tesseract_cmd()
    try:
        text = pytesseract.image_to_string(image, lang=settings.ocr_language)
        return (text or "").strip(), None
    except pytesseract.TesseractNotFoundError:
        logger.warning("Tesseract bulunamadı; OCR atlandı.")
        return "", "Tesseract OCR bu makinede kurulu değil."
    except pytesseract.TesseractError as exc:
        logger.warning("OCR hatası (metin loglanmadı): %s", type(exc).__name__)
        return "", "OCR çalıştırılamadı. Türkçe dil paketini kontrol edin."
