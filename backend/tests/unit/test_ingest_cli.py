"""The ingest command refuses to run without its settings or folder."""

import base64
from pathlib import Path

import pytest

from app.ingest import cli

KEY = base64.b64encode(bytes(32)).decode()
PACK = str(Path(__file__).resolve().parents[3] / "policy_packs" / "food_retail.yaml")
URL = "postgresql+psycopg://safedocs_owner:pw@127.0.0.1:5432/safedocs"


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    monkeypatch.setenv("MIGRATIONS_DATABASE_URL", URL)
    monkeypatch.setenv("PII_VAULT_KEY", KEY)
    monkeypatch.setenv("POLICY_PACK", PACK)
    return monkeypatch


@pytest.mark.parametrize("missing", ["MIGRATIONS_DATABASE_URL", "PII_VAULT_KEY", "POLICY_PACK"])
def test_missing_setting_stops_the_command(
    env: pytest.MonkeyPatch, tmp_path: Path, missing: str
) -> None:
    env.delenv(missing)
    with pytest.raises(SystemExit, match=missing):
        cli.main([str(tmp_path)])


def test_bad_vault_key_stops_the_command(env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env.setenv("PII_VAULT_KEY", "change-me")
    with pytest.raises(SystemExit, match="PII_VAULT_KEY") as error:
        cli.main([str(tmp_path)])
    assert "change-me" not in str(error.value)


def test_missing_folder_stops_the_command(env: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="folder"):
        cli.main([str(tmp_path / "nope")])
