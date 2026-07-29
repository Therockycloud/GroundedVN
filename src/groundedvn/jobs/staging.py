"""Helpers for staging async ingestion uploads (S4-JOBS)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from groundedvn.ingestion.validation import (
    detect_media_type,
    validate_content_bytes,
    validate_filename,
)
from groundedvn.settings import BaselineConfig


def stage_async_upload(
    cfg: BaselineConfig,
    *,
    workspace_id: str,
    filename: str,
    content: bytes,
    language: str = "unknown",
    title: str | None = None,
    idempotency_key: str | None = None,
) -> tuple[Path, str]:
    """Validate upload bytes and write quarantined staging files.

    Returns (content_path, idempotency_key).
    """
    filename = validate_filename(filename)
    media_type = detect_media_type(filename)
    validate_content_bytes(content, media_type=media_type)
    content_hash = hashlib.sha256(content).hexdigest()
    key = idempotency_key or f"{workspace_id}:{content_hash}:{filename}"
    staging_dir = (
        cfg.jobs.quarantine_dir
        / workspace_id
        / hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    )
    staging_dir.mkdir(parents=True, exist_ok=True)
    content_path = staging_dir / filename
    content_path.write_bytes(content)
    (staging_dir / "meta.json").write_text(
        json.dumps({"language": language, "title": title}),
        encoding="utf-8",
    )
    return content_path, key
