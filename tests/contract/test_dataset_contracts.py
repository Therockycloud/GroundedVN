"""Contract tests for evaluation pack schema and pending exclusion."""

from __future__ import annotations

import pytest

from evaluation.datasets.groundedvn_bilingual import load_cases, load_documents, verify_pack
from groundedvn.domain.errors import SplitDeniedError


def test_pilot_pack_counts_and_hashes() -> None:
    report = verify_pack(suite_id="groundedvn-bilingual-v1-pilot")
    assert report["passed"] is True
    assert report["document_count"] == 12
    assert report["case_count"] == 36
    assert report["pending_count"] == 0
    assert report["approved_count"] == 36
    assert report["scored_case_count"] == 36
    assert report["pending_excluded_from_scoring"] is True


def test_dev_pack_all_approved_for_stage1() -> None:
    report = verify_pack(suite_id="groundedvn-bilingual-v1-dev")
    assert report["passed"] is True, report.get("failures")
    assert report["document_count"] == 40
    assert report["case_count"] == 72
    assert report["approved_count"] == 72
    assert report["pending_count"] == 0
    assert report["stage1_72_approved_gate"] is True
    assert report["stage2a_40_document_gate"] is True
    docs = load_documents()
    assert len(docs) == 40
    approved = load_cases(split="dev", approved_only=True)
    all_dev = load_cases(split="dev", approved_only=False)
    assert len(all_dev) == 72
    assert len(approved) == 72
    assert all(c.review_status == "approved" for c in all_dev)
    assert all(c.reviewer_id == "pham-hoang-hai" for c in approved)
    assert all(c.reviewed_at for c in approved)
    assert all(c.notes for c in approved)


def test_test_split_denied_by_default() -> None:
    with pytest.raises(SplitDeniedError):
        load_cases(split="test", approved_only=False)
