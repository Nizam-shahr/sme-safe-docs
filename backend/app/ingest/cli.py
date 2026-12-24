"""Command line: ingest every document in a folder.

Runs as the owner role. Reads MIGRATIONS_DATABASE_URL, PII_VAULT_KEY and
POLICY_PACK from the environment. From the repository root:

    python -m app.ingest.cli data/demo/brindley

Only file names and counts are printed, never document text.
"""

import argparse
import os
from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import create_engine

from app.ingest.pipeline import ingest_folder
from app.policy.loader import load_policy_pack
from app.privacy.masking import Masker
from app.privacy.vault import VaultCipher, VaultKeyError, parse_vault_key


def _env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"Set the {name} environment variable.")
    return value


def main(argv: Sequence[str] | None = None) -> None:
    """Ingest the folder given on the command line and print a short report."""
    parser = argparse.ArgumentParser(description="Ingest a folder of documents.")
    parser.add_argument("folder", type=Path)
    folder: Path = parser.parse_args(argv).folder

    url = _env("MIGRATIONS_DATABASE_URL")
    try:
        key = parse_vault_key(_env("PII_VAULT_KEY"))
    except VaultKeyError as error:
        raise SystemExit(str(error)) from None
    pack_path = Path(_env("POLICY_PACK"))
    if not folder.is_dir():
        raise SystemExit(f"{folder}: not a folder")

    pack = load_policy_pack(pack_path)
    engine = create_engine(url)
    try:
        report = ingest_folder(engine, folder, Masker(pack), VaultCipher(key), pack)
    finally:
        engine.dispose()

    print(f"Ingested {len(report.ingested)}, skipped {len(report.skipped)} already ingested.")
    for name in report.ignored:
        print(f"Ignored (unsupported type): {name}")
    for name, reason in report.failed:
        print(f"Failed: {name}: {reason}")
    if report.failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
