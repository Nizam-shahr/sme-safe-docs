import itertools

import pytest

from app.ingest.chunking import (
    CHUNK_WORDS,
    OVERLAP_WORDS,
    Chunk,
    chunk_document,
    estimate_tokens,
)
from app.ingest.loaders import LoadedDocument, Section


def _doc(*sections: Section) -> LoadedDocument:
    return LoadedDocument(
        title="Handbook", source_path="docs/handbook.pdf", file_type="pdf", sections=list(sections)
    )


def _numbered(count: int, start: int = 0) -> str:
    return " ".join(f"w{i}" for i in range(start, start + count))


def _words(chunk: Chunk) -> list[str]:
    return chunk.text.split()


def test_sizes_follow_the_500_token_50_overlap_target() -> None:
    assert (CHUNK_WORDS, OVERLAP_WORDS) == (385, 38)
    assert 480 <= estimate_tokens(" ".join(["word"] * CHUNK_WORDS)) <= 520


def test_short_document_is_one_chunk() -> None:
    chunks = chunk_document(_doc(Section("Annual leave is 28 days.", page=1)))
    assert len(chunks) == 1
    assert chunks[0].text == "Annual leave is 28 days."
    assert chunks[0].index == 0


def test_document_of_exactly_one_chunk_is_not_split() -> None:
    assert len(chunk_document(_doc(Section(_numbered(CHUNK_WORDS), page=1)))) == 1


def test_long_document_is_split_with_overlap() -> None:
    chunks = chunk_document(_doc(Section(_numbered(1000), page=1)))
    starts = [_words(c)[0] for c in chunks]
    assert starts == ["w0", "w347", "w694"]
    assert [len(_words(c)) for c in chunks] == [385, 385, 306]
    for previous, current in itertools.pairwise(chunks):
        assert _words(previous)[-OVERLAP_WORDS:] == _words(current)[:OVERLAP_WORDS]


def test_every_word_appears_and_no_chunk_is_too_big() -> None:
    chunks = chunk_document(_doc(Section(_numbered(2000), page=1)))
    seen = {word for chunk in chunks for word in _words(chunk)}
    assert seen == {f"w{i}" for i in range(2000)}
    assert all(len(_words(c)) <= CHUNK_WORDS for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_chunk_one_word_over_the_size_gets_a_second_chunk() -> None:
    chunks = chunk_document(_doc(Section(_numbered(CHUNK_WORDS + 1), page=1)))
    assert len(chunks) == 2
    assert _words(chunks[1])[-1] == f"w{CHUNK_WORDS}"


def test_chunks_record_the_pages_they_span() -> None:
    chunks = chunk_document(
        _doc(
            Section(_numbered(300, 0), page=1),
            Section(_numbered(300, 300), page=2),
            Section(_numbered(300, 600), page=3),
        )
    )
    assert [(c.page_start, c.page_end) for c in chunks] == [(1, 2), (2, 3), (3, 3)]


def test_chunks_carry_the_document_metadata() -> None:
    chunk = chunk_document(_doc(Section("text", page=4)))[0]
    assert (chunk.document_title, chunk.source_path, chunk.file_type) == (
        "Handbook",
        "docs/handbook.pdf",
        "pdf",
    )
    assert (chunk.page_start, chunk.page_end) == (4, 4)


def test_documents_without_pages_have_no_page_numbers() -> None:
    chunk = chunk_document(_doc(Section("text", page=None)))[0]
    assert (chunk.page_start, chunk.page_end) == (None, None)


def test_line_breaks_inside_a_chunk_are_kept() -> None:
    text = "# Leave\n\nAnnual leave is 28 days.\n\n- Book in advance\n- Tell your manager"
    assert chunk_document(_doc(Section(text, page=None)))[0].text == text


def test_pages_are_joined_with_a_line_break() -> None:
    chunk = chunk_document(_doc(Section("end of page one", 1), Section("start of two", 2)))[0]
    assert chunk.text == "end of page one\nstart of two"


def test_empty_sections_produce_no_chunks() -> None:
    assert chunk_document(_doc(Section("   \n", page=1))) == []


def test_custom_sizes_are_respected() -> None:
    chunks = chunk_document(_doc(Section(_numbered(10), 1)), chunk_words=4, overlap_words=1)
    assert [_words(c) for c in chunks] == [
        ["w0", "w1", "w2", "w3"],
        ["w3", "w4", "w5", "w6"],
        ["w6", "w7", "w8", "w9"],
    ]


@pytest.mark.parametrize(("size", "overlap"), [(0, 0), (10, 10), (10, -1)])
def test_invalid_sizes_are_rejected(size: int, overlap: int) -> None:
    with pytest.raises(ValueError, match="overlap"):
        chunk_document(_doc(Section("x", 1)), chunk_words=size, overlap_words=overlap)
