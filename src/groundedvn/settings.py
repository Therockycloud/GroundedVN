"""Typed environment and config loading."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ChunkerSettings(BaseModel):
    version: str = "groundedvn-chunker-v1"
    words: int = 500
    overlap_words: int = 75


class LexicalSettings(BaseModel):
    analyzer_id: str = "groundedvn-bm25-v1"
    k1: float = 1.2
    b: float = 0.75
    stopwords: list[str] = Field(default_factory=list)
    tokenizer: str = "unicode_word_lower"


class DenseSettings(BaseModel):
    enabled: bool = False
    model_id: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    model_revision: str = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
    dimension: int = 384
    query_format: str = "{query}"
    document_format: str = "{document}"


class FusionSettings(BaseModel):
    method: Literal["rrf"] = "rrf"
    k: int = 60
    channel_limit: int = 50
    fused_limit: int = 30


class RerankerSettings(BaseModel):
    enabled: bool = False
    model_id: str | None = None
    model_revision: str | None = None
    candidate_limit: int = 20
    prefer_fake: bool = False


class ContextSettings(BaseModel):
    max_evidence: int = 6
    max_chars: int = 6000


class GenerationSettings(BaseModel):
    mode: Literal["off", "extractive", "local"] = "off"
    adapter: Literal["none", "fake", "ollama"] = "none"
    model_id: str | None = None
    model_revision: str | None = None
    base_url: str = "http://127.0.0.1:11434"
    timeout_seconds: float = 30.0
    allow_cloud: bool = False


class AbstentionSettings(BaseModel):
    min_evidence_hits: int = 1
    min_top_score: float = 0.0
    min_quote_code_points: int = 12
    # Sentence-level cross-encoder floor for extractive answers; None disables it.
    min_sentence_score: float | None = None


class QdrantSettings(BaseModel):
    url: str = "http://127.0.0.1:6333"
    collection_prefix: str = "groundedvn"
    prefer_grpc: bool = False
    timeout_seconds: float = 30.0

    @field_validator("url")
    @classmethod
    def _loopback_url(cls, value: str) -> str:
        lowered = value.lower()
        if "127.0.0.1" not in lowered and "localhost" not in lowered:
            raise ValueError("Qdrant URL must bind/target loopback (127.0.0.1 or localhost)")
        return value


class ApiSettings(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    cors_origins: list[str] = Field(default_factory=list)
    fail_on_non_loopback: bool = True
    auth_required: bool = False

    @field_validator("host")
    @classmethod
    def _loopback_host(cls, value: str) -> str:
        if value not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("API host must be loopback")
        return value


class AuthSettings(BaseModel):
    required: bool = False
    token_ttl_seconds: int = 3600
    bootstrap_token_hash: str | None = None


class MetadataSettings(BaseModel):
    backend: Literal["sqlite", "postgres"] = "sqlite"
    database_url: str | None = None


class PdfSettings(BaseModel):
    max_bytes: int = 20 * 1024 * 1024
    max_pages: int = 100
    max_seconds: int = 30


class RemoteGenerationSettings(BaseModel):
    allow_remote: bool = False
    daily_token_limit: int = 100_000
    monthly_token_limit: int = 1_000_000
    budget_ledger_path: str = "artifacts/private/budget-ledger.json"


class JobsSettings(BaseModel):
    enabled: bool = False
    dsn: str | None = None
    quarantine_dir: Path = Path("data/local/jobs/quarantine")
    lease_seconds: int = 120


class AliasSettings(BaseModel):
    enabled: bool = False
    alias_prefix: str = "groundedvn_ws"
    retain_prior: bool = True


class RbacSettings(BaseModel):
    enabled: bool = False


class DeletionSettings(BaseModel):
    async_enabled: bool = False


class RecoverySettings(BaseModel):
    enabled: bool = False
    backup_root: Path = Path("data/local/backups")
    rto_minutes: int = 30
    rpo_hours: int = 24


class OperationsSettings(BaseModel):
    enabled: bool = False
    audit_log_path: Path = Path("artifacts/private/audit/audit.redacted.jsonl")


class EvaluationSettings(BaseModel):
    suite_id: str = "groundedvn-bilingual-v1-pilot"
    split: str = "dev"
    top_k: int = 10
    deny_test_split: bool = True
    score_only_approved: bool = True


class WorkspaceSettings(BaseModel):
    workspace_id: str = "wsp_01JGVN0BASE000000000000001"


class PathSettings(BaseModel):
    data_dir: Path = Path("data/local")
    sqlite_path: Path = Path("data/local/metadata.sqlite3")
    source_root: Path = Path("data/local/sources")
    index_root: Path = Path("data/local/indexes")


class BaselineConfig(BaseModel):
    pipeline_id: str = "R0"
    pipeline_version: str = "groundedvn-lexical-r0-v1"
    description: str = ""
    chunker: ChunkerSettings = Field(default_factory=ChunkerSettings)
    lexical: LexicalSettings = Field(default_factory=LexicalSettings)
    dense: DenseSettings = Field(default_factory=DenseSettings)
    fusion: FusionSettings = Field(default_factory=FusionSettings)
    reranker: RerankerSettings = Field(default_factory=RerankerSettings)
    context: ContextSettings = Field(default_factory=ContextSettings)
    generation: GenerationSettings = Field(default_factory=GenerationSettings)
    abstention: AbstentionSettings = Field(default_factory=AbstentionSettings)
    qdrant: QdrantSettings = Field(default_factory=QdrantSettings)
    api: ApiSettings = Field(default_factory=ApiSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    metadata: MetadataSettings = Field(default_factory=MetadataSettings)
    pdf: PdfSettings = Field(default_factory=PdfSettings)
    remote_generation: RemoteGenerationSettings = Field(default_factory=RemoteGenerationSettings)
    jobs: JobsSettings = Field(default_factory=JobsSettings)
    aliases: AliasSettings = Field(default_factory=AliasSettings)
    rbac: RbacSettings = Field(default_factory=RbacSettings)
    deletion: DeletionSettings = Field(default_factory=DeletionSettings)
    recovery: RecoverySettings = Field(default_factory=RecoverySettings)
    operations: OperationsSettings = Field(default_factory=OperationsSettings)
    retrieval_mode: Literal["lexical", "dense", "hybrid"] = "lexical"
    evaluation: EvaluationSettings = Field(default_factory=EvaluationSettings)
    workspace: WorkspaceSettings = Field(default_factory=WorkspaceSettings)
    paths: PathSettings = Field(default_factory=PathSettings)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GROUNDEDVN_", extra="ignore")

    config_path: Path = Path("configs/baseline.yaml")
    created_by: str = "local-operator"
    api_host: str | None = None
    api_port: int | None = None
    qdrant_url: str | None = None
    cors_origins: str | None = None
    workspace_id: str | None = None
    metadata_backend: str | None = None
    database_url: str | None = None
    auth_required: bool | None = None
    jobs_enabled: bool | None = None
    allow_non_loopback: bool = False

    def load_baseline(self) -> BaselineConfig:
        if self.config_path.exists():
            raw: dict[str, Any] = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
            # Map production-local flat keys into nested models
            if "metadata_backend" in raw and "metadata" not in raw:
                raw["metadata"] = {"backend": raw.pop("metadata_backend")}
            if (
                "auth" in raw
                and isinstance(raw["auth"], dict)
                and "required" not in raw["auth"]
                and "token_ttl_seconds" in raw["auth"]
            ):
                raw["auth"].setdefault("required", False)
            config = BaselineConfig.model_validate(raw)
        else:
            config = BaselineConfig()
        if self.api_host is not None:
            config.api.host = self.api_host
        if self.api_port is not None:
            config.api.port = self.api_port
        if self.qdrant_url is not None:
            config.qdrant.url = self.qdrant_url
        if self.cors_origins is not None:
            origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
            config.api.cors_origins = origins
        if self.workspace_id is not None:
            config.workspace.workspace_id = self.workspace_id
        if self.metadata_backend is not None:
            config.metadata.backend = self.metadata_backend  # type: ignore[assignment]
        if self.database_url is not None:
            config.metadata.database_url = self.database_url
        if self.auth_required is not None:
            config.auth.required = self.auth_required
            config.api.auth_required = self.auth_required
        if self.jobs_enabled is not None:
            config.jobs.enabled = self.jobs_enabled
        if self.allow_non_loopback:
            # Explicit operator override for TLS-proxy setups
            object.__setattr__(config.api, "fail_on_non_loopback", False)
        # Sync api.auth_required from auth.required
        if config.auth.required:
            config.api.auth_required = True
        return config


def load_config(path: Path | str) -> BaselineConfig:
    settings = Settings(config_path=Path(path))
    return settings.load_baseline()
