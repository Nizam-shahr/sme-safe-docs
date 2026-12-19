"""Split a loaded document into overlapping chunks of about 500 tokens.

Tokens are estimated from words (1 word is about 1.3 tokens) rather than counted
with a model tokenizer: no dependency, works offline, and the local and hosted
embedding models tokenise differently anyway. Chunks keep the original spacing and
line breaks, and carry the document metadata and the pages they span.
"""

import re
from dataclasses import dataclass

from app.ingest.loaders import LoadedDocument

TOKENS_PER_WORD = 1.3
CHUNK_TOKENS = 500
OVERLAP_TOKENS = 50
CHUNK_WORDS = round(CHUNK_TOKENS / TOKENS_PER_WORD)
OVERLAP_WORDS = round(OVERLAP_TOKENS / TOKENS_PER_WORD)


@dataclass(frozen=True)
class Chunk:
    """One piece of a document, ready for masking and embedding."""

    index: int
    text: str
    page_start: int | None
    page_end: int | None
    document_title: str
    source_path: str
    file_type: str


@dataclass(frozen=True)
class _Word:
    start: int
    end: int
    page: int | None


def estimate_tokens(text: str) -> int:
    """Approximate token count used for chunk sizing."""
    return round(len(text.split()) * TOKENS_PER_WORD)


def _words(document: LoadedDocument) -> tuple[str, list[_Word]]:
    """Join the sections with line breaks and locate every word and its page."""
    parts: list[str] = []
    words: list[_Word] = []
    offset = 0
    for section in document.sections:
        text = section.text.strip()
        if not text:
            continue
        if parts:
            parts.append("\n")
            offset += 1
        words += [
            _Word(offset + m.start(), offset + m.end(), section.page)
            for m in re.finditer(r"\S+", text)
        ]
        parts.append(text)
        offset += len(text)
    return "".join(parts), words


def chunk_document(
    document: LoadedDocument,
    chunk_words: int = CHUNK_WORDS,
    overlap_words: int = OVERLAP_WORDS,
) -> list[Chunk]:
    """Cut the document into windows of `chunk_words`, each sharing `overlap_words`."""
    if chunk_words < 1 or not 0 <= overlap_words < chunk_words:
        raise ValueError("need chunk_words >= 1 and 0 <= overlap < chunk_words")

    text, words = _words(document)
    chunks: list[Chunk] = []
    start = 0
    while start < len(words):
        window = words[start : start + chunk_words]
        chunks.append(
            Chunk(
                index=len(chunks),
                text=text[window[0].start : window[-1].end],
                page_start=window[0].page,
                page_end=window[-1].page,
                document_title=document.title,
                source_path=document.source_path,
                file_type=document.file_type,
            )
        )
        if start + chunk_words >= len(words):
            break
        start += chunk_words - overlap_words
    return chunks
