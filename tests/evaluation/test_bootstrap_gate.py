"""Bootstrap gate unit tests."""

from __future__ import annotations

from evaluation.metrics.bootstrap import paired_delta_bootstrap, passes_stage1_gate


def test_bootstrap_positive_delta() -> None:
    incumbent = [("vi_to_vi", 0.5), ("en_to_en", 0.5), ("vi_to_en", 0.4), ("en_to_vi", 0.4)]
    candidate = [("vi_to_vi", 0.8), ("en_to_en", 0.8), ("vi_to_en", 0.7), ("en_to_vi", 0.7)]
    boot = paired_delta_bootstrap(
        incumbent_scores=incumbent,
        candidate_scores=candidate,
        resamples=200,
        seed=20260728,
    )
    assert float(boot["observed_delta"]) > 0.2
    assert float(boot["ci_lower"]) > 0
    decision = passes_stage1_gate(
        bootstrap=boot,
        per_direction_deltas={
            "vi_to_vi": 0.3,
            "en_to_en": 0.3,
            "vi_to_en": 0.3,
            "en_to_vi": 0.3,
        },
        recall_regression=0.0,
        incumbent_p95_ms=100.0,
        candidate_p95_ms=120.0,
        candidate_peak_rss_gib=2.0,
        incumbent_peak_rss_gib=1.5,
    )
    assert decision["passed"] is True


def test_bootstrap_keeps_incumbent_on_tiny_gain() -> None:
    incumbent = [("vi_to_vi", 0.7), ("en_to_en", 0.7), ("vi_to_en", 0.7), ("en_to_vi", 0.7)]
    candidate = [("vi_to_vi", 0.71), ("en_to_en", 0.71), ("vi_to_en", 0.71), ("en_to_vi", 0.71)]
    boot = paired_delta_bootstrap(
        incumbent_scores=incumbent,
        candidate_scores=candidate,
        resamples=200,
        seed=20260728,
    )
    decision = passes_stage1_gate(
        bootstrap=boot,
        per_direction_deltas={d: 0.01 for d, _ in incumbent},
        recall_regression=0.0,
        incumbent_p95_ms=100.0,
        candidate_p95_ms=120.0,
        candidate_peak_rss_gib=2.0,
        incumbent_peak_rss_gib=1.5,
    )
    assert decision["passed"] is False
    assert decision["decision"] == "keep_incumbent"
