#!/usr/bin/env python3
"""Run Stage 0/1 retrieval benchmarks (dev only; test denied)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.runner import run_evaluation, run_stage1_experiment  # noqa: E402
from groundedvn.domain.errors import SplitDeniedError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/baseline.yaml")
    parser.add_argument("--suite", default=None)
    parser.add_argument("--split", default="dev")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
    )
    args = parser.parse_args()
    if args.split == "test":
        print("ERROR: test split is denied for default benchmark", file=sys.stderr)
        return 2

    config_name = args.config.name
    is_stage1 = "stage-1" in str(args.config) or config_name.startswith("stage-1")
    try:
        if is_stage1:
            output = args.output_dir or (ROOT / "artifacts/private/evidence/stage-1")
            result = run_stage1_experiment(
                experiment_config=args.config,
                split=args.split,
                output_dir=output,
            )
        else:
            suite = args.suite or "groundedvn-bilingual-v1-pilot"
            output = args.output_dir or (ROOT / "artifacts/private/evidence/stage-0")
            result = run_evaluation(
                config_path=args.config,
                suite_id=suite,
                split=args.split,
                output_dir=output,
            )
    except SplitDeniedError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
