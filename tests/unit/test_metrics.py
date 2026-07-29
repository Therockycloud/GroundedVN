"""Unit tests for hand-calculated retrieval metrics."""

from __future__ import annotations

import math

import pytest

from evaluation.metrics.retrieval import (
    aggregate_by_case_type,
    hit_rate_at_k,
    mrr_at_k,
    ndcg_at_k,
    recall_at_k,
)


def test_ndcg_perfect_and_miss() -> None:
    relevant = {"a", "b"}
    perfect = ndcg_at_k(["a", "b", "c"], relevant, k=10)
    miss = ndcg_at_k(["x", "y", "z"], relevant, k=10)
    assert perfect == 1.0
    assert miss == 0.0


def test_ndcg_hand_calculated_partial() -> None:
    # Relevant: {a,b}. Ranking: [x, a, y, b]
    # gains@4: 0,1,0,1
    # DCG = 0 + 1/log2(3) + 0 + 1/log2(5)
    # IDCG = 1/log2(2) + 1/log2(3)
    ranked = ["x", "a", "y", "b"]
    relevant = {"a", "b"}
    dcg = (2**1 - 1) / math.log2(3) + (2**1 - 1) / math.log2(5)
    idcg = (2**1 - 1) / math.log2(2) + (2**1 - 1) / math.log2(3)
    expected = dcg / idcg
    assert ndcg_at_k(ranked, relevant, k=10) == pytest.approx(expected)


def test_mrr_recall_hitrate_hand_calculated() -> None:
    ranked = ["x", "a", "y"]
    relevant = {"a", "b"}
    assert mrr_at_k(ranked, relevant, k=10) == 0.5
    assert recall_at_k(ranked, relevant, k=10) == 0.5
    assert hit_rate_at_k(ranked, relevant, k=10) == 1.0
    assert hit_rate_at_k(["x", "y"], relevant, k=10) == 0.0


def test_aggregate_excludes_unanswerable_from_macro() -> None:
    rows: list[dict[str, object]] = [
        {
            "case_type": "vi_to_vi",
            "ranked_ids": ["d1"],
            "relevant_ids": {"d1"},
        },
        {
            "case_type": "en_to_en",
            "ranked_ids": ["d2"],
            "relevant_ids": {"d2"},
        },
        {
            "case_type": "unanswerable",
            "ranked_ids": ["d9"],
            "relevant_ids": set(),
        },
        {
            "case_type": "adversarial",
            "ranked_ids": ["d9"],
            "relevant_ids": set(),
        },
    ]
    metrics = aggregate_by_case_type(rows, k=10)
    assert metrics["macro_ndcg@10"] == 1.0
    assert "unanswerable" in metrics["per_case_type"]
    assert "adversarial" in metrics["per_case_type"]
    assert set(metrics["ranking_case_types"]) == {
        "vi_to_vi",
        "en_to_en",
        "vi_to_en",
        "en_to_vi",
    }
