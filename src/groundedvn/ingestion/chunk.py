"""Deterministic word-overlap chunker."""

from __future__ import annotations

import re
from dataclasses import dataclass

from groundedvn.domain.models import Chunk, deterministic_chunk_id, sha256_hex
from groundedvn.ingestion.normalize import normalize_text

CHUNKER_VERSION = "groundedvn-chunker-v1"
DEFAULT_WORDS = 500
DEFAULT_OVERLAP = 75

_WORD_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class WordSpan:
    text: str
    start: int
    end: int


def unicode_words_with_spans(text: str) -> list[WordSpan]:
    return [WordSpan(m.group(0), m.start(), m.end()) for m in _WORD_RE.finditer(text)]


def chunk_document(
    *,
    canonical_text: str,
    workspace_id: str,
    document_id: str,
    revision_id: str,
    source_ref: str,
    title: str | None = None,
    language: str = "unknown",
    words: int = DEFAULT_WORDS,
    overlap_words: int = DEFAULT_OVERLAP,
    chunker_version: str = CHUNKER_VERSION,
    public_source_url: str | None = None,
) -> list[Chunk]:
    if words <= 0:
        raise ValueError("words must be positive")
    if overlap_words < 0 or overlap_words >= words:
        raise ValueError("overlap_words must be >= 0 and < words")

    text = normalize_text(canonical_text)
    spans = unicode_words_with_spans(text)
    if not spans:
        raise ValueError("document has no indexable words")

    step = words - overlap_words
    chunks: list[Chunk] = []
    ordinal = 0
    start_idx = 0
    while start_idx < len(spans):
        end_idx = min(start_idx + words, len(spans))
        first = spans[start_idx]
        last = spans[end_idx - 1]
        chunk_text = text[first.start : last.end]
        if not chunk_text.strip():
            break
        chunk_id = deterministic_chunk_id(
            revision_id=revision_id,
            chunker_version=chunker_version,
            ordinal=ordinal,
        )
        chunks.append(
            Chunk(
                workspace_id=workspace_id,
                document_id=document_id,
                revision_id=revision_id,
                chunk_id=chunk_id,
                ordinal=ordinal,
                text=chunk_text,
                title=title,
                language=language,  # type: ignore[arg-type]
                source_ref=source_ref,
                public_source_url=public_source_url,
                page=None,
                source_char_start=first.start,
                source_char_end=last.end,
                content_sha256=sha256_hex(chunk_text),
                chunker_version=chunker_version,
                metadata={},
            )
        )
        ordinal += 1
        if end_idx >= len(spans):
            break
        start_idx += step
    return chunks
