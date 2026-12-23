"""Ingest a folder: load, mask, chunk, then store locked documents and encrypted PII.

Each document is masked as a whole with one placeholder map, then chunked, so a
name split across a chunk boundary is still masked and keeps one placeholder. The
original values go to the encrypted vault for each chunk that uses them.

Ingested documents are locked: label status `suggested`, doc type `unclassified`,
the pack's highest sensitivity and no allowed roles, so nobody can see them until
labels are suggested and approved. Embeddings are added later (NULL until then).
Runs as the owner role, since the API's role cannot write documents.
"""

from dataclasses import dataclass, field, replace
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db import models
from app.ingest.chunking import chunk_document
from app.ingest.docx_build import build_docx_sources
from app.ingest.loaders import SUPPORTED_TYPES, LoadedDocument, LoaderError, Section, load_document
from app.policy.schema import PolicyPack
from app.privacy.masking import Masker, PlaceholderMap, Replacement
from app.privacy.vault import VaultCipher, store_originals

LOCKED_DOC_TYPE = "unclassified"


@dataclass
class IngestReport:
    """File names by outcome; `failed` pairs a name with the loader's reason."""

    ingested: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    ignored: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)


def mask_document(
    document: LoadedDocument, masker: Masker
) -> tuple[LoadedDocument, list[Replacement]]:
    """Mask the title and every section with one shared placeholder map."""
    placeholders: PlaceholderMap = {}
    replacements: dict[str, Replacement] = {}

    def _mask(text: str) -> str:
        masked = masker.mask(text, placeholders)
        for replacement in masked.replacements:
            replacements.setdefault(replacement.placeholder, replacement)
        return masked.text

    sections = [Section(_mask(section.text), section.page) for section in document.sections]
    masked = replace(document, title=_mask(document.title), sections=sections)
    return masked, list(replacements.values())


def _store(
    session: Session,
    document: LoadedDocument,
    replacements: list[Replacement],
    cipher: VaultCipher,
    sensitivity: str,
) -> None:
    """Insert a locked document, its masked chunks and each chunk's vault rows."""
    row = models.Document(
        title=document.title,
        source_path=document.source_path,
        doc_type=LOCKED_DOC_TYPE,
        sensitivity=sensitivity,
        allowed_roles=[],
        label_status="suggested",
    )
    session.add(row)
    session.flush()
    for chunk in chunk_document(document):
        chunk_row = models.Chunk(
            document_id=row.id,
            content_masked=chunk.text,
            embedding=None,
            allowed_roles=[],
            chunk_index=chunk.index,
        )
        session.add(chunk_row)
        session.flush()
        used = [r for r in replacements if r.placeholder in chunk.text]
        store_originals(session, cipher, chunk_row.id, used)


def ingest_folder(
    engine: Engine, folder: Path, masker: Masker, cipher: VaultCipher, pack: PolicyPack
) -> IngestReport:
    """Ingest every supported file directly in `folder`, one transaction per file.

    Word documents are first built from folder/docx_src/. Files already ingested
    (same source path) are skipped; unsupported files are ignored.
    """
    build_docx_sources(folder)
    report = IngestReport()
    for path in sorted(p for p in folder.iterdir() if p.is_file()):
        if path.suffix.lower().removeprefix(".") not in SUPPORTED_TYPES:
            report.ignored.append(path.name)
            continue
        source_path = f"{folder.name}/{path.name}"
        with Session(engine) as session, session.begin():
            existing = select(models.Document.id).where(models.Document.source_path == source_path)
            if session.scalar(existing) is not None:
                report.skipped.append(path.name)
                continue
            try:
                loaded = load_document(path)
            except LoaderError as error:
                report.failed.append((path.name, str(error)))
                continue
            masked, replacements = mask_document(replace(loaded, source_path=source_path), masker)
            _store(session, masked, replacements, cipher, pack.sensitivity_levels[-1])
        report.ingested.append(path.name)
    return report
