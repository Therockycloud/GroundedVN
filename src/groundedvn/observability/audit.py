"""S4-OPERATIONS: redacted audit sink (local reference)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class RedactedAuditLog:
    """Append-only JSONL audit with forbidden raw content fields stripped."""

    FORBIDDEN = {
        "query",
        "text",
        "answer",
        "authorization",
        "cookie",
        "token",
        "content",
        "prompt",
    }

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, event_type: str, **fields: Any) -> dict[str, Any]:
        safe = {k: v for k, v in fields.items() if k.lower() not in self.FORBIDDEN}
        record = {
            "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "event": event_type,
            **safe,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        return record
