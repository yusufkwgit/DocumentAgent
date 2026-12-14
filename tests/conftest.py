import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("EMBEDDING_PROVIDER", "hash")
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "5")
    from app.core.config import get_settings
    from app.database.session import init_db, reset_engine_for_tests
    from app.main import create_app

    get_settings.cache_clear()
    reset_engine_for_tests()
    get_settings().ensure_dirs()
    init_db()
    with TestClient(create_app()) as test_client:
        yield test_client
    reset_engine_for_tests()
    get_settings.cache_clear()
