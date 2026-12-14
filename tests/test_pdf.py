from pathlib import Path

from app.core.exceptions import EncryptedPdfError, InvalidPdfError
from app.core.security import ensure_pdf_magic, sanitize_filename
from app.services.pdf_service import extract_pages, inspect_pdf
from app.utils.article_parser import article_hints
from tests.helpers import make_encrypted_pdf_bytes, make_pdf_bytes
import pytest


def test_sanitize_filename_strips_path():
    assert sanitize_filename(r"..\..\secret.exe.pdf") == "secret.exe.pdf"
    assert sanitize_filename("idari şartname.PDF").lower().endswith(".pdf")


def test_pdf_magic_rejects_non_pdf():
    with pytest.raises(InvalidPdfError):
        ensure_pdf_magic(b"not a pdf", "x.txt")


def test_extract_turkish_text_and_article(tmp_path: Path):
    pdf_path = tmp_path / "ornek.pdf"
    pdf_path.write_bytes(
        make_pdf_bytes("Madde 10 - Geçici teminat oranı yüzde üçtür. İşin süresi 120 gündür.")
    )
    pages, _warnings = extract_pages(pdf_path, "ornek.pdf")
    assert len(pages) == 1
    assert "Geçici teminat" in pages[0].text
    assert "üç" in pages[0].text
    assert any("10" in hint for hint in pages[0].article_hints)
    assert pages[0].extraction_method in {"native", "mixed"}


def test_inspect_page_count(tmp_path: Path):
    pdf_path = tmp_path / "multi.pdf"
    pdf_path.write_bytes(make_pdf_bytes("metin", pages=3))
    count, ok = inspect_pdf(pdf_path, "multi.pdf")
    assert ok
    assert count == 3


def test_encrypted_pdf_rejected(tmp_path: Path):
    pdf_path = tmp_path / "locked.pdf"
    pdf_path.write_bytes(make_encrypted_pdf_bytes())
    with pytest.raises(EncryptedPdfError):
        inspect_pdf(pdf_path, "locked.pdf")


def test_corrupt_pdf_rejected(tmp_path: Path):
    pdf_path = tmp_path / "bozuk.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nthis is not a valid pdf body")
    with pytest.raises(InvalidPdfError):
        inspect_pdf(pdf_path, "bozuk.pdf")


def test_article_hints():
    text = "Madde 7 İş deneyim belgesi. 10.1 Benzer iş tanımı."
    hints = article_hints(text)
    assert "Madde 7" in hints
