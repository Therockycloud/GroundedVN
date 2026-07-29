"""Evaluation report helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, default=str) + "\n")


def summarize_metrics(metrics: dict[str, Any]) -> str:
    lines = [
        f"scored_rows={metrics.get('scored_rows', 0)}",
        f"macro_ndcg@10={metrics.get('macro_ndcg@10', 0.0):.6f}",
    ]
    per_type = metrics.get("per_case_type", {})
    if isinstance(per_type, dict):
        for case_type, values in sorted(per_type.items()):
            if not isinstance(values, dict):
                continue
            lines.append(
                f"{case_type}: ndcg@10={values.get('ndcg@10', 0.0):.6f} "
                f"mrr@10={values.get('mrr@10', 0.0):.6f} "
                f"recall@10={values.get('recall@10', 0.0):.6f} "
                f"hitrate@10={values.get('hitrate@10', 0.0):.6f}"
            )
    return "\n".join(lines)
