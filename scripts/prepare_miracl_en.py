#!/usr/bin/env python3
"""Prepare MIRACL-en pooled-rerank diagnostic without large downloads."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.datasets.miracl_en import prepare_pooled_rerank  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=["pooled-rerank", "full"],
        default="pooled-rerank",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "artifacts/private/evidence/stage-0/miracl-pooled-manifest-or-unavailable.json",
    )
    args = parser.parse_args()
    if args.mode == "full":
        payload = {
            "suite_id": "miracl-en-full-dev",
            "status": "diagnostic_unavailable",
            "blocking": False,
            "reason": "Full MIRACL download is not authorized in Stage 0.",
        }
        code = 0
    else:
        payload = prepare_pooled_rerank(mode=args.mode)
        code = 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    # Non-blocking: diagnostic_unavailable is a successful Stage 0 outcome.
    return code


if __name__ == "__main__":
    raise SystemExit(main())
