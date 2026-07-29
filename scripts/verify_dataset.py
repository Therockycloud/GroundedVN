#!/usr/bin/env python3
"""Verify GroundedVN bilingual pilot dataset integrity."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.datasets.groundedvn_bilingual import verify_pack  # noqa: E402


def verify_suite(suite: str) -> dict[str, object]:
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", default="groundedvn-bilingual-v1-pilot")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "artifacts/private/evidence/stage-0/dataset-verification.json",
    )
    args = parser.parse_args()
    report = verify_suite(args.suite)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0 if report.get("passed") else 1


if __name__ == "__main__":
    raise SystemExit(main())
