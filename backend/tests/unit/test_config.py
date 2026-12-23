import base64

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings, load_settings
from app.main import app

VALID = {
    "DATABASE_URL": "postgresql+psycopg://safedocs_app:pw@127.0.0.1:5432/safedocs",
    "JWT_SECRET": "x" * 32,
    "JWT_EXPIRES_MINUTES": "15",
    "PII_VAULT_KEY": base64.b64encode(bytes(range(32))).decode(),
}


def test_settings_are_read_from_the_environment() -> None:
    settings = load_settings(VALID)
    assert settings.database_url == VALID["DATABASE_URL"]
    assert settings.jwt_expires_minutes == 15
    assert settings.pii_vault_key == bytes(range(32))


def test_expiry_defaults_to_60_minutes() -> None:
    env = {k: v for k, v in VALID.items() if k != "JWT_EXPIRES_MINUTES"}
    assert load_settings(env).jwt_expires_minutes == 60


@pytest.mark.parametrize("missing", ["DATABASE_URL", "JWT_SECRET", "PII_VAULT_KEY"])
def test_missing_required_setting_is_an_error(missing: str) -> None:
    env = {k: v for k, v in VALID.items() if k != missing}
    with pytest.raises(RuntimeError, match=missing):
        load_settings(env)


def test_short_jwt_secret_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="32"):
        load_settings({**VALID, "JWT_SECRET": "too-short"})


def test_vault_key_that_is_not_32_bytes_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="PII_VAULT_KEY"):
        load_settings({**VALID, "PII_VAULT_KEY": "change-me"})


def test_api_refuses_to_start_with_a_bad_vault_key(monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in {**VALID, "PII_VAULT_KEY": "change-me"}.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="PII_VAULT_KEY"), TestClient(app):
            pass
    finally:
        get_settings.cache_clear()
