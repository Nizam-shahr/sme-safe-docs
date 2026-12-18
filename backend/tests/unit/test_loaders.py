from io import BytesIO
from pathlib import Path

import docx
import pytest
from pypdf import PdfReader, PdfWriter

from app.ingest.loaders import (
    EmptyDocumentError,
    LoaderError,
    UnsupportedFileTypeError,
    load_document,
)


def make_pdf(pages: list[str], title: str | None = None) -> bytes:
    """Build a small text PDF: one Helvetica line of text per page."""
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b""]
    page_ids = []
    font_id = 3
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    for text in pages:
        stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode() if text else b""
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R"
            b" /Resources << /Font << /F1 %d 0 R >> >> >>" % (content_id, font_id)
        )
        page_ids.append(len(objects))
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode()

    out = BytesIO(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % number + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for offset in offsets:
        out.write(b"%010d 00000 n \n" % offset)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1))
    out.write(b"startxref\n%d\n%%%%EOF\n" % xref)
    data = out.getvalue()

    if title is None:
        return data
    writer = PdfWriter(clone_from=PdfReader(BytesIO(data)))
    writer.add_metadata({"/Title": title})
    titled = BytesIO()
    writer.write(titled)
    return titled.getvalue()


# PDF -------------------------------------------------------------------------


def test_pdf_keeps_one_section_per_page(tmp_path: Path) -> None:
    path = tmp_path / "leave.pdf"
    path.write_bytes(make_pdf(["Annual leave is 28 days.", "Parental leave is 26 weeks."]))
    doc = load_document(path)
    assert doc.file_type == "pdf"
    assert [(s.page, s.text.strip()) for s in doc.sections] == [
        (1, "Annual leave is 28 days."),
        (2, "Parental leave is 26 weeks."),
    ]


def test_pdf_title_comes_from_its_metadata(tmp_path: Path) -> None:
    path = tmp_path / "x.pdf"
    path.write_bytes(make_pdf(["Text"], title="Leave Policy 2027"))
    assert load_document(path).title == "Leave Policy 2027"


def test_pdf_without_text_is_reported_as_empty(tmp_path: Path) -> None:
    path = tmp_path / "scan.pdf"
    path.write_bytes(make_pdf(["", ""]))
    with pytest.raises(EmptyDocumentError, match=r"scan\.pdf"):
        load_document(path)


def test_password_protected_pdf_is_refused(tmp_path: Path) -> None:
    writer = PdfWriter(clone_from=PdfReader(BytesIO(make_pdf(["Secret"]))))
    writer.encrypt("pw")
    path = tmp_path / "locked.pdf"
    with path.open("wb") as handle:
        writer.write(handle)
    with pytest.raises(LoaderError, match="password"):
        load_document(path)


def test_corrupt_pdf_is_a_loader_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.4\nthis is not really a pdf")
    with pytest.raises(LoaderError, match=r"broken\.pdf"):
        load_document(path)


# DOCX ------------------------------------------------------------------------


def test_docx_reads_paragraphs_and_tables_in_order(tmp_path: Path) -> None:
    document = docx.Document()
    document.core_properties.title = "Supplier Terms"
    document.add_paragraph("Deliveries arrive before 6am.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Item"
    table.cell(0, 1).text = "Price"
    table.cell(1, 0).text = "Flour"
    table.cell(1, 1).text = "18.50"
    document.add_paragraph("Invoices are paid in 30 days.")
    path = tmp_path / "terms.docx"
    document.save(str(path))

    doc = load_document(path)
    assert doc.file_type == "docx"
    assert doc.title == "Supplier Terms"
    text = doc.sections[0].text
    assert text.index("Deliveries") < text.index("Flour | 18.50") < text.index("Invoices")
    assert doc.sections[0].page is None


def test_corrupt_docx_is_a_loader_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.docx"
    path.write_bytes(b"not a zip file")
    with pytest.raises(LoaderError, match="not a readable Word document"):
        load_document(path)


def test_docx_without_text_is_reported_as_empty(tmp_path: Path) -> None:
    path = tmp_path / "blank.docx"
    docx.Document().save(str(path))
    with pytest.raises(EmptyDocumentError):
        load_document(path)


# TXT and Markdown ------------------------------------------------------------


def test_txt_title_is_the_file_name(tmp_path: Path) -> None:
    path = tmp_path / "staff_rota_notes.txt"
    path.write_text("Rota changes from Monday.\n", encoding="utf-8")
    doc = load_document(path)
    assert (doc.file_type, doc.title) == ("txt", "staff_rota_notes")
    assert doc.sections[0].text == "Rota changes from Monday.\n"


def test_txt_with_a_byte_order_mark_loads_cleanly(tmp_path: Path) -> None:
    path = tmp_path / "bom.txt"
    path.write_bytes("﻿Hello".encode())
    assert load_document(path).sections[0].text == "Hello"


def test_txt_that_is_not_utf8_is_a_loader_error(tmp_path: Path) -> None:
    path = tmp_path / "latin1.txt"
    path.write_bytes("caf\xe9".encode("latin-1"))
    with pytest.raises(LoaderError, match="UTF-8"):
        load_document(path)


def test_markdown_title_is_its_first_heading(tmp_path: Path) -> None:
    path = tmp_path / "policy.md"
    path.write_text("Intro line\n\n# Sickness Absence Policy\n\nCall your manager.\n", "utf-8")
    doc = load_document(path)
    assert (doc.file_type, doc.title) == ("md", "Sickness Absence Policy")
    assert "Call your manager." in doc.sections[0].text


def test_whitespace_only_text_is_empty(tmp_path: Path) -> None:
    path = tmp_path / "blank.md"
    path.write_text("  \n\n\t\n", encoding="utf-8")
    with pytest.raises(EmptyDocumentError):
        load_document(path)


# Everything else -------------------------------------------------------------


def test_file_type_is_matched_case_insensitively(tmp_path: Path) -> None:
    path = tmp_path / "NOTES.TXT"
    path.write_text("x", encoding="utf-8")
    assert load_document(path).file_type == "txt"


@pytest.mark.parametrize("name", ["sheet.xlsx", "photo.png", "noextension"])
def test_unsupported_file_types_are_refused(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"data")
    with pytest.raises(UnsupportedFileTypeError, match="supported"):
        load_document(path)


def test_missing_file_is_a_loader_error(tmp_path: Path) -> None:
    with pytest.raises(LoaderError, match="cannot read"):
        load_document(tmp_path / "gone.txt")


def test_source_path_is_recorded(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("x", encoding="utf-8")
    assert load_document(path).source_path == str(path)
