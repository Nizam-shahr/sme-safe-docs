"""Markdown sources in docx_src/ become Word documents the DOCX loader can read."""

from pathlib import Path

from app.ingest.docx_build import DOCX_SOURCE_DIR, build_docx_sources
from app.ingest.loaders import load_document

SOURCE = """# Supply agreement

Intro paragraph.

## Prices

| Product | Price |
| --- | --- |
| Flour | 14.80 |

- Tuesday delivery
- Certificate with every batch
"""


def _write_source(folder: Path, name: str = "contract.md", text: str = SOURCE) -> None:
    source_dir = folder / DOCX_SOURCE_DIR
    source_dir.mkdir(exist_ok=True)
    (source_dir / name).write_text(text, encoding="utf-8")


def test_each_source_becomes_a_docx_beside_the_folder(tmp_path: Path) -> None:
    _write_source(tmp_path)
    built = build_docx_sources(tmp_path)
    assert built == [tmp_path / "contract.docx"]
    assert (tmp_path / "contract.docx").is_file()


def test_docx_keeps_title_text_and_table_rows(tmp_path: Path) -> None:
    _write_source(tmp_path)
    build_docx_sources(tmp_path)
    document = load_document(tmp_path / "contract.docx")
    text = document.sections[0].text
    assert document.title == "Supply agreement"
    assert document.file_type == "docx"
    for line in ["Intro paragraph.", "Prices", "Product | Price", "Flour | 14.80"]:
        assert line in text.splitlines()
    assert "Tuesday delivery" in text
    assert "---" not in text
    assert "#" not in text


def test_folder_without_sources_builds_nothing(tmp_path: Path) -> None:
    assert build_docx_sources(tmp_path) == []


def test_rebuilding_replaces_the_old_docx(tmp_path: Path) -> None:
    _write_source(tmp_path)
    build_docx_sources(tmp_path)
    _write_source(tmp_path, text="# Supply agreement\n\nNew terms.\n")
    build_docx_sources(tmp_path)
    text = load_document(tmp_path / "contract.docx").sections[0].text
    assert "New terms." in text
    assert "Intro paragraph." not in text
