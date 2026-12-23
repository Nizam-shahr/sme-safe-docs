"""Ingesting the demo dataset: no seeded PII is stored, and documents stay locked.

The folder is copied to a temporary directory so the generated .docx files are
built there, then ingested as the owner (the ingest role) into the test database.
"""

import base64
import os
import shutil
from pathlib import Path

import pytest
import yaml
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.ingest import cli
from app.ingest.pipeline import (
    LOCKED_DOC_TYPE,
    IngestReport,
    ingest_folder,
)
from app.policy.loader import load_policy_pack
from app.privacy.masking import Masker
from app.privacy.vault import KEY_BYTES, EncryptedValue, VaultCipher

REPO = Path(__file__).resolve().parents[3]
DATASET = REPO / "data" / "demo" / "brindley"
PACK = load_policy_pack(REPO / "policy_packs" / "food_retail.yaml")
SEEDED = [
    value
    for values in yaml.safe_load((DATASET / "seeded_pii.yaml").read_text(encoding="utf-8")).values()
    for value in values
]
SET_ROLES = text("SELECT set_config('app.user_roles', :roles, true)")


@pytest.fixture(scope="module")
def cipher() -> VaultCipher:
    return VaultCipher(os.urandom(KEY_BYTES))


@pytest.fixture(scope="module")
def masker() -> Masker:
    return Masker(PACK)


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    target = tmp_path_factory.mktemp("demo") / "brindley"
    shutil.copytree(DATASET, target)
    return target


@pytest.fixture(scope="module")
def report(engine: Engine, masker: Masker, cipher: VaultCipher, folder: Path) -> IngestReport:
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM documents"))
    return ingest_folder(engine, folder, masker, cipher, PACK)


def _all(engine: Engine, sql: str) -> list[str]:
    with engine.connect() as conn:
        return [str(value) for value in conn.execute(text(sql)).scalars()]


def test_every_document_is_ingested_including_docx(report: IngestReport) -> None:
    assert len(report.ingested) == 25
    assert sum(name.endswith(".docx") for name in report.ingested) == 3
    assert report.failed == []
    assert report.ignored == ["seeded_pii.yaml"]


@pytest.mark.parametrize("value", SEEDED)
def test_no_seeded_pii_value_is_stored_in_chunks(
    engine: Engine, report: IngestReport, value: str
) -> None:
    stored = _all(engine, "SELECT content_masked FROM chunks")
    assert stored
    assert not [chunk for chunk in stored if value.casefold() in chunk.casefold()]


@pytest.mark.parametrize("value", SEEDED)
def test_no_seeded_pii_value_is_stored_in_titles_or_paths(
    engine: Engine, report: IngestReport, value: str
) -> None:
    stored = _all(engine, "SELECT title || ' ' || source_path FROM documents")
    assert not [row for row in stored if value.casefold() in row.casefold()]


def test_docx_chunks_are_masked(engine: Engine, report: IngestReport) -> None:
    stored = _all(
        engine,
        "SELECT c.content_masked FROM chunks c JOIN documents d ON d.id = c.document_id"
        " WHERE d.source_path LIKE '%.docx'",
    )
    joined = "\n".join(stored)
    for placeholder in ["<PERSON_1>", "<EMAIL_ADDRESS_1>", "<UK_NI_NUMBER_1>", "<IBAN_CODE_1>"]:
        assert placeholder in joined


def test_documents_and_chunks_stay_locked_until_labelled(
    engine: Engine, report: IngestReport
) -> None:
    with engine.connect() as conn:
        documents = conn.execute(
            text(
                "SELECT DISTINCT label_status, doc_type, sensitivity, allowed_roles FROM documents"
            )
        ).all()
        chunks = conn.execute(
            text("SELECT DISTINCT allowed_roles, embedding IS NULL FROM chunks")
        ).all()
    assert documents == [("suggested", LOCKED_DOC_TYPE, PACK.sensitivity_levels[-1], [])]
    assert chunks == [([], True)]


def test_source_paths_are_relative_to_the_dataset(engine: Engine, report: IngestReport) -> None:
    paths = _all(engine, "SELECT source_path FROM documents")
    assert "brindley/disciplinary-letter.docx" in paths
    assert all(path.startswith("brindley/") for path in paths)


def test_app_role_sees_nothing_before_review(app_engine: Engine, report: IngestReport) -> None:
    with app_engine.begin() as conn:
        conn.execute(SET_ROLES, {"roles": "staff,hr,finance,management"})
        assert conn.execute(text("SELECT count(*) FROM documents")).scalar_one() == 0
        assert conn.execute(text("SELECT count(*) FROM chunks")).scalar_one() == 0
        assert conn.execute(text("SELECT count(*) FROM pii_vault")).scalar_one() == 0


def test_vault_holds_the_originals_for_each_chunk(
    engine: Engine, cipher: VaultCipher, report: IngestReport
) -> None:
    with Session(engine) as session:
        rows = session.execute(
            text(
                "SELECT v.chunk_id, v.placeholder, v.nonce, v.original_value_encrypted,"
                " v.key_version, c.content_masked FROM pii_vault v"
                " JOIN chunks c ON c.id = v.chunk_id"
            )
        ).all()
    originals = set()
    for chunk_id, placeholder, nonce, ciphertext, key_version, content in rows:
        assert placeholder in content
        encrypted = EncryptedValue(nonce, ciphertext, key_version)
        originals.add(cipher.decrypt(encrypted, chunk_id, placeholder))
    assert set(SEEDED) <= originals


def test_every_placeholder_in_a_chunk_has_a_vault_row(engine: Engine, report: IngestReport) -> None:
    missing = _all(
        engine,
        "SELECT c.id || ':' || m[1] FROM chunks c,"
        " regexp_matches(c.content_masked, '(<[A-Z_]+_[0-9]+>)', 'g') AS m"
        " WHERE NOT EXISTS (SELECT 1 FROM pii_vault v"
        "   WHERE v.chunk_id = c.id AND v.placeholder = m[1])",
    )
    assert missing == []


def test_ingesting_again_skips_existing_documents(
    engine: Engine, masker: Masker, cipher: VaultCipher, folder: Path, report: IngestReport
) -> None:
    again = ingest_folder(engine, folder, masker, cipher, PACK)
    assert again.ingested == []
    assert sorted(again.skipped) == sorted(report.ingested)
    assert _all(engine, "SELECT count(*) FROM documents") == ["25"]


def test_unreadable_file_is_reported_and_the_rest_continue(
    engine: Engine, masker: Masker, cipher: VaultCipher, tmp_path: Path
) -> None:
    folder = tmp_path / "mixed"
    folder.mkdir()
    (folder / "empty.txt").write_text("   ", encoding="utf-8")
    (folder / "notice.md").write_text("# Notice\n\nThe shop opens at 8.\n", encoding="utf-8")
    result = ingest_folder(engine, folder, masker, cipher, PACK)
    assert result.ingested == ["notice.md"]
    assert [name for name, _reason in result.failed] == ["empty.txt"]


def test_command_reports_counts_and_fails_on_unreadable_files(
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    folder = tmp_path / "command"
    folder.mkdir()
    (folder / "empty.txt").write_text("   ", encoding="utf-8")
    (folder / "rota.md").write_text("# Rota\n\nAsk Sarah Thompson to swap.\n", encoding="utf-8")
    monkeypatch.setenv("MIGRATIONS_DATABASE_URL", engine.url.render_as_string(hide_password=False))
    monkeypatch.setenv("PII_VAULT_KEY", base64.b64encode(os.urandom(KEY_BYTES)).decode())
    monkeypatch.setenv("POLICY_PACK", str(REPO / "policy_packs" / "food_retail.yaml"))
    with pytest.raises(SystemExit) as exit_info:
        cli.main([str(folder)])
    output = capsys.readouterr().out
    assert exit_info.value.code == 1
    assert "Ingested 1, skipped 0" in output
    assert "Failed: empty.txt" in output
    assert "Sarah Thompson" not in output
