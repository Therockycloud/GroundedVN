"""Markdown parser (Stage 0 keeps structure as normalized text)."""

from __future__ import annotations

from groundedvn.ingestion.normalize import normalize_bytes_as_text

PARSER_NAME = "markdown"
PARSER_VERSION = "1.0.0"


def parse_markdown(content: bytes) -> str:
    # Stage 0: preserve Markdown as canonical NFC+LF text without HTML rendering.
    return normalize_bytes_as_text(content)
