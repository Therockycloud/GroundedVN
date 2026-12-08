"""One-shot held-out check of the demo pipeline on the test split.

Usage: uv run --with pyyaml python space/evaluate_test.py
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from engine import ROOT, build  # noqa: E402

from groundedvn.domain.models import QueryRequest  # noqa: E402

SERVICE, _ = build()
cases_path = ROOT / "data/groundedvn_bilingual_v1/cases.test.jsonl"
cases = [json.loads(line) for line in cases_path.read_text().splitlines()]
docs_path = ROOT / "data/groundedvn_bilingual_v1/documents.jsonl"
filename = {
    d["document_id"]: d["filename"] for d in map(json.loads, docs_path.read_text().splitlines())
}
tp = fp = fn = tn = 0
right_doc = answered = 0
for c in cases:
    r = asyncio.run(SERVICE.answer(QueryRequest(query=c["query"], limit=10)))
    abstained = r.status == "abstained"
    should = bool(c["should_abstain"])
    tp += abstained and should
    fp += abstained and not should
    fn += (not abstained) and should
    tn += (not abstained) and not should
    if not abstained and not should:
        answered += 1
        cited = {x.title for x in r.citations}
        right_doc += bool(cited & {filename[d] for d in c["gold_document_ids"]})
n_abs = tp + fn
print(f"cases={len(cases)} should_abstain={n_abs}")
print(f"abstention recall={tp / n_abs:.2f} precision={tp / max(1, tp + fp):.2f}")
print(f"answerable answered={tn}/{tn + fp}, cited gold document={right_doc}/{answered}")
