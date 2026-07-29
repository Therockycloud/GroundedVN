"""Deterministic reciprocal rank fusion."""

from __future__ import annotations

from groundedvn.domain.models import SearchHit


def reciprocal_rank_fusion(
    *ranked_lists: list[SearchHit],
    k: int = 60,
    limit: int = 30,
) -> list[SearchHit]:
    """Fuse ranked hit lists with RRF; ties broken by chunk_id ascending."""

    scores: dict[str, float] = {}
    best: dict[str, SearchHit] = {}
    lexical_ranks: dict[str, int] = {}
    dense_ranks: dict[str, int] = {}

    for channel_idx, hits in enumerate(ranked_lists):
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit.chunk_id
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
            if channel_idx == 0 and hit.lexical_rank is not None:
                lexical_ranks[chunk_id] = hit.lexical_rank
            if channel_idx == 1 and hit.dense_rank is not None:
                dense_ranks[chunk_id] = hit.dense_rank
            # Prefer first-seen hit payload; overlay rank annotations.
            if chunk_id not in best:
                best[chunk_id] = hit
            else:
                existing = best[chunk_id]
                best[chunk_id] = existing.model_copy(
                    update={
                        "lexical_rank": existing.lexical_rank
                        if existing.lexical_rank is not None
                        else hit.lexical_rank,
                        "dense_rank": existing.dense_rank
                        if existing.dense_rank is not None
                        else hit.dense_rank,
                    }
                )
            if hit.lexical_rank is not None:
                lexical_ranks[chunk_id] = hit.lexical_rank
            if hit.dense_rank is not None:
                dense_ranks[chunk_id] = hit.dense_rank

    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    fused: list[SearchHit] = []
    for fused_rank, (chunk_id, _score) in enumerate(ordered[:limit], start=1):
        hit = best[chunk_id]
        fused.append(
            hit.model_copy(
                update={
                    "fused_rank": fused_rank,
                    "lexical_rank": lexical_ranks.get(chunk_id, hit.lexical_rank),
                    "dense_rank": dense_ranks.get(chunk_id, hit.dense_rank),
                    "rerank_score": None,
                }
            )
        )
    return fused
