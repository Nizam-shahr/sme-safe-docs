import pytest

from app.config import load_settings

VALID = {
    "DATABASE_URL": "postgresql+psycopg://safedocs_app:pw@127.0.0.1:5432/safedocs",
    "JWT_SECRET": "x" * 32,
    "JWT_EXPIRES_MINUTES": "15",
}


def test_settings_are_read_from_the_environment() -> None:
    settings = load_settings(VALID)
    assert settings.database_url == VALID["DATABASE_URL"]
    assert settings.jwt_expires_minutes == 15


def test_expiry_defaults_to_60_minutes() -> None:
    env = {k: v for k, v in VALID.items() if k != "JWT_EXPIRES_MINUTES"}
    assert load_settings(env).jwt_expires_minutes == 60


@pytest.mark.parametrize("missing", ["DATABASE_URL", "JWT_SECRET"])
def test_missing_required_setting_is_an_error(missing: str) -> None:
    env = {k: v for k, v in VALID.items() if k != missing}
    with pytest.raises(RuntimeError, match=missing):
        load_settings(env)


def test_short_jwt_secret_is_an_error() -> None:
    with pytest.raises(RuntimeError, match="32"):
        load_settings({**VALID, "JWT_SECRET": "too-short"})
