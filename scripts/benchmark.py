#!/usr/bin/env python3
"""Run Stage 0 lexical baseline benchmark (dev/pilot only)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.runner import run_evaluation  # noqa: E402
from groundedvn.domain.errors import SplitDeniedError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/baseline.yaml")
    parser.add_argument("--suite", default="groundedvn-bilingual-v1-pilot")
    parser.add_argument("--split", default="dev")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "artifacts/private/evidence/stage-0",
    )
    args = parser.parse_args()
    if args.split == "test":
        print("ERROR: test split is denied for default Stage 0 benchmark", file=sys.stderr)
        return 2
    try:
        result = run_evaluation(
            config_path=args.config,
            suite_id=args.suite,
            split=args.split,
            output_dir=args.output_dir,
        )
    except SplitDeniedError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
