"""Stage 3 PDF hostile-input and limit tests."""

from __future__ import annotations

import pytest

from groundedvn.ingestion.parsers.pdf import PdfParseError, parse_pdf, validate_pdf_upload


_MINIMAL_PDF = (
    b"%PDF-1.4\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
    b"/Contents 4 0 R /Resources << >> >>\nendobj\n"
    b"4 0 obj\n<< /Length 44 >>\nstream\nBT /F1 12 Tf 100 700 Td (Hello) Tj ET\nendstream\nendobj\n"
    b"xref\n0 5\n0000000000 65535 f \n0000000009 00000 n \n0000000058 00000 n \n"
    b"0000000115 00000 n \n0000000266 00000 n \n"
    b"trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n359\n%%EOF"
)


def test_validate_wrong_content_type() -> None:
    with pytest.raises(PdfParseError, match="application/pdf"):
        validate_pdf_upload(b"%PDF-1.4", "text/plain")


def test_validate_no_magic_bytes() -> None:
    with pytest.raises(PdfParseError, match="magic bytes"):
        validate_pdf_upload(b"Not a PDF at all", "application/pdf")


def test_validate_size_limit() -> None:
    big = b"%PDF-1.4" + b"X" * (21 * 1024 * 1024)
    with pytest.raises(PdfParseError, match="exceeds"):
        validate_pdf_upload(big, "application/pdf", max_bytes=20 * 1024 * 1024)


def test_parse_wrong_content_type() -> None:
    with pytest.raises(PdfParseError, match="application/pdf"):
        parse_pdf(b"%PDF-1.4", content_type="text/html")


def test_parse_empty_data() -> None:
    with pytest.raises(PdfParseError, match="empty"):
        parse_pdf(b"", content_type="application/pdf")


def test_parse_size_too_large() -> None:
    big = b"%PDF-1.4" + b"X" * (21 * 1024 * 1024)
    with pytest.raises(PdfParseError, match="exceeds"):
        parse_pdf(big, content_type="application/pdf", max_bytes=20 * 1024 * 1024)


def test_parse_garbage_data() -> None:
    with pytest.raises(PdfParseError):
        parse_pdf(b"%PDF-1.4 GARBAGE DATA NOT A REAL PDF", content_type="application/pdf")


def test_parse_truncated_pdf() -> None:
    with pytest.raises(PdfParseError):
        parse_pdf(b"%PDF-1.4\n1 0 obj", content_type="application/pdf")


def test_parse_page_limit() -> None:
    """parse_pdf must reject PDFs exceeding max_pages even if parseable."""
    # We test the validation logic directly with a mock-like check
    # (building a real 101-page PDF inline is impractical; test the guard path)
    import unittest.mock as mock
    import pdfplumber

    fake_pages = [mock.MagicMock() for _ in range(101)]
    for p in fake_pages:
        p.extract_text.return_value = "text"

    with mock.patch("pdfplumber.open") as mock_open:
        ctx = mock.MagicMock()
        ctx.__enter__ = mock.Mock(return_value=ctx)
        ctx.__exit__ = mock.Mock(return_value=False)
        ctx.pages = fake_pages
        mock_open.return_value = ctx

        with pytest.raises(PdfParseError, match="pages"):
            parse_pdf(_MINIMAL_PDF, content_type="application/pdf", max_pages=100)
