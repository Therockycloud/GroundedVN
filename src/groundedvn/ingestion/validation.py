"""Ingestion validation helpers."""

from __future__ import annotations

from pathlib import PurePosixPath

from groundedvn.domain.errors import ValidationError

ALLOWED_MEDIA_TYPES = {
    "text/plain": {".txt", ".text"},
    "text/markdown": {".md", ".markdown"},
}

MAX_BYTES = 5 * 1024 * 1024


def validate_filename(filename: str) -> str:
    name = PurePosixPath(filename).name
    if not name or name in {".", ".."}:
        raise ValidationError("filename is required")
    if "/" in filename or "\\" in filename or ".." in filename:
        raise ValidationError("filename must not contain path components")
    return name


def detect_media_type(filename: str) -> str:
    suffix = PurePosixPath(filename).suffix.lower()
    for media_type, suffixes in ALLOWED_MEDIA_TYPES.items():
        if suffix in suffixes:
            return media_type
    raise ValidationError(f"unsupported file type: {suffix or '<none>'}")


def validate_content_bytes(content: bytes, *, media_type: str) -> None:
    if not content:
        raise ValidationError("empty content")
    if len(content) > MAX_BYTES:
        raise ValidationError("content exceeds Stage 0 size limit")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("content must be valid UTF-8") from exc
    if media_type not in ALLOWED_MEDIA_TYPES:
        raise ValidationError(f"unsupported media type: {media_type}")
