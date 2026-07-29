"""Retrieval metric implementations with hand-checked fixtures."""

from __future__ import annotations

import math
from collections import defaultdict


def _dcg(relevances: list[float], k: int) -> float:
    total = 0.0
    for i, rel in enumerate(relevances[:k], start=1):
        if rel <= 0:
            continue
        total += (2**rel - 1) / math.log2(i + 1)
    return total


def ndcg_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 10) -> float:
    if not relevant_ids:
        return 0.0
    gains = [1.0 if doc_id in relevant_ids else 0.0 for doc_id in ranked_ids[:k]]
    dcg = _dcg(gains, k)
    ideal = [1.0] * min(len(relevant_ids), k)
    idcg = _dcg(ideal, k)
    if idcg == 0.0:
        return 0.0
    return dcg / idcg


def mrr_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 10) -> float:
    for i, doc_id in enumerate(ranked_ids[:k], start=1):
        if doc_id in relevant_ids:
            return 1.0 / i
    return 0.0


def recall_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 10) -> float:
    if not relevant_ids:
        return 0.0
    hit = {doc_id for doc_id in ranked_ids[:k] if doc_id in relevant_ids}
    return len(hit) / len(relevant_ids)


def hit_rate_at_k(ranked_ids: list[str], relevant_ids: set[str], k: int = 10) -> float:
    if not relevant_ids:
        return 0.0
    return 1.0 if any(doc_id in relevant_ids for doc_id in ranked_ids[:k]) else 0.0


def macro_average(values: list[float]) -> float:
    if not values:
        return 0.0
    return sum(values) / len(values)


def aggregate_by_case_type(
    rows: list[dict[str, object]],
    *,
    k: int = 10,
    ranking_types: set[str] | None = None,
) -> dict[str, object]:
    """Aggregate retrieval metrics.

    Ranking averages use only directional case types by default.
    Unanswerable/adversarial are reported separately and never mixed into
    ranking primary averages.
    """

    ranking_types = ranking_types or {"vi_to_vi", "en_to_en", "vi_to_en", "en_to_vi"}
    by_type: dict[str, list[dict[str, float]]] = defaultdict(list)
    for row in rows:
        case_type = str(row["case_type"])
        ranked_raw = row["ranked_ids"]
        relevant_raw = row["relevant_ids"]
        if not isinstance(ranked_raw, list):
            raise TypeError("ranked_ids must be a list")
        if not isinstance(relevant_raw, (set, list, tuple)):
            raise TypeError("relevant_ids must be a set or sequence")
        ranked = [str(doc_id) for doc_id in ranked_raw]
        relevant = {str(doc_id) for doc_id in relevant_raw}
        by_type[case_type].append(
            {
                "ndcg": ndcg_at_k(ranked, relevant, k),
                "mrr": mrr_at_k(ranked, relevant, k),
                "recall": recall_at_k(ranked, relevant, k),
                "hitrate": hit_rate_at_k(ranked, relevant, k),
            }
        )

    per_type: dict[str, dict[str, float]] = {}
    for case_type, metrics in by_type.items():
        per_type[case_type] = {
            "ndcg@10": macro_average([m["ndcg"] for m in metrics]),
            "mrr@10": macro_average([m["mrr"] for m in metrics]),
            "recall@10": macro_average([m["recall"] for m in metrics]),
            "hitrate@10": macro_average([m["hitrate"] for m in metrics]),
            "n": float(len(metrics)),
        }

    ranking_ndcgs = [per_type[t]["ndcg@10"] for t in sorted(ranking_types) if t in per_type]
    return {
        "k": k,
        "macro_ndcg@10": macro_average(ranking_ndcgs),
        "per_case_type": per_type,
        "ranking_case_types": sorted(ranking_types),
        "scored_rows": len(rows),
    }
