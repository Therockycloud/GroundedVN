"""MIRACL-en pooled-rerank diagnostic loader (non-blocking Stage 0 stub)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from groundedvn.domain.errors import DiagnosticUnavailableError


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    candidates = [Path.cwd(), *Path.cwd().parents, *here.parents]
    for candidate in candidates:
        if (candidate / "pyproject.toml").is_file():
            return candidate
    return Path.cwd()


ROOT = _repo_root()
MANIFEST_PATH = ROOT / "data" / "manifests" / "miracl-en-pooled-rerank-v1.json"


def prepare_pooled_rerank(*, mode: str = "pooled-rerank") -> dict[str, Any]:
    """Prepare MIRACL-en pooled-rerank diagnostic without large downloads.

    Stage 0 default path records `diagnostic_unavailable` when the pinned
    official run/corpus is not locally present and no download is authorized.
    """

    if mode == "full":
        raise DiagnosticUnavailableError(
            "full MIRACL-en download requires separate explicit approval"
        )
    if mode != "pooled-rerank":
        raise ValueError(f"unsupported mode: {mode}")

    # Never download the 32M+ passage corpus implicitly.
    local_marker = ROOT / "data" / "miracl_en" / "READY"
    if local_marker.exists():
        # Optional future local path; still no network.
        manifest = {
            "suite_id": "miracl-en-pooled-rerank-v1",
            "status": "local_ready",
            "mode": "pooled-rerank",
            "blocking": False,
            "labels": [
                "candidate-pool-conditioned reranking",
                "non-blocking",
                "not comparable to official full-corpus MIRACL retrieval scores",
            ],
            "metrics_allowed": ["ndcg@10", "mrr@10"],
            "metrics_forbidden": ["recall@100"],
        }
    else:
        manifest = {
            "suite_id": "miracl-en-pooled-rerank-v1",
            "status": "diagnostic_unavailable",
            "mode": "pooled-rerank",
            "blocking": False,
            "reason": (
                "Pinned official MIRACL-en run/corpus is not present locally; "
                "Stage 0 forbids unapproved large downloads."
            ),
            "labels": [
                "candidate-pool-conditioned reranking",
                "non-blocking",
                "not comparable to official full-corpus MIRACL retrieval scores",
            ],
            "metrics_allowed": ["ndcg@10", "mrr@10"],
            "metrics_forbidden": ["recall@100"],
            "query_selection": {
                "method": "sha256(miracl-en-pooled-rerank-v1\\0 + query_id) sort, first 200",
                "count": 200,
            },
        }

    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_diagnostic_manifest() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return prepare_pooled_rerank()
    payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("MIRACL diagnostic manifest must be a JSON object")
    return payload
