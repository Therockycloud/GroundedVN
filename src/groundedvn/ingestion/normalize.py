"""Unicode and content normalization."""

from __future__ import annotations

import unicodedata


def normalize_text(text: str) -> str:
    """Return Unicode NFC text with LF line endings."""

    nfc = unicodedata.normalize("NFC", text)
    return nfc.replace("\r\n", "\n").replace("\r", "\n")


def normalize_bytes_as_text(data: bytes, *, encoding: str = "utf-8") -> str:
    return normalize_text(data.decode(encoding))
