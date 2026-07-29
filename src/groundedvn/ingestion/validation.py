"""Ingestion validation helpers."""

from __future__ import annotations

from pathlib import PurePosixPath

from groundedvn.domain.errors import ValidationError

ALLOWED_MEDIA_TYPES = {
    "text/plain": {".txt", ".text"},
    "text/markdown": {".md", ".markdown"},
    "application/pdf": {".pdf"},
}

MAX_BYTES_TEXT = 5 * 1024 * 1024
MAX_BYTES_PDF = 20 * 1024 * 1024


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
    if media_type not in ALLOWED_MEDIA_TYPES:
        raise ValidationError(f"unsupported media type: {media_type}")
    if media_type == "application/pdf":
        if len(content) > MAX_BYTES_PDF:
            raise ValidationError("PDF content exceeds Stage 3 size limit (20 MiB)")
        if not content.startswith(b"%PDF-"):
            raise ValidationError("PDF content missing magic bytes")
        return
    if len(content) > MAX_BYTES_TEXT:
        raise ValidationError("content exceeds Stage 0 size limit")
    try:
        content.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValidationError("content must be valid UTF-8") from exc
