import pytest

from app.budget import Ledger, ResultCache, connect
from app.config import Settings
from app.generation_client import GenerationClient


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("FAL_MODE", "mock")
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("BUDGET_PHASE", "dev")
    monkeypatch.setenv("ENABLE_MUSIC", "true")
    monkeypatch.setenv("ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.delenv("FAL_KEY", raising=False)
    return Settings.from_env()


@pytest.fixture
def gen(settings):
    conn = connect(settings.db_path)
    return GenerationClient(settings, Ledger(conn), ResultCache(conn))
