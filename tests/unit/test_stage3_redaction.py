"""Stage 3 telemetry redaction tests — no raw query/answer/document in logs."""

from __future__ import annotations

from groundedvn.observability.telemetry import redact, redact_text


def test_redact_query_field() -> None:
    result = redact({"query": "tìm việc làm ở Hà Nội", "limit": 10})
    assert result["query"] == "<redacted>"
    assert result["limit"] == 10


def test_redact_answer_field() -> None:
    result = redact({"answer": "Câu trả lời là...", "score": 0.9})
    assert result["answer"] == "<redacted>"


def test_redact_token_field() -> None:
    result = redact({"token": "secret123", "workspace_id": "wsp_A"})
    assert result["token"] == "<redacted>"
    assert result["workspace_id"] == "wsp_A"


def test_redact_authorization_header() -> None:
    result = redact({"authorization": "Bearer eyJhb...", "content-type": "application/json"})
    assert result["authorization"] == "<redacted>"
    assert result["content-type"] == "application/json"


def test_redact_nested_dict() -> None:
    result = redact({"request": {"query": "sensitive text", "workspace_id": "wsp_A"}})
    assert result["request"]["query"] == "<redacted>"
    assert result["request"]["workspace_id"] == "wsp_A"


def test_redact_case_insensitive_key() -> None:
    result = redact({"Authorization": "Bearer abc123"})
    assert result["Authorization"] == "<redacted>"


def test_redact_text_always_sentinel() -> None:
    assert redact_text("any text at all") == "<redacted>"
    assert redact_text("") == "<redacted>"


def test_redact_non_sensitive_field_preserved() -> None:
    result = redact(
        {
            "workspace_id": "wsp_A",
            "document_id": "doc_B",
            "revision_id": "rev_C",
            "status": "active",
            "chunk_count": 42,
        }
    )
    assert result["workspace_id"] == "wsp_A"
    assert result["document_id"] == "doc_B"
    assert result["chunk_count"] == 42
