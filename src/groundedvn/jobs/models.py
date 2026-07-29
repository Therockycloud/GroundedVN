"""S4-JOBS domain models: durable leased ingestion steps."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

JobState = Literal[
    "PENDING",
    "VALIDATING",
    "PARSING",
    "CHUNKING",
    "ENCODING",
    "INDEXING",
    "VERIFYING",
    "READY_FOR_ACTIVATION",
    "ACTIVE",
    "RETRY_WAIT",
    "DEAD_LETTER",
    "CANCELLED",
    "FAILED",
]

JobStepName = Literal[
    "VALIDATING",
    "PARSING",
    "CHUNKING",
    "ENCODING",
    "INDEXING",
    "VERIFYING",
    "READY_FOR_ACTIVATION",
    "ACTIVE",
]

RETRYABLE_STEPS: frozenset[str] = frozenset(
    {
        "PARSING",
        "CHUNKING",
        "ENCODING",
        "INDEXING",
        "VERIFYING",
        "READY_FOR_ACTIVATION",
    }
)

NON_RETRYABLE_ERROR_PREFIXES = ("validation_", "policy_", "tombstone_")

MAX_ATTEMPTS = 5

STEP_ORDER: list[JobStepName] = [
    "VALIDATING",
    "PARSING",
    "CHUNKING",
    "ENCODING",
    "INDEXING",
    "VERIFYING",
    "READY_FOR_ACTIVATION",
    "ACTIVE",
]


class JobRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    workspace_id: str
    idempotency_key: str
    state: JobState
    filename: str
    content_sha256: str
    attempt: int = 0
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    input_hash: str
    output_manifest_ref: str | None = None
    index_version: str | None = None
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime
    next_retry_at: datetime | None = None
    content_path: str = ""


class JobStepRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: str
    step: JobStepName
    attempt: int
    lease_owner: str | None = None
    lease_expires_at: datetime | None = None
    input_hash: str
    output_manifest_ref: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    error_code: str | None = None


class JobCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    idempotency_key: str
    filename: str
    content_sha256: str
    input_hash: str
    content_path: str = Field(description="Local quarantined path to source bytes")
