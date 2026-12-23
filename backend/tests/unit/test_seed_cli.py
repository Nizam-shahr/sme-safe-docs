import pytest

from app.config import get_settings
from app.db import seed

OWNER_URL = "postgresql+psycopg://safedocs_owner:pw@127.0.0.1:5432/safedocs"


def test_seed_refuses_to_run_without_a_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MIGRATIONS_DATABASE_URL", raising=False)
    monkeypatch.setenv("SEED_DEMO_PASSWORD", "long-enough-password")
    with pytest.raises(SystemExit, match="MIGRATIONS_DATABASE_URL"):
        seed.main()


@pytest.mark.parametrize("password", ["", "short"])
def test_seed_refuses_a_missing_or_short_password(
    monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    monkeypatch.setenv("MIGRATIONS_DATABASE_URL", OWNER_URL)
    monkeypatch.setenv("SEED_DEMO_PASSWORD", password)
    with pytest.raises(SystemExit, match="SEED_DEMO_PASSWORD"):
        seed.main()


def test_get_settings_reads_the_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", OWNER_URL)
    monkeypatch.setenv("JWT_SECRET", "y" * 40)
    monkeypatch.setenv("PII_VAULT_KEY", "A" * 43 + "=")
    get_settings.cache_clear()
    try:
        assert get_settings().jwt_secret == "y" * 40
    finally:
        get_settings.cache_clear()
