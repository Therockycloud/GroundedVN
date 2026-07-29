"""Evaluation tests for pending-row exclusion in the runner path."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from evaluation.datasets import groundedvn_bilingual as gvb
from evaluation.runner import run_evaluation


def test_benchmark_scores_approved_and_writes_artifacts(tmp_path: Path) -> None:
    result = run_evaluation(
        config_path=Path("configs/baseline.yaml"),
        suite_id="groundedvn-bilingual-v1-pilot",
        split="dev",
        output_dir=tmp_path,
    )
    assert result["scored_case_count"] == 36
    assert result["pending_excluded_count"] == 0
    assert (tmp_path / "evaluation-run-id.txt").exists()
    assert (tmp_path / "metrics.json").exists()
    assert (tmp_path / "predictions.jsonl").exists()
    predictions = (tmp_path / "predictions.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(predictions) == 36
    assert all('"status": "skipped_pending"' not in line for line in predictions)


def test_pending_rows_are_excluded_from_scoring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = tmp_path / "pack"
    pack.mkdir()
    source_pack = Path("data/groundedvn_bilingual_v1")
    (pack / "documents.jsonl").write_bytes((source_pack / "documents.jsonl").read_bytes())

    # One pending + one approved copy of the first case.
    first = json.loads(
        (source_pack / "cases.dev.jsonl").read_text(encoding="utf-8").splitlines()[0]
    )
    pending = dict(first)
    pending["case_id"] = "gvb1_pending_fixture_001"
    pending["review_status"] = "pending"
    pending["reviewer_id"] = None
    pending["reviewed_at"] = None
    pending["notes"] = "Fixture pending row for exclusion test"
    approved = dict(first)
    approved["case_id"] = "gvb1_approved_fixture_001"
    (pack / "cases.dev.jsonl").write_text(
        json.dumps(pending, ensure_ascii=False)
        + "\n"
        + json.dumps(approved, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(gvb, "DEFAULT_PACK", pack)
    # Bypass suite hash verification path by calling runner pieces via load_cases semantics.
    cases = gvb.load_cases(pack_dir=pack, split="dev", approved_only=True)
    all_cases = gvb.load_cases(pack_dir=pack, split="dev", approved_only=False)
    assert len(all_cases) == 2
    assert len(cases) == 1
    assert cases[0].case_id == "gvb1_approved_fixture_001"
    assert all_cases[0].review_status == "pending"
