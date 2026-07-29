"""Unit tests for normalization, chunking, and identifier rules."""

from __future__ import annotations

import pytest

from groundedvn.domain.models import Chunk, deterministic_chunk_id, new_ulid
from groundedvn.ingestion.chunk import chunk_document
from groundedvn.ingestion.normalize import normalize_text


def test_normalize_nfc_and_lf() -> None:
    # Café with combining acute vs precomposed
    combining = "Cafe\u0301\r\nline"
    assert normalize_text(combining) == "Café\nline"


def test_deterministic_chunk_ids_stable() -> None:
    a = deterministic_chunk_id(
        revision_id="rev_01JGVN0BBB0000000000000001",
        chunker_version="groundedvn-chunker-v1",
        ordinal=0,
    )
    b = deterministic_chunk_id(
        revision_id="rev_01JGVN0BBB0000000000000001",
        chunker_version="groundedvn-chunker-v1",
        ordinal=0,
    )
    c = deterministic_chunk_id(
        revision_id="rev_01JGVN0BBB0000000000000001",
        chunker_version="groundedvn-chunker-v1",
        ordinal=1,
    )
    assert a == b
    assert a != c
    assert a.startswith("chk_")
    assert len(a) == 4 + 24


def test_chunk_document_offsets_cover_source() -> None:
    text = "alpha beta gamma delta epsilon zeta eta theta"
    chunks = chunk_document(
        canonical_text=text,
        workspace_id="wsp_01JGVN0BASE000000000000001",
        document_id="doc_01JGVN0AAA0000000000000001",
        revision_id="rev_01JGVN0BBB0000000000000001",
        source_ref="src_test",
        words=3,
        overlap_words=1,
    )
    assert len(chunks) >= 2
    assert chunks[0].source_char_start == 0
    assert chunks[-1].source_char_end == len(normalize_text(text))
    for chunk in chunks:
        assert text[chunk.source_char_start : chunk.source_char_end] == chunk.text


def test_chunk_rejects_bad_overlap() -> None:
    with pytest.raises(ValueError):
        chunk_document(
            canonical_text="one two three",
            workspace_id="wsp_01JGVN0BASE000000000000001",
            document_id="doc_01JGVN0AAA0000000000000001",
            revision_id="rev_01JGVN0BBB0000000000000001",
            source_ref="src_test",
            words=2,
            overlap_words=2,
        )


def test_ulid_prefixes() -> None:
    assert new_ulid("wsp").startswith("wsp_")
    assert new_ulid("doc").startswith("doc_")
    assert new_ulid("rev").startswith("rev_")
    assert new_ulid("idx").startswith("idx_")


def test_chunk_model_rejects_protected_metadata() -> None:
    with pytest.raises(ValueError):
        Chunk(
            workspace_id="wsp_01JGVN0BASE000000000000001",
            document_id="doc_01JGVN0AAA0000000000000001",
            revision_id="rev_01JGVN0BBB0000000000000001",
            chunk_id="chk_" + "a" * 24,
            ordinal=0,
            text="hello",
            source_ref="src",
            source_char_start=0,
            source_char_end=5,
            content_sha256="x" * 64,
            chunker_version="groundedvn-chunker-v1",
            metadata={"text": "nope"},
        )
