"""Domain records and identifiers for GroundedVN Stage 0."""

from __future__ import annotations

import hashlib
import re
import secrets
import time
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RevisionStatus = Literal[
    "quarantined",
    "verified",
    "active",
    "superseded",
    "deletion_pending",
    "deleted",
]
Language = Literal["vi", "en", "mixed", "unknown"]
IndexState = Literal["building", "verified", "published", "retired", "failed", "revoked"]
AnswerLanguage = Literal["auto", "vi", "en"]

_ID_RE = {
    "workspace": re.compile(r"^wsp_[0-9A-HJKMNP-TV-Z]{26}$"),
    "document": re.compile(r"^doc_[0-9A-HJKMNP-TV-Z]{26}$"),
    "revision": re.compile(r"^rev_[0-9A-HJKMNP-TV-Z]{26}$"),
    "chunk": re.compile(r"^chk_[0-9a-f]{24}$"),
    "index": re.compile(r"^idx_[0-9A-HJKMNP-TV-Z]{26}$"),
    "request": re.compile(r"^req_[0-9A-HJKMNP-TV-Z]{26}$"),
    "eval_run": re.compile(r"^evr_[0-9A-HJKMNP-TV-Z]{26}$"),
}

# Crockford Base32 alphabet without I, L, O, U
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def _encode_crockford(value: int, length: int) -> str:
    chars: list[str] = []
    for _ in range(length):
        chars.append(_CROCKFORD[value & 31])
        value >>= 5
    return "".join(reversed(chars))


def new_ulid(prefix: str) -> str:
    """Generate a ULID-like opaque identifier with the given prefix."""

    millis = int(time.time() * 1000)
    randomness = int.from_bytes(secrets.token_bytes(10), "big")
    body = _encode_crockford(millis, 10) + _encode_crockford(randomness, 16)
    return f"{prefix}_{body}"


def deterministic_chunk_id(
    *,
    revision_id: str,
    chunker_version: str,
    ordinal: int,
) -> str:
    material = f"{revision_id}\0{chunker_version}\0{ordinal}".encode()
    digest = hashlib.sha256(material).hexdigest()[:24]
    return f"chk_{digest}"


def sha256_hex(data: bytes | str) -> str:
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


class SourceRevision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    document_id: str
    revision_id: str
    source_id: str
    filename: str
    media_type: str
    content_sha256: str
    byte_size: int
    parser_name: str
    parser_version: str
    created_at: datetime
    created_by: str
    status: RevisionStatus

    @field_validator("workspace_id")
    @classmethod
    def _workspace(cls, value: str) -> str:
        if not _ID_RE["workspace"].match(value):
            raise ValueError("invalid workspace_id")
        return value

    @field_validator("document_id")
    @classmethod
    def _document(cls, value: str) -> str:
        if not _ID_RE["document"].match(value):
            raise ValueError("invalid document_id")
        return value

    @field_validator("revision_id")
    @classmethod
    def _revision(cls, value: str) -> str:
        if not _ID_RE["revision"].match(value):
            raise ValueError("invalid revision_id")
        return value


class Chunk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    document_id: str
    revision_id: str
    chunk_id: str
    ordinal: int
    text: str
    title: str | None = None
    language: Language = "unknown"
    source_ref: str
    public_source_url: str | None = None
    page: int | None = None
    source_char_start: int
    source_char_end: int
    content_sha256: str
    chunker_version: str
    metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    @field_validator("chunk_id")
    @classmethod
    def _chunk(cls, value: str) -> str:
        if not _ID_RE["chunk"].match(value):
            raise ValueError("invalid chunk_id")
        return value

    @field_validator("text")
    @classmethod
    def _nonempty(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("chunk text must be non-empty")
        return value

    @model_validator(mode="after")
    def _offsets(self) -> Chunk:
        if self.source_char_start < 0 or self.source_char_end <= self.source_char_start:
            raise ValueError("invalid source offsets")
        if self.public_source_url is not None and not self.public_source_url.startswith("https://"):
            raise ValueError("public_source_url must be https when set")
        protected = {
            "workspace_id",
            "document_id",
            "revision_id",
            "chunk_id",
            "text",
            "source_ref",
        }
        if protected.intersection(self.metadata):
            raise ValueError("metadata cannot override protected keys")
        return self


class IndexManifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index_version: str
    physical_collection: str | None = None
    workspace_id: str
    pipeline_version: str
    created_at: datetime
    source_revision_ids: list[str]
    source_manifest_sha256: str
    document_count: int
    chunk_count: int
    dense_model_id: str | None = None
    dense_model_revision: str | None = None
    dense_dimension: int | None = None
    sparse_model_id: str
    sparse_model_revision: str
    chunker_config_sha256: str
    payload_schema_version: str
    verification_report_ref: str
    verification_report_sha256: str


class IndexStateEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index_version: str
    state: IndexState
    observed_at: datetime
    reason: str
    actor_id: str


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_ids: tuple[str, ...] = ()
    revision_ids: tuple[str, ...] = ()
    languages: tuple[Language, ...] = ()


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    filters: SearchFilters = Field(default_factory=SearchFilters)
    limit: int = 10
    include_debug: bool = False

    @field_validator("query")
    @classmethod
    def _query(cls, value: str) -> str:
        if not (1 <= len(value) <= 2000):
            raise ValueError("query must be 1–2000 Unicode code points")
        for ch in value:
            if ord(ch) < 32 and ch not in "\n\t":
                raise ValueError("query contains forbidden control characters")
        return value

    @field_validator("limit")
    @classmethod
    def _limit(cls, value: int) -> int:
        if not (1 <= value <= 50):
            raise ValueError("limit must be 1–50")
        return value


class QueryRequest(SearchRequest):
    answer_language: AnswerLanguage = "auto"
    max_evidence: int = 6

    @field_validator("max_evidence")
    @classmethod
    def _max_evidence(cls, value: int) -> int:
        if not (1 <= value <= 10):
            raise ValueError("max_evidence must be 1–10")
        return value


class SearchHit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    document_id: str
    revision_id: str
    index_version: str
    title: str | None = None
    source_ref: str
    public_source_url: str | None = None
    text: str
    page: int | None = None
    source_char_start: int
    source_char_end: int
    lexical_rank: int | None = None
    dense_rank: int | None = None
    fused_rank: int
    rerank_score: float | None = None


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    hits: list[SearchHit]
    index_version: str
    pipeline_version: str
    timings_ms: dict[str, float]


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation_id: str
    chunk_id: str
    document_id: str
    revision_id: str
    index_version: str
    source_ref: str
    public_source_url: str | None = None
    title: str | None = None
    page: int | None = None
    quote: str
    source_char_start: int
    source_char_end: int
    quote_start_in_chunk: int
    quote_end_in_chunk: int


class ProposedCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    quote_start_in_chunk: int
    quote_end_in_chunk: int


class DraftClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    text: str
    proposed_citations: list[ProposedCitation]


class DraftAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer_language: Literal["vi", "en"]
    claims: list[DraftClaim]


class AnswerClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    text: str
    answer_char_start: int
    answer_char_end: int
    citation_ids: list[str]


AbstentionReason = Literal[
    "insufficient_evidence",
    "conflicting_evidence",
    "citation_validation_failed",
    "policy_blocked",
    "upstream_unavailable",
]


class QueryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    status: Literal["answered", "abstained"]
    answer: str | None
    abstention_reason: AbstentionReason | None
    claims: list[AnswerClaim]
    citations: list[Citation]
    evidence: list[SearchHit]
    answer_language: Literal["vi", "en"]
    index_version: str
    pipeline_version: str
    model_id: str | None = None
    model_revision: str | None = None
    timings_ms: dict[str, float]

    @model_validator(mode="after")
    def _status_shape(self) -> QueryResponse:
        if self.status == "answered":
            if not self.answer or not self.claims or not self.citations:
                raise ValueError("answered responses require answer, claims, and citations")
            if self.abstention_reason is not None:
                raise ValueError("answered responses cannot include abstention_reason")
        else:
            if self.answer is not None or self.claims or self.citations:
                raise ValueError("abstained responses must clear answer/claims/citations")
            if self.abstention_reason is None:
                raise ValueError("abstained responses require abstention_reason")
        return self


class IndexVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index_version: str
    passed: bool
    expected_source_manifest_sha256: str
    observed_source_manifest_sha256: str
    expected_revision_ids: list[str]
    observed_revision_ids: list[str]
    document_count: int
    chunk_count: int
    vector_dimensions_valid: bool
    payload_schema_valid: bool
    workspace_filters_valid: bool
    smoke_queries_passed: bool
    failures: list[str]


class LocalIngestionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    record_id: str
    idempotency_key: str
    workspace_id: str
    revision_id: str
    index_version: str | None = None
    status: Literal["processing", "published", "failed", "purged"]
    started_at: datetime
    finished_at: datetime | None = None
    error_code: str | None = None


class PurgeVerification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_id: str
    workspace_id: str
    document_id: str
    revision_id: str
    source_sha256: str
    started_at: datetime
    finished_at: datetime
    source_absent: bool
    metadata_tombstoned: bool
    metadata_live_residue_count: int
    parsed_block_residue_count: int
    snapshot_residue_count: int
    vector_residue_count: int
    cache_residue_count: int
    evaluation_derivative_residue_count: int
    active_query_residue_count: int
    backup_status: Literal["not_configured", "purged", "pending_expiry"]
    revoked_rollback_manifest_ids: list[str]
    failed_staging_snapshot_ids: list[str]
    verification_query_hashes: list[str]
    passed: bool
    failures: list[str]


def utcnow() -> datetime:
    return datetime.now(UTC)


def source_manifest_sha256(revision_ids: list[str]) -> str:
    material = "\n".join(sorted(revision_ids)).encode()
    return sha256_hex(material)


def chunker_config_sha256(*, words: int, overlap_words: int, version: str) -> str:
    material = f"{version}|words={words}|overlap={overlap_words}".encode()
    return sha256_hex(material)


PROTECTED_METADATA_KEYS: set[str] = {
    "workspace_id",
    "document_id",
    "revision_id",
    "chunk_id",
    "text",
    "source_ref",
}


def ensure_id_prefix(value: str, kind: str) -> str:
    pattern = _ID_RE.get(kind)
    if pattern is None or not pattern.match(value):
        raise ValueError(f"invalid {kind} id: {value}")
    return value


def model_to_dict(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(mode="json")
