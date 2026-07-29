#!/usr/bin/env python3
"""Verify GroundedVN bilingual dataset integrity (dev / seal-test)."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.datasets.groundedvn_bilingual import verify_pack  # noqa: E402
from groundedvn.domain.errors import SplitDeniedError  # noqa: E402


def _normalize_suite(suite: str) -> str:
    if suite in {"groundedvn-bilingual-v1", "groundedvn-bilingual-v1-dev"}:
        return "groundedvn-bilingual-v1-dev"
    return suite


def verify_suite(suite: str) -> dict[str, object]:
    suite = _normalize_suite(suite)
    if suite not in {
        "groundedvn-bilingual-v1-pilot",
        "groundedvn-bilingual-v1-dev",
    }:
        return {
            "suite_id": suite,
            "passed": False,
            "failures": [f"unsupported suite: {suite}"],
        }
    return verify_pack(suite_id=suite)


def seal_test(*, suite: str, pipeline_freeze_commit: str | None) -> dict[str, object]:
    """Default-deny seal until a clean pipeline-freeze commit is supplied."""

    if not pipeline_freeze_commit:
        return {
            "suite_id": suite,
            "passed": False,
            "failures": [
                "seal-test is default-deny until --pipeline-freeze-commit is provided"
            ],
            "sealed": False,
        }
    # Prove commit exists; do not author test rows here.
    try:
        subprocess.check_output(
            ["git", "rev-parse", "--verify", pipeline_freeze_commit],
            cwd=ROOT,
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return {
            "suite_id": suite,
            "passed": False,
            "failures": [f"unknown pipeline-freeze commit: {pipeline_freeze_commit}"],
            "sealed": False,
        }
    pack = ROOT / "data" / "groundedvn_bilingual_v1" / "cases.test.jsonl"
    if pack.exists():
        return {
            "suite_id": suite,
            "passed": False,
            "failures": [
                "cases.test.jsonl already present; agent must not create/read test rows "
                "in Stage 2A implementation pass"
            ],
            "sealed": False,
            "pipeline_freeze_commit": pipeline_freeze_commit,
        }
    return {
        "suite_id": suite,
        "passed": False,
        "failures": [
            "seal-test acknowledged pipeline-freeze commit but Stage 2A agent pass "
            "stops before human test authoring; no test rows created"
        ],
        "sealed": False,
        "pipeline_freeze_commit": pipeline_freeze_commit,
        "next": "human authors/reviews/seals 48 test cases with permitted-diff proof",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", default="groundedvn-bilingual-v1-pilot")
    parser.add_argument("--verify-dev", action="store_true")
    parser.add_argument("--seal-test", action="store_true")
    parser.add_argument("--pipeline-freeze-commit", default=None)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
    )
    args = parser.parse_args()

    if args.seal_test:
        report = seal_test(
            suite=_normalize_suite(args.suite),
            pipeline_freeze_commit=args.pipeline_freeze_commit,
        )
        out = args.output or (
            ROOT / "artifacts/private/evidence/stage-2a/seal-test-denied.json"
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, indent=2))
        return 2 if not report.get("sealed") else 0

    suite = args.suite
    if args.verify_dev:
        suite = "groundedvn-bilingual-v1-dev"
    try:
        report = verify_suite(suite)
    except SplitDeniedError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    out = args.output
    if out is None:
        if args.verify_dev or "v1-dev" in _normalize_suite(suite) or suite.endswith("v1"):
            out = ROOT / "artifacts/private/evidence/stage-2a/dataset-verification.json"
        else:
            out = ROOT / "artifacts/private/evidence/stage-0/dataset-verification.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
