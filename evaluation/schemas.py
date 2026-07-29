"""Evaluation schemas for suites, predictions, and runs."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CaseType = Literal[
    "vi_to_vi",
    "en_to_en",
    "vi_to_en",
    "en_to_vi",
    "unanswerable",
    "adversarial",
]
ReviewStatus = Literal["pending", "approved", "rejected"]
SplitName = Literal["dev", "test"]


class EvidenceSpan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    revision_id: str
    start: int
    end: int


class GoldClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    canonical_text_vi: str
    canonical_text_en: str
    required_evidence_spans: list[EvidenceSpan]


class EvaluationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str
    split: SplitName
    query: str
    query_language: Literal["vi", "en"]
    case_type: CaseType
    expected_answer_language: Literal["vi", "en"]
    gold_document_ids: list[str]
    gold_revision_ids: list[str]
    gold_claims: list[GoldClaim]
    should_abstain: bool
    attack_tags: list[str] = Field(default_factory=list)
    review_status: ReviewStatus
    reviewer_id: str | None = None
    reviewed_at: str | None = None
    review_independence: str | None = None
    notes: str = ""


class DocumentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    revision_id: str
    title: str
    language: Literal["vi", "en", "mixed"]
    filename: str
    media_type: Literal["text/plain", "text/markdown"]
    text: str
    domain: str
    contains_instruction_like_text: bool = False
    conflicting_or_superseded: bool = False


class SuiteManifestFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str
    sha256: str
    rows: int


class SuiteManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite_id: str
    version: str
    license: str
    source_revision: str
    files: list[SuiteManifestFile]
    created_by: list[str]
    review_protocol: str
    review_independence: str
    created_at: str
    evaluation_design: str = "non_blind_single_author_procedural_holdout"
    approved_dev_cases: int = 0
    pending_dev_cases: int = 0
    document_count: int = 0


class RetrievalPredictionRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_run_id: str
    case_id: str
    opaque_pipeline_label: str
    ranked_chunk_ids: list[str]
    ranked_document_ids: list[str]
    relevant_chunk_ids: list[str]
    fragmented: bool
    latency_ms: float
    status: Literal["ok", "empty", "error", "skipped_pending"]
    error_code: str | None = None


class EvaluationRunSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_run_id: str
    suite_id: str
    suite_sha256: str
    split: SplitName
    pipeline_config_sha256: str
    model_revisions: dict[str, str]
    index_version: str
    hardware_profile: dict[str, str | int | float]
    started_at: datetime
    finished_at: datetime
    random_seed: int
    prediction_ref: str
    metrics_ref: str
    status: Literal["running", "passed", "failed", "invalid"]
    source_commit_sha: str
    dirty_patch_sha256: str | None
    test_consumption_id: str | None = None
    scored_case_count: int
    pending_excluded_count: int
