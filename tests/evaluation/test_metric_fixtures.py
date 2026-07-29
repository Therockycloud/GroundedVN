"""Evaluation fixture tests for metrics and MIRACL diagnostic labelling."""

from __future__ import annotations

from evaluation.datasets.miracl_en import prepare_pooled_rerank
from evaluation.metrics.retrieval import mrr_at_k, ndcg_at_k, recall_at_k


def test_metric_fixtures_match_hand_values() -> None:
    ranked = ["d1", "d9", "d2"]
    relevant = {"d1", "d2"}
    # First hit at rank 1 => MRR=1.0; recall=1.0 over {d1,d2} within top-3
    assert mrr_at_k(ranked, relevant, k=10) == 1.0
    assert recall_at_k(ranked, relevant, k=10) == 1.0
    # nDCG: gains 1,0,1
    import math

    dcg = 1.0 / math.log2(2) + 1.0 / math.log2(4)
    idcg = 1.0 / math.log2(2) + 1.0 / math.log2(3)
    assert abs(ndcg_at_k(ranked, relevant, k=10) - (dcg / idcg)) < 1e-12


def test_miracl_pooled_rerank_unavailable_is_labelled() -> None:
    payload = prepare_pooled_rerank(mode="pooled-rerank")
    assert payload["suite_id"] == "miracl-en-pooled-rerank-v1"
    assert payload["blocking"] is False
    assert "recall@100" in payload["metrics_forbidden"]
    assert "ndcg@10" in payload["metrics_allowed"]
    assert "candidate-pool-conditioned reranking" in payload["labels"]
    assert payload["status"] in {"diagnostic_unavailable", "local_ready"}
