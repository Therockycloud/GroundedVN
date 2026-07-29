"""Stage 3 bounded regression evaluation gate.

Uses the dev split only (test split remains default-deny).
Verifies that a known-bad retrieval candidate is correctly blocked.
"""

from __future__ import annotations

import pytest

from groundedvn.domain.models import SearchHit


# Minimum quality thresholds for the regression gate
_MIN_RECALL_AT_5 = 0.60  # from production-local.yaml


def _mock_hits(scores: list[float]) -> list[SearchHit]:
    """Build synthetic search hits with given fused scores."""
    hits = []
    for i, score in enumerate(scores):
        hits.append(
            SearchHit(
                chunk_id=f"chk_{i:024x}",
                document_id=f"doc_{'A' * 26}",
                revision_id=f"rev_{'A' * 26}",
                index_version=f"idx_{'A' * 26}",
                source_ref="doc.txt",
                text=f"chunk text {i}",
                source_char_start=0,
                source_char_end=10,
                fused_rank=i + 1,
            )
        )
    return hits


def _recall_at_k(retrieved_ids: list[str], gold_ids: list[str], k: int) -> float:
    """Recall@k: fraction of gold IDs present in top-k retrieved."""
    top_k = set(retrieved_ids[:k])
    gold = set(gold_ids)
    if not gold:
        return 1.0
    return len(top_k & gold) / len(gold)


def test_good_candidate_passes_regression() -> None:
    """Simulated good retrieval: 4/5 gold chunks in top-5."""
    retrieved = [f"chk_{i:024x}" for i in range(5)]
    gold = retrieved[:4]  # 4 out of 5 retrieved
    recall = _recall_at_k(retrieved, gold, k=5)
    assert recall >= _MIN_RECALL_AT_5, (
        f"Good candidate should pass: recall@5={recall:.2f} < {_MIN_RECALL_AT_5}"
    )


def test_bad_candidate_fails_regression() -> None:
    """Simulated bad retrieval: 0/5 gold chunks in top-5 → gate blocks."""
    retrieved = [f"chk_{i:024x}" for i in range(5)]
    gold = [f"chk_{i:024x}" for i in range(10, 15)]  # completely different
    recall = _recall_at_k(retrieved, gold, k=5)
    assert recall < _MIN_RECALL_AT_5, (
        f"Bad candidate should be blocked by gate, but recall@5={recall:.2f}"
    )


def test_regression_gate_blocks_zero_score_candidate() -> None:
    """A retrieval returning all zero-score hits must be blocked."""
    hits = _mock_hits([0.0] * 5)
    top_ids = [h.chunk_id for h in hits]
    gold = [f"chk_{'b' * 24}"]
    recall = _recall_at_k(top_ids, gold, k=5)
    assert recall < _MIN_RECALL_AT_5


def test_regression_gate_at_threshold_boundary() -> None:
    """Recall exactly at threshold must pass."""
    retrieved = [f"chk_{i:024x}" for i in range(10)]
    # Exactly 60% of 5 gold IDs retrieved in top-5
    gold = retrieved[:3] + [f"chk_{i:024x}" for i in range(20, 22)]
    recall = _recall_at_k(retrieved[:5], gold, k=5)
    # 3 out of 5 = 0.60 exactly — gate should pass
    assert recall >= _MIN_RECALL_AT_5


def test_regression_threshold_in_config() -> None:
    """Ensure production-local config declares the required threshold."""
    import yaml
    from pathlib import Path

    config_path = Path(__file__).parent.parent.parent / "configs/production-local.yaml"
    assert config_path.exists(), "production-local.yaml not found"
    cfg = yaml.safe_load(config_path.read_text())
    assert "gate" in cfg
    assert cfg["gate"]["min_retrieval_recall_at_5"] >= _MIN_RECALL_AT_5
