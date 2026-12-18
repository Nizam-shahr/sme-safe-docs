"""Read PDF, DOCX, TXT and Markdown files into plain text sections.

A PDF gives one section per page so chunks can cite page numbers; the other
formats give a single section. Nothing here is masked yet: the text goes through
privacy.mask() before it is stored or sent anywhere.
"""

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import docx
from docx.opc.exceptions import PackageNotFoundError
from docx.table import Table
from docx.text.paragraph import Paragraph
from pypdf import PdfReader
from pypdf.errors import PyPdfError

SUPPORTED_TYPES = ("pdf", "docx", "txt", "md")


class LoaderError(Exception):
    """A file could not be turned into text; the message names the file and why."""


class UnsupportedFileTypeError(LoaderError):
    """The file's extension is not one SafeDocs can read."""


class EmptyDocumentError(LoaderError):
    """The file was read but contains no text (for example a scanned PDF)."""


@dataclass(frozen=True)
class Section:
    """Text from one part of a document; `page` is set for PDFs only (1-based)."""

    text: str
    page: int | None


@dataclass(frozen=True)
class LoadedDocument:
    """A document's text and the metadata that travels with its chunks."""

    title: str
    source_path: str
    file_type: str
    sections: list[Section]


def _load_pdf(path: Path) -> tuple[str | None, list[Section]]:
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise LoaderError(f"{path}: password-protected PDFs are not supported")
        sections = [
            Section(page.extract_text() or "", number)
            for number, page in enumerate(reader.pages, start=1)
        ]
        title = reader.metadata.title if reader.metadata else None
    except PyPdfError as exc:
        raise LoaderError(f"{path}: not a readable PDF ({exc})") from None
    return title, sections


def _docx_lines(block: Paragraph | Table) -> list[str]:
    if isinstance(block, Paragraph):
        return [block.text]
    return [" | ".join(cell.text for cell in row.cells) for row in block.rows]


def _load_docx(path: Path) -> tuple[str | None, list[Section]]:
    try:
        document = docx.Document(str(path))
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError) as exc:
        raise LoaderError(f"{path}: not a readable Word document ({exc})") from None
    lines = [line for block in document.iter_inner_content() for line in _docx_lines(block)]
    return document.core_properties.title or None, [Section("\n".join(lines), None)]


def _load_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise LoaderError(f"{path}: text files must be UTF-8 encoded") from None


def _markdown_title(text: str) -> str | None:
    heading = re.search(r"^#\s+(.+?)\s*$", text, flags=re.MULTILINE)
    return heading.group(1) if heading else None


def load_document(path: Path) -> LoadedDocument:
    """Read `path` into sections; raise a LoaderError subclass for any problem."""
    file_type = path.suffix.lower().removeprefix(".")
    if file_type not in SUPPORTED_TYPES:
        raise UnsupportedFileTypeError(
            f"{path}: unsupported file type; supported types are {', '.join(SUPPORTED_TYPES)}"
        )
    if not path.is_file():
        raise LoaderError(f"{path}: cannot read file (not found)")

    title: str | None
    if file_type == "pdf":
        title, sections = _load_pdf(path)
    elif file_type == "docx":
        title, sections = _load_docx(path)
    else:
        text = _load_text(path)
        title = _markdown_title(text) if file_type == "md" else None
        sections = [Section(text, None)]

    if not any(section.text.strip() for section in sections):
        raise EmptyDocumentError(f"{path}: no text found (scanned or empty document?)")
    return LoadedDocument(
        title=(title or "").strip() or path.stem,
        source_path=str(path),
        file_type=file_type,
        sections=sections,
    )
