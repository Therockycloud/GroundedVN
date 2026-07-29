"""PDF parser with strict resource limits for Stage 3.

Limits enforced:
- Max file size: 20 MiB
- Max pages: 100
- Max parse time: 30 seconds
- Subprocess isolation: runs pdfplumber in-process with signal-based timeout
- Content type must be application/pdf
"""

from __future__ import annotations

import io
import signal
import time
from contextlib import contextmanager
from typing import Iterator

_MAX_BYTES = 20 * 1024 * 1024  # 20 MiB
_MAX_PAGES = 100
_MAX_SECONDS = 30
_ALLOWED_MIME = "application/pdf"


class PdfParseError(ValueError):
    """Raised when PDF parsing fails or a limit is exceeded."""


@contextmanager
def _timeout(seconds: int) -> Iterator[None]:
    """SIGALRM-based timeout context manager (POSIX only)."""

    def _handler(signum: int, frame: object) -> None:
        raise PdfParseError(f"PDF parsing exceeded {seconds}s time limit")

    old = signal.signal(signal.SIGALRM, _handler)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old)


def parse_pdf(
    data: bytes,
    *,
    content_type: str = "application/pdf",
    max_bytes: int = _MAX_BYTES,
    max_pages: int = _MAX_PAGES,
    max_seconds: int = _MAX_SECONDS,
) -> str:
    """Parse PDF bytes and return plain-text content.

    Raises PdfParseError on any limit violation or parse failure.
    Never executes embedded JavaScript or external resources.
    """
    # 1. Type check
    if not content_type.startswith("application/pdf"):
        raise PdfParseError(f"unsupported content type: {content_type!r}; expected application/pdf")

    # 2. Size check (before allocation)
    if len(data) > max_bytes:
        raise PdfParseError(
            f"PDF size {len(data):,} bytes exceeds limit {max_bytes:,} bytes"
        )
    if len(data) == 0:
        raise PdfParseError("PDF data is empty")

    # 3. Parse with timeout
    try:
        import pdfplumber
    except ImportError as exc:
        raise PdfParseError("pdfplumber not installed") from exc

    text_parts: list[str] = []
    try:
        with _timeout(max_seconds):
            with pdfplumber.open(io.BytesIO(data)) as pdf:
                n_pages = len(pdf.pages)
                if n_pages > max_pages:
                    raise PdfParseError(
                        f"PDF has {n_pages} pages, exceeds limit {max_pages}"
                    )
                for page in pdf.pages:
                    page_text = page.extract_text() or ""
                    text_parts.append(page_text)
    except PdfParseError:
        raise
    except Exception as exc:
        raise PdfParseError(f"PDF parse failed: {exc}") from exc

    return "\n".join(text_parts)


def validate_pdf_upload(
    data: bytes,
    declared_content_type: str,
    *,
    max_bytes: int = _MAX_BYTES,
    max_pages: int = _MAX_PAGES,
) -> None:
    """Validate PDF upload metadata before parsing. Raises PdfParseError on violation."""
    if not declared_content_type.startswith("application/pdf"):
        raise PdfParseError(
            f"Declared content type {declared_content_type!r} is not application/pdf"
        )
    if len(data) > max_bytes:
        raise PdfParseError(
            f"Upload size {len(data):,} bytes exceeds {max_bytes:,} byte limit"
        )
    if len(data) < 5 or data[:5] != b"%PDF-":
        raise PdfParseError("Data does not start with PDF magic bytes (%PDF-)")
