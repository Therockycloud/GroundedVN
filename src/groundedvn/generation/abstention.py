"""Calibrated abstention decision."""

from __future__ import annotations

from groundedvn.domain.models import SearchHit
from groundedvn.domain.policies import EvidencePolicy, evidence_score, is_sufficient_evidence


def decide_abstention(
    hits: list[SearchHit],
    *,
    policy: EvidencePolicy | None = None,
    conflicting: bool = False,
) -> str | None:
    """Return abstention reason or None when generation/extraction may proceed."""

    policy = policy or EvidencePolicy()
    if conflicting:
        return "conflicting_evidence"
    if not is_sufficient_evidence(hits, policy):
        return "insufficient_evidence"
    return None


def calibrate_threshold(
    labeled_scores: list[tuple[float, bool]],
) -> dict[str, float | int]:
    """Dev-only calibration helper: maximize abstention F1 over score thresholds.

    labeled_scores: (top_evidence_score, should_abstain)
    """

    if not labeled_scores:
        return {"threshold": 0.0, "abstention_f1": 0.0, "n": 0}
    scores = sorted({s for s, _ in labeled_scores})
    best_f1 = -1.0
    best_t = 0.0
    for threshold in scores:
        tp = fp = fn = 0
        for score, should in labeled_scores:
            pred = score < threshold
            if pred and should:
                tp += 1
            elif pred and not should:
                fp += 1
            elif (not pred) and should:
                fn += 1
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = (
            0.0
            if precision + recall == 0
            else 2 * precision * recall / (precision + recall)
        )
        if f1 > best_f1:
            best_f1 = f1
            best_t = threshold
    return {
        "threshold": best_t,
        "abstention_f1": best_f1,
        "n": len(labeled_scores),
        "score_proxy": "rerank_or_inverse_fused_rank",
    }


def score_hits(hits: list[SearchHit]) -> float:
    if not hits:
        return 0.0
    return evidence_score(hits[0])
