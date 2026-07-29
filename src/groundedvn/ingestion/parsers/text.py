"""Plain-text parser."""

from __future__ import annotations

from groundedvn.ingestion.normalize import normalize_bytes_as_text

PARSER_NAME = "text"
PARSER_VERSION = "1.0.0"


def parse_text(content: bytes) -> str:
    return normalize_bytes_as_text(content)
