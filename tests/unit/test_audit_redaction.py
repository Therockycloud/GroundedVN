"""S4-OPERATIONS: audit redaction."""

from __future__ import annotations

from pathlib import Path

from groundedvn.observability.audit import RedactedAuditLog


def test_audit_strips_forbidden_fields(tmp_path: Path) -> None:
    log = RedactedAuditLog(tmp_path / "a.jsonl")
    rec = log.write("delete_document", revision_id="rev_1", query="secret", token="abc")
    assert "query" not in rec
    assert "token" not in rec
    assert rec["revision_id"] == "rev_1"
    raw = (tmp_path / "a.jsonl").read_text(encoding="utf-8")
    assert "secret" not in raw
