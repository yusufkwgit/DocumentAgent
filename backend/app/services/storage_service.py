import json
import shutil
from pathlib import Path
from uuid import uuid4

from app.core.config import get_settings
from app.schemas.document import PageExtract


def session_upload_dir(session_id: str) -> Path:
    path = get_settings().uploads_dir / session_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def session_processed_dir(session_id: str) -> Path:
    path = get_settings().processed_dir / session_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def store_pdf(session_id: str, data: bytes) -> tuple[str, Path]:
    document_id = str(uuid4())
    path = session_upload_dir(session_id) / f"{document_id}.pdf"
    path.write_bytes(data)
    return document_id, path


def save_pages(session_id: str, document_id: str, pages: list[PageExtract]) -> Path:
    path = session_processed_dir(session_id) / f"{document_id}.json"
    payload = {
        "document_id": document_id,
        "pages": [page.model_dump() for page in pages],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_pages(session_id: str, document_id: str) -> list[PageExtract]:
    path = session_processed_dir(session_id) / f"{document_id}.json"
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    return [PageExtract.model_validate(item) for item in payload.get("pages", [])]


def delete_session_files(session_id: str) -> None:
    settings = get_settings()
    for root in (settings.uploads_dir, settings.processed_dir, settings.reports_dir):
        target = root / session_id
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
