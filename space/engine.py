"""Build the demo pipeline: R3 (BM25 + dense via RRF, cross-encoder rerank), in-memory.

Indexes the synthetic bilingual corpus (data/groundedvn_bilingual_v1). No LLM: answers are
quoted sentences with citations; questions below the dev-calibrated floor are refused.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from groundedvn.api.app import build_state  # noqa: E402
from groundedvn.application.query import QueryService  # noqa: E402
from groundedvn.domain.models import QueryRequest, QueryResponse  # noqa: E402
from groundedvn.settings import load_config  # noqa: E402

CORPUS = ROOT / "data" / "groundedvn_bilingual_v1" / "documents.jsonl"
# Sentence-level cross-encoder floor, calibrated on the dev split (space/calibrate.py).
MIN_SENTENCE_SCORE = -1.39


def build() -> tuple[QueryService, dict[str, str]]:
    work = Path(tempfile.mkdtemp(prefix="gvn-"))
    cfg_raw = yaml.safe_load((ROOT / "configs" / "rag.yaml").read_text())
    cfg_raw["paths"] = {
        "data_dir": str(work),
        "sqlite_path": str(work / "metadata.sqlite3"),
        "source_root": str(work / "sources"),
        "index_root": str(work / "indexes"),
    }
    cfg_raw["abstention"]["min_sentence_score"] = MIN_SENTENCE_SCORE
    cfg_path = work / "config.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg_raw))
    state = build_state(config=load_config(cfg_path))

    titles: dict[str, str] = {}
    docs_dir = work / "docs"
    docs_dir.mkdir()
    for line in CORPUS.read_text().splitlines():
        doc = json.loads(line)
        path = docs_dir / doc["filename"]
        path.write_text(doc["text"])
        asyncio.run(state.ingest.ingest_file(path, language=doc["language"]))
        titles[doc["filename"]] = doc["title"]
    return state.query, titles


def ask(service: QueryService, question: str) -> QueryResponse:
    return asyncio.run(service.answer(QueryRequest(query=question, limit=10)))
