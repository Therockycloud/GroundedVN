"""Paired direction-stratified bootstrap for Stage 1 selection gates."""

from __future__ import annotations

import random
from collections import defaultdict


def paired_delta_bootstrap(
    *,
    incumbent_scores: list[tuple[str, float]],
    candidate_scores: list[tuple[str, float]],
    resamples: int = 10000,
    seed: int = 20260728,
) -> dict[str, float | int | list[str]]:
    """Compute paired bootstrap CI for mean(candidate - incumbent).

    Each score is (direction, ndcg). Resamples draw with replacement within
    each direction strata, then average across strata equally (macro).
    """

    if len(incumbent_scores) != len(candidate_scores):
        raise ValueError("incumbent and candidate score lists must align")

    by_dir_inc: dict[str, list[float]] = defaultdict(list)
    by_dir_cand: dict[str, list[float]] = defaultdict(list)
    for (d1, s1), (d2, s2) in zip(incumbent_scores, candidate_scores, strict=True):
        if d1 != d2:
            raise ValueError("direction mismatch in paired scores")
        by_dir_inc[d1].append(s1)
        by_dir_cand[d2].append(s2)

    directions = sorted(by_dir_inc)
    rng = random.Random(seed)

    def macro_mean(by_dir: dict[str, list[float]]) -> float:
        if not directions:
            return 0.0
        return sum(sum(by_dir[d]) / len(by_dir[d]) for d in directions) / len(directions)

    observed_inc = macro_mean(by_dir_inc)
    observed_cand = macro_mean(by_dir_cand)
    observed_delta = observed_cand - observed_inc

    deltas: list[float] = []
    for _ in range(resamples):
        boot_inc: dict[str, list[float]] = {}
        boot_cand: dict[str, list[float]] = {}
        for direction in directions:
            n = len(by_dir_inc[direction])
            idxs = [rng.randrange(n) for _ in range(n)]
            boot_inc[direction] = [by_dir_inc[direction][i] for i in idxs]
            boot_cand[direction] = [by_dir_cand[direction][i] for i in idxs]
        deltas.append(macro_mean(boot_cand) - macro_mean(boot_inc))

    deltas.sort()
    lo = deltas[int(0.025 * (resamples - 1))]
    hi = deltas[int(0.975 * (resamples - 1))]
    return {
        "observed_incumbent_macro_ndcg": observed_inc,
        "observed_candidate_macro_ndcg": observed_cand,
        "observed_delta": observed_delta,
        "ci_lower": lo,
        "ci_upper": hi,
        "resamples": resamples,
        "seed": seed,
        "directions": directions,
    }


def passes_stage1_gate(
    *,
    bootstrap: dict[str, float | int | list[str]],
    per_direction_deltas: dict[str, float],
    recall_regression: float,
    incumbent_p95_ms: float,
    candidate_p95_ms: float,
    candidate_peak_rss_gib: float,
    incumbent_peak_rss_gib: float,
    minimum_absolute_delta: float = 0.020,
    ci_lower_bound_gt: float = 0.0,
    max_direction_ndcg_regression: float = 0.030,
    max_evidence_span_recall_at_10_regression: float = 0.020,
    candidate_peak_rss_limit_gib: float = 8.0,
    candidate_incremental_rss_gib: float = 2.0,
) -> dict[str, object]:
    delta = float(bootstrap["observed_delta"])  # type: ignore[arg-type]
    ci_lo = float(bootstrap["ci_lower"])  # type: ignore[arg-type]
    checks = {
        "delta_ge_minimum": delta >= minimum_absolute_delta,
        "ci_lower_gt_zero": ci_lo > ci_lower_bound_gt,
        "no_direction_regression_beyond_limit": all(
            d >= -max_direction_ndcg_regression for d in per_direction_deltas.values()
        ),
        "recall_regression_ok": recall_regression <= max_evidence_span_recall_at_10_regression,
        "latency_ok": candidate_p95_ms
        <= min(2000.0, 1.5 * incumbent_p95_ms if incumbent_p95_ms > 0 else 2000.0),
        "peak_rss_ok": candidate_peak_rss_gib <= candidate_peak_rss_limit_gib,
        "incremental_rss_ok": (candidate_peak_rss_gib - incumbent_peak_rss_gib)
        <= candidate_incremental_rss_gib,
    }
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "decision": "promote_candidate" if all(checks.values()) else "keep_incumbent",
    }
