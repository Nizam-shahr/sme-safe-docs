"""Build Word documents from simple Markdown sources kept in a docx_src/ subfolder.

The demo dataset keeps a few documents as reviewable Markdown and turns them into
.docx files before ingest, so the Word loader is exercised without committing
binary files. Only the Markdown the dataset uses is supported: headings, bullet and
numbered lists, pipe tables and plain paragraphs.
"""

import re
from pathlib import Path

import docx
from docx.document import Document

DOCX_SOURCE_DIR = "docx_src"

_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_BULLET = re.compile(r"^[-*]\s+(.+)$")
_NUMBERED = re.compile(r"^\d+\.\s+(.+)$")
_TABLE_SEPARATOR = re.compile(r"^\|?(\s*:?-{3,}:?\s*\|)+\s*:?-*:?\s*$")


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _add_table(document: Document, lines: list[str]) -> None:
    rows = [_cells(line) for line in lines if not _TABLE_SEPARATOR.match(line.strip())]
    table = document.add_table(rows=len(rows), cols=max(len(row) for row in rows))
    for row, values in zip(table.rows, rows, strict=True):
        for cell, value in zip(row.cells, values, strict=False):
            cell.text = value


def markdown_to_docx(markdown: str) -> Document:
    """Convert the dataset's Markdown into a Word document; the first H1 is the title."""
    document = docx.Document()
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|"):
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i])
                i += 1
            _add_table(document, table_lines)
            continue
        if heading := _HEADING.match(line):
            level = len(heading.group(1))
            if level == 1 and not document.core_properties.title:
                document.core_properties.title = heading.group(2)
            document.add_heading(heading.group(2), level=level)
        elif bullet := _BULLET.match(line):
            document.add_paragraph(bullet.group(1), style="List Bullet")
        elif numbered := _NUMBERED.match(line):
            document.add_paragraph(numbered.group(1), style="List Number")
        elif line:
            document.add_paragraph(line)
        i += 1
    return document


def build_docx_sources(folder: Path) -> list[Path]:
    """Write folder/<name>.docx for each folder/docx_src/<name>.md; return the paths."""
    built = []
    for source in sorted((folder / DOCX_SOURCE_DIR).glob("*.md")):
        target = folder / f"{source.stem}.docx"
        markdown_to_docx(source.read_text(encoding="utf-8")).save(str(target))
        built.append(target)
    return built
