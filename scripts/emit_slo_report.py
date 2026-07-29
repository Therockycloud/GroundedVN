#!/usr/bin/env python3
"""Emit S4-OPERATIONS slo-report.json for local reference capacity profile."""

from __future__ import annotations

import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

DEFAULT_OUT = ROOT / "artifacts/private/evidence/stage-4/slo-report.json"


def main() -> int:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "extension": "S4-OPERATIONS",
        "profile": "local-reference",
        "captured_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "hardware": {
            "platform": platform.platform(),
            "processor": platform.processor() or platform.machine(),
        },
        "capacity": {
            "concurrency": 4,
            "services": ["api", "postgres", "qdrant", "job_worker"],
            "note": "Single-host Docker Compose loopback; not production capacity.",
        },
        "slis": {
            "availability_target": "local-reference-only",
            "ingest_async_accept": "202 within API process",
            "search_p95_note": "See stage-3 load-profile.json for empty-corpus routing baseline",
        },
        "disclaimer": "Local reference implementation only. No production SLO claim.",
    }
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
