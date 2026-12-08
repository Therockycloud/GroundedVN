"""Calibrate the demo's sentence-level abstention threshold on the dev split only.

Usage: uv run --with pyyaml python space/calibrate.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine import ROOT, build  # noqa: E402

from groundedvn.domain.models import SearchRequest  # noqa: E402
from groundedvn.generation.abstention import calibrate_threshold  # noqa: E402
from groundedvn.generation.extractive import _scored_choice  # noqa: E402

SERVICE, _ = build()
cases_path = ROOT / "data/groundedvn_bilingual_v1/cases.dev.jsonl"
cases = [json.loads(line) for line in cases_path.read_text().splitlines()]
scorer = SERVICE._reranker.score_pairs
rows = []
for c in cases:
    hits = asyncio.run(SERVICE.search(SearchRequest(query=c["query"], limit=20))).hits
    choice = _scored_choice(c["query"], hits, scorer)
    rows.append((choice[3] if choice else -99.0, bool(c["should_abstain"]), c["case_type"]))
for score, abstain, kind in sorted(rows):
    print(f"{score:8.3f} {'ABSTAIN' if abstain else 'answer':7} {kind}")
print(calibrate_threshold([(s, a) for s, a, _ in rows]))
