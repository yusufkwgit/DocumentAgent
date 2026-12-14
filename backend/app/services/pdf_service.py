from __future__ import annotations

import io
import logging
from pathlib import Path

import pymupdf
from PIL import Image

from app.core.config import get_settings
from app.core.exceptions import EncryptedPdfError, InvalidPdfError
from app.schemas.document import PageExtract, TableBlock
from app.services.ocr_service import ocr_available, ocr_image
from app.utils.article_parser import article_hints

logger = logging.getLogger(__name__)


def inspect_pdf(path: Path, filename: str) -> tuple[int, bool]:
    try:
        document = pymupdf.open(path)
    except Exception as exc:
        raise InvalidPdfError(filename, "Dosya bozuk veya açılamadı.") from exc
    try:
        if document.is_encrypted or document.needs_pass:
            raise EncryptedPdfError(filename)
        return document.page_count, True
    finally:
        document.close()


def _page_image(page: pymupdf.Page, scale: float = 2.0) -> Image.Image:
    matrix = pymupdf.Matrix(scale, scale)
    pixmap = page.get_pixmap(matrix=matrix, alpha=False)
    return Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")


def _extract_tables(pdf_path: Path, page_index: int) -> list[TableBlock]:
    try:
        import pdfplumber
    except ImportError:
        return []
    try:
        with pdfplumber.open(pdf_path) as plumber:
            if page_index >= len(plumber.pages):
                return []
            tables = plumber.pages[page_index].extract_tables() or []
    except Exception:
        logger.warning("Tablo çıkarımı atlandı (sayfa %s).", page_index + 1)
        return []

    blocks: list[TableBlock] = []
    for table in tables:
        rows = [[cell if cell is not None else "" for cell in row] for row in table if row]
        if not rows:
            continue
        n_cols = max(len(row) for row in rows)
        lines = [" | ".join(row) for row in rows]
        blocks.append(
            TableBlock(n_rows=len(rows), n_cols=n_cols, text="\n".join(lines))
        )
    return blocks


def extract_pages(path: Path, filename: str) -> tuple[list[PageExtract], list[str]]:
    settings = get_settings()
    warnings: list[str] = []
    try:
        document = pymupdf.open(path)
    except Exception as exc:
        raise InvalidPdfError(filename, "Dosya bozuk veya açılamadı.") from exc

    try:
        if document.is_encrypted or document.needs_pass:
            raise EncryptedPdfError(filename)

        pages: list[PageExtract] = []
        tesseract_ok = ocr_available()
        if not tesseract_ok:
            warnings.append(
                "Tesseract OCR kurulu değil. Taranmış sayfalar metinsiz kalabilir."
            )

        for index in range(document.page_count):
            page = document[index]
            native = (page.get_text("text") or "").replace("\x00", "").strip()
            tables = _extract_tables(path, index)
            table_text = "\n\n".join(block.text for block in tables)
            ocr_text = ""
            ocr_error = None
            method: str = "native"

            if len(native) < settings.ocr_min_chars:
                if tesseract_ok:
                    image = _page_image(page)
                    ocr_text, ocr_error = ocr_image(image)
                    if ocr_text:
                        method = "mixed" if native else "ocr"
                    elif native:
                        method = "native"
                    else:
                        method = "empty"
                        if ocr_error:
                            warnings.append(f"Sayfa {index + 1}: {ocr_error}")
                else:
                    method = "native" if native else "empty"
                    ocr_error = "Tesseract OCR kurulu değil."

            combined_parts = [part for part in (native, table_text, ocr_text) if part]
            combined = "\n\n".join(combined_parts)
            if not combined:
                method = "empty"

            pages.append(
                PageExtract(
                    page_number=index + 1,
                    text=combined,
                    extraction_method=method,  # type: ignore[arg-type]
                    article_hints=article_hints(combined),
                    tables=tables,
                    char_count=len(combined),
                    ocr_error=ocr_error,
                )
            )
        return pages, warnings
    finally:
        document.close()
