"""Unit tests for reciprocal rank fusion."""

from __future__ import annotations

from groundedvn.domain.models import SearchHit
from groundedvn.retrieval.rrf import reciprocal_rank_fusion


def _hit(chunk_id: str, *, lexical: int | None = None, dense: int | None = None) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        document_id="doc_01JGVN0AAA0000000000000001",
        revision_id="rev_01JGVN0BBB0000000000000001",
        index_version="idx_01JGVN0CCC0000000000000001",
        source_ref="src",
        text="t",
        source_char_start=0,
        source_char_end=1,
        lexical_rank=lexical,
        dense_rank=dense,
        fused_rank=lexical or dense or 1,
    )


def test_rrf_prefers_items_strong_in_both_lists() -> None:
    lexical = [
        _hit("chk_" + "a" * 24, lexical=1),
        _hit("chk_" + "b" * 24, lexical=2),
        _hit("chk_" + "c" * 24, lexical=3),
    ]
    dense = [
        _hit("chk_" + "b" * 24, dense=1),
        _hit("chk_" + "a" * 24, dense=2),
        _hit("chk_" + "d" * 24, dense=3),
    ]
    fused = reciprocal_rank_fusion(lexical, dense, k=60, limit=3)
    # a and b have equal RRF mass; tie-break by chunk_id ascending => a then b.
    # Both outrank c/d which appear in only one list.
    assert {h.chunk_id for h in fused[:2]} == {"chk_" + "a" * 24, "chk_" + "b" * 24}
    assert fused[0].chunk_id == "chk_" + "a" * 24
    assert fused[0].fused_rank == 1
    assert fused[0].lexical_rank == 1
    assert fused[0].dense_rank == 2
    assert fused[2].chunk_id in {"chk_" + "c" * 24, "chk_" + "d" * 24}


def test_rrf_tie_break_by_chunk_id() -> None:
    a = "chk_" + "a" * 24
    b = "chk_" + "b" * 24
    # Force equal RRF by putting each alone at same rank in separate equal lists
    fused = reciprocal_rank_fusion(
        [_hit(a, lexical=1)],
        [_hit(b, dense=1)],
        k=60,
        limit=2,
    )
    assert fused[0].chunk_id < fused[1].chunk_id
