"""FastAPI Stage 3 production-shaped local API."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from groundedvn.adapters.auth import LocalTokenStore, TokenScope, build_cors_allow_list
from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.qdrant import QdrantIndexStore
from groundedvn.adapters.rbac import WorkspaceRegistry, route_action
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.activate_index import ActivateIndexService, AliasBook
from groundedvn.application.delete_data import DeleteService
from groundedvn.application.ingest import IngestService
from groundedvn.application.query import QueryService
from groundedvn.domain.errors import ConflictError, GroundedVNError, NotFoundError, ValidationError
from groundedvn.domain.models import QueryRequest, SearchFilters, SearchRequest, new_ulid
from groundedvn.jobs.deletion_executor import enqueue_deletion
from groundedvn.jobs.staging import stage_async_upload
from groundedvn.jobs.store import JobStore
from groundedvn.jobs.worker import JobWorker
from groundedvn.observability.audit import RedactedAuditLog
from groundedvn.retrieval.dense import EmbeddingEncoder, HashingEmbedder
from groundedvn.retrieval.hybrid import HybridIndexFacade, InMemoryDenseIndex
from groundedvn.settings import BaselineConfig, Settings, load_config


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class SearchBody(BaseModel):
    query: str
    limit: int = 10
    include_debug: bool = False
    document_ids: list[str] = Field(default_factory=list)
    revision_ids: list[str] = Field(default_factory=list)
    languages: list[Literal["vi", "en", "mixed", "unknown"]] = Field(default_factory=list)


class AnswerBody(BaseModel):
    query: str
    limit: int = 10
    max_evidence: int = 6
    answer_language: Literal["auto", "vi", "en"] = "auto"
    include_debug: bool = False
    document_ids: list[str] = Field(default_factory=list)
    revision_ids: list[str] = Field(default_factory=list)
    languages: list[Literal["vi", "en", "mixed", "unknown"]] = Field(default_factory=list)
    provider_consent: bool = False
    budget_acknowledgment: str = ""


@dataclass
class AppState:
    config: BaselineConfig
    metadata: Any
    sources: LocalFileSourceStore
    ingest: IngestService
    query: QueryService
    delete: DeleteService
    qdrant: QdrantIndexStore | None
    memory_dense: InMemoryDenseIndex
    encoder: EmbeddingEncoder | None
    tokens: LocalTokenStore = field(default_factory=LocalTokenStore)
    job_store: JobStore | None = None
    activate: ActivateIndexService | None = None
    alias_book: AliasBook = field(default_factory=AliasBook)
    workspace_registry: WorkspaceRegistry = field(default_factory=WorkspaceRegistry)
    audit: RedactedAuditLog | None = None


def _is_loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


class ConfigurationStartupError(RuntimeError):
    pass


def _build_metadata(cfg: BaselineConfig) -> Any:
    backend = cfg.metadata.backend
    dsn = cfg.metadata.database_url or os.environ.get("DATABASE_URL")
    if backend == "postgres":
        from groundedvn.adapters.postgres import PostgresStore

        if not dsn:
            raise ConfigurationStartupError(
                "PostgreSQL metadata backend requires DATABASE_URL or metadata.database_url"
            )
        return PostgresStore(dsn)
    return SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)


def _build_job_store(cfg: BaselineConfig) -> JobStore | None:
    if not cfg.jobs.enabled:
        return None
    dsn = cfg.jobs.dsn
    if not dsn and cfg.metadata.backend == "postgres":
        dsn = cfg.metadata.database_url or os.environ.get("DATABASE_URL")
    if not dsn:
        jobs_path = cfg.paths.data_dir / "jobs.sqlite3"
        jobs_path.parent.mkdir(parents=True, exist_ok=True)
        dsn = f"sqlite:///{jobs_path}"
    cfg.jobs.quarantine_dir.mkdir(parents=True, exist_ok=True)
    return JobStore(dsn)


def build_state(
    *,
    config: BaselineConfig | None = None,
    encoder: EmbeddingEncoder | None = None,
    qdrant: QdrantIndexStore | None = None,
    use_hashing_embedder: bool = False,
    tokens: LocalTokenStore | None = None,
) -> AppState:
    cfg = config or Settings().load_baseline()
    if cfg.api.fail_on_non_loopback and not _is_loopback(cfg.api.host):
        raise ConfigurationStartupError("API host must be loopback")
    host = cfg.qdrant.url.split("://", 1)[-1].split(":")[0]
    if host not in {"127.0.0.1", "localhost"}:
        raise ConfigurationStartupError("Qdrant must target loopback")

    cfg.paths.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.paths.source_root.mkdir(parents=True, exist_ok=True)
    cfg.paths.index_root.mkdir(parents=True, exist_ok=True)

    metadata = _build_metadata(cfg)
    sources = LocalFileSourceStore(cfg.paths.source_root)
    memory_dense = InMemoryDenseIndex()

    resolved_encoder = encoder
    if resolved_encoder is None and (cfg.dense.enabled or cfg.retrieval_mode != "lexical"):
        if use_hashing_embedder:
            resolved_encoder = HashingEmbedder(dimension=cfg.dense.dimension)
        else:
            try:
                from groundedvn.retrieval.dense import SentenceTransformerEmbedder

                resolved_encoder = SentenceTransformerEmbedder(
                    model_id=cfg.dense.model_id,
                    model_revision=cfg.dense.model_revision,
                    dimension=cfg.dense.dimension,
                    query_format=cfg.dense.query_format,
                    document_format=cfg.dense.document_format,
                )
            except Exception:
                resolved_encoder = HashingEmbedder(dimension=cfg.dense.dimension)

    qdrant_client = qdrant
    if qdrant_client is None and cfg.dense.enabled:
        try:
            candidate = QdrantIndexStore(
                url=cfg.qdrant.url,
                collection_prefix=cfg.qdrant.collection_prefix,
                encoder=resolved_encoder,
                prefer_grpc=cfg.qdrant.prefer_grpc,
                timeout_seconds=cfg.qdrant.timeout_seconds,
            )
            if candidate.health():
                qdrant_client = candidate
        except Exception:
            qdrant_client = None

    facade = HybridIndexFacade(
        metadata=metadata,
        encoder=resolved_encoder,
        qdrant=qdrant_client,
        memory_dense=memory_dense,
        config=cfg,
    )
    ingest = IngestService(
        metadata=metadata,
        sources=sources,
        config=cfg,
        index_facade=facade,
    )
    query = QueryService(
        metadata=metadata,
        config=cfg,
        encoder=resolved_encoder,
        qdrant=qdrant_client,
        memory_dense=memory_dense,
    )
    delete = DeleteService(
        metadata=metadata,
        sources=sources,
        qdrant=qdrant_client,
        memory_dense=memory_dense,
    )
    job_store = _build_job_store(cfg)
    alias_book = AliasBook()
    activate = ActivateIndexService(
        metadata=metadata,
        config=cfg,
        dense_index=qdrant_client if cfg.aliases.enabled else None,
        alias_book=alias_book,
    )
    registry = WorkspaceRegistry()
    registry.ensure_workspace(cfg.workspace.workspace_id, name="default")
    registry.add_member(
        workspace_id=cfg.workspace.workspace_id,
        principal_id="local-owner",
        role="owner",
    )
    audit = RedactedAuditLog(cfg.operations.audit_log_path) if cfg.operations.enabled else None
    if audit is not None:
        audit.write(
            "service_start",
            workspace_id=cfg.workspace.workspace_id,
            aliases=cfg.aliases.enabled,
            rbac=cfg.rbac.enabled,
        )
    return AppState(
        config=cfg,
        metadata=metadata,
        sources=sources,
        ingest=ingest,
        query=query,
        delete=delete,
        qdrant=qdrant_client,
        memory_dense=memory_dense,
        encoder=resolved_encoder,
        tokens=tokens or LocalTokenStore(),
        job_store=job_store,
        activate=activate,
        alias_book=alias_book,
        workspace_registry=registry,
        audit=audit,
    )


_PUBLIC_PATHS = {
    "/health/live",
    "/health/ready",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/docs/oauth2-redirect",
}


def _require_scope(path: str, method: str) -> TokenScope:
    if method == "DELETE":
        return "ingest"
    if method == "POST":
        if "/documents" in path or "/async-ingestions" in path or "/async-deletions" in path:
            return "ingest"
        if "/indexes/" in path and (
            path.rstrip("/").endswith("/activate") or path.rstrip("/").endswith("/rollback")
        ):
            return "admin"
    if "/answer" in path or "/search" in path:
        return "query"
    return "read_only"


def create_app(
    *,
    config_path: Path | str | None = None,
    state: AppState | None = None,
    use_hashing_embedder: bool = False,
) -> FastAPI:
    if state is None:
        cfg = load_config(config_path) if config_path else Settings().load_baseline()
        state = build_state(config=cfg, use_hashing_embedder=use_hashing_embedder)

    app = FastAPI(
        title="GroundedVN",
        version="0.4.0",
        description="Stage 4 S4-JOBS async ingest + production-shaped local RAG API",
    )
    app.state.gv = state

    origins = list(state.config.api.cors_origins)
    if origins:
        origins = build_cors_allow_list(origins)
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-Id"],
        )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or new_ulid("req")
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    @app.middleware("http")
    async def auth_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        st: AppState = app.state.gv
        path = request.url.path
        if not st.config.auth.required or not st.config.api.auth_required:
            return await call_next(request)
        if path in _PUBLIC_PATHS or path.startswith("/docs") or path.startswith("/redoc"):
            return await call_next(request)
        auth_header = request.headers.get("authorization", "")
        if not auth_header.lower().startswith("bearer "):
            return JSONResponse(
                status_code=401,
                content={"error": {"code": "UNAUTHORIZED", "message": "Bearer token required"}},
            )
        token = auth_header.split(" ", 1)[1].strip()
        workspace_id = st.config.workspace.workspace_id
        parts = path.split("/")
        if "workspaces" in parts:
            idx = parts.index("workspaces")
            if idx + 1 < len(parts):
                workspace_id = parts[idx + 1]
        if st.config.rbac.enabled and workspace_id not in st.workspace_registry.workspaces:
            return JSONResponse(
                status_code=404,
                content={"error": {"code": "NOT_FOUND", "message": "workspace not found"}},
            )
        scope = _require_scope(path, request.method)
        record = st.tokens.verify(
            token,
            required_workspace_id=workspace_id,
            required_scope=scope,
        )
        if record is None:
            record = st.tokens.verify(
                token,
                required_workspace_id=workspace_id,
                required_scope="admin",
            )
        if record is None:
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "FORBIDDEN",
                        "message": "Invalid, expired, or insufficient token",
                    }
                },
            )
        if st.config.rbac.enabled:
            action = route_action(path, request.method)
            principal = record.principal_id or record.label or "token-holder"
            if not st.workspace_registry.has_action(workspace_id, principal, action):
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "FORBIDDEN",
                            "message": f"role lacks permission for {action}",
                        }
                    },
                )
            request.state.principal_id = principal
        request.state.token_workspace = record.workspace_id
        return await call_next(request)

    @app.exception_handler(GroundedVNError)
    async def grounded_error_handler(request: Request, exc: GroundedVNError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", new_ulid("req"))
        status = 404 if isinstance(exc, NotFoundError) else 400
        if isinstance(exc, ValidationError):
            status = 400
        return JSONResponse(
            status_code=status,
            content=ErrorEnvelope(
                error=ErrorBody(
                    code=exc.code.upper(),
                    message=exc.message,
                    request_id=request_id,
                    retryable=False,
                )
            ).model_dump(),
        )

    def get_state() -> AppState:
        return app.state.gv  # type: ignore[no-any-return]

    @app.get("/health/live")
    async def live() -> dict[str, str]:
        return {"status": "alive"}

    @app.get("/health/ready")
    async def ready(st: AppState = Depends(get_state)) -> JSONResponse:
        qdrant_ok = True
        if st.config.dense.enabled:
            qdrant_ok = st.qdrant is not None and st.qdrant.health()
        meta_ok = True
        if hasattr(st.metadata, "engine"):
            try:
                from sqlalchemy import text

                with st.metadata.engine.connect() as conn:
                    conn.execute(text("SELECT 1"))
            except Exception:
                meta_ok = False
        if meta_ok and (qdrant_ok or not st.config.dense.enabled or st.encoder is not None):
            return JSONResponse(
                {
                    "status": "ready",
                    "qdrant": "up" if (st.qdrant and st.qdrant.health()) else "unavailable",
                    "encoder": st.encoder.model_id if st.encoder else None,
                    "metadata_backend": st.config.metadata.backend,
                    "auth_required": st.config.auth.required,
                    "jobs_enabled": st.config.jobs.enabled,
                }
            )
        return JSONResponse({"status": "not_ready"}, status_code=503)

    @app.post("/v1/workspaces/{workspace_id}/async-ingestions", status_code=202)
    async def async_ingest_document(
        workspace_id: str,
        file: UploadFile = File(...),
        language: str = Form("unknown"),
        title: str | None = Form(None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        if not st.config.jobs.enabled or st.job_store is None:
            raise HTTPException(status_code=501, detail="async ingestions are not enabled")
        content = await file.read()
        filename = file.filename or "upload.md"
        try:
            content_path, key = stage_async_upload(
                st.config,
                workspace_id=workspace_id,
                filename=filename,
                content=content,
                language=language,
                title=title,
                idempotency_key=idempotency_key,
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=400,
                detail=ErrorBody(
                    code=exc.code.upper(),
                    message=exc.message,
                    request_id=new_ulid("req"),
                ).model_dump(),
            ) from exc
        worker = JobWorker(st.job_store, worker_id="api-enqueue")
        job, created = worker.enqueue(
            workspace_id=workspace_id,
            idempotency_key=key,
            filename=content_path.name,
            content=content,
            content_path=str(content_path),
        )
        return {
            "job": job.model_dump(mode="json"),
            "created": created,
            "status": "accepted",
        }

    @app.get("/v1/workspaces/{workspace_id}/async-ingestions/{job_id}")
    async def get_async_ingestion(
        workspace_id: str,
        job_id: str,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        if st.job_store is None:
            raise HTTPException(status_code=501, detail="async ingestions are not enabled")
        job = st.job_store.get(job_id)
        if job is None or job.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="async ingestion job not found")
        steps = st.job_store.list_steps(job_id)
        return {
            "job": job.model_dump(mode="json"),
            "steps": [s.model_dump(mode="json") for s in steps],
        }

    @app.post("/v1/workspaces/{workspace_id}/indexes/{index_version}/activate")
    async def activate_index(
        workspace_id: str,
        index_version: str,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id and not st.config.rbac.enabled:
            raise HTTPException(status_code=404, detail="workspace not found")
        if st.activate is None or not st.config.aliases.enabled:
            raise HTTPException(status_code=501, detail="alias activation is not enabled")
        try:
            result = await st.activate.activate(
                workspace_id=workspace_id,
                index_version=index_version,
            )
        except ValidationError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc
        except NotFoundError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        if st.audit is not None:
            st.audit.write(
                "activate_index",
                workspace_id=workspace_id,
                index_version=index_version,
                prior=result.prior_index_version,
            )
        return {
            "workspace_id": result.workspace_id,
            "index_version": result.index_version,
            "prior_index_version": result.prior_index_version,
            "status": "active",
        }

    @app.post("/v1/workspaces/{workspace_id}/indexes/rollback")
    async def rollback_index(
        workspace_id: str,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id and not st.config.rbac.enabled:
            raise HTTPException(status_code=404, detail="workspace not found")
        if st.activate is None or not st.config.aliases.enabled:
            raise HTTPException(status_code=501, detail="alias activation is not enabled")
        try:
            result = await st.activate.rollback(workspace_id=workspace_id)
        except ConflictError as exc:
            raise HTTPException(status_code=409, detail=exc.message) from exc
        if st.audit is not None:
            st.audit.write(
                "rollback_index",
                workspace_id=workspace_id,
                index_version=result.index_version,
            )
        return {
            "workspace_id": result.workspace_id,
            "index_version": result.index_version,
            "prior_index_version": result.prior_index_version,
            "rolled_back": True,
        }

    @app.post("/v1/workspaces/{workspace_id}/async-deletions", status_code=202)
    async def async_delete_revision(
        workspace_id: str,
        revision_id: str = Form(...),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id and not st.config.rbac.enabled:
            raise HTTPException(status_code=404, detail="workspace not found")
        if not st.config.deletion.async_enabled or st.job_store is None:
            raise HTTPException(status_code=501, detail="async deletions are not enabled")
        job, created = enqueue_deletion(
            st.job_store,
            workspace_id=workspace_id,
            revision_id=revision_id,
            idempotency_key=idempotency_key,
        )
        return {"job": job.model_dump(mode="json"), "created": created, "status": "accepted"}

    @app.get("/v1/workspaces/{workspace_id}/async-deletions/{job_id}")
    async def get_async_deletion(
        workspace_id: str,
        job_id: str,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if st.job_store is None:
            raise HTTPException(status_code=501, detail="async deletions are not enabled")
        job = st.job_store.get(job_id)
        if job is None or job.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="async deletion job not found")
        return {
            "job": job.model_dump(mode="json"),
            "steps": [s.model_dump(mode="json") for s in st.job_store.list_steps(job_id)],
        }

    @app.post("/v1/workspaces/{workspace_id}/documents", status_code=201)
    async def upload_document(
        workspace_id: str,
        file: UploadFile = File(...),
        language: str = Form("unknown"),
        title: str | None = Form(None),
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        content = await file.read()
        filename = file.filename or "upload.md"
        content_hash = __import__("hashlib").sha256(content).hexdigest()
        key = idempotency_key or f"{workspace_id}:{content_hash}:{filename}"
        try:
            manifest = await st.ingest.ingest_bytes(
                filename=filename,
                content=content,
                workspace_id=workspace_id,
                language=language,
                title=title,
                idempotency_key=key,
            )
        except ValidationError as exc:
            raise HTTPException(
                status_code=400,
                detail=ErrorBody(
                    code=exc.code.upper(),
                    message=exc.message,
                    request_id=new_ulid("req"),
                ).model_dump(),
            ) from exc
        record = await st.metadata.find_local_ingestion_by_idempotency_key(key)
        return {
            "manifest": manifest.model_dump(mode="json"),
            "ingestion": None if record is None else record.model_dump(mode="json"),
        }

    @app.get("/v1/workspaces/{workspace_id}/ingestions/{record_id}")
    async def get_ingestion(
        workspace_id: str,
        record_id: str,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        from groundedvn.domain.models import LocalIngestionRecord

        with st.metadata._session() as session:
            row = None
            try:
                from groundedvn.adapters.sqlite import IngestionRow

                row = session.get(IngestionRow, record_id)
            except Exception:
                row = None
            if row is None:
                try:
                    from groundedvn.adapters.postgres import PgIngestionRow

                    row = session.get(PgIngestionRow, record_id)
                except Exception:
                    row = None
            if row is None:
                raise HTTPException(status_code=404, detail="ingestion not found")
            record = LocalIngestionRecord.model_validate_json(row.payload_json)
        if record.workspace_id != workspace_id:
            raise HTTPException(status_code=404, detail="ingestion not found")
        return record.model_dump(mode="json")

    @app.delete("/v1/workspaces/{workspace_id}/documents/{document_id}")
    async def delete_document(
        workspace_id: str,
        document_id: str,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        revisions = await st.metadata.list_revisions(workspace_id)
        targets = [r for r in revisions if r.document_id == document_id and r.status != "deleted"]
        if not targets:
            raise HTTPException(status_code=404, detail="document not found")
        verifications = []
        for rev in sorted(targets, key=lambda r: r.created_at, reverse=True):
            verification = await st.delete.delete_revision(
                workspace_id=workspace_id,
                revision_id=rev.revision_id,
            )
            if st.audit is not None:
                st.audit.write(
                    "delete_document",
                    workspace_id=workspace_id,
                    revision_id=rev.revision_id,
                    passed=verification.passed,
                )
            verifications.append(verification.model_dump(mode="json"))
        return {"document_id": document_id, "verifications": verifications}

    @app.post("/v1/workspaces/{workspace_id}/search")
    async def search(
        workspace_id: str,
        body: SearchBody,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        request = SearchRequest(
            query=body.query,
            limit=body.limit,
            include_debug=body.include_debug,
            filters=SearchFilters(
                document_ids=tuple(body.document_ids),
                revision_ids=tuple(body.revision_ids),
                languages=tuple(body.languages),
            ),
        )
        response = await st.query.search(request, workspace_id=workspace_id)
        return response.model_dump(mode="json")

    @app.post("/v1/workspaces/{workspace_id}/answer")
    async def answer(
        workspace_id: str,
        body: AnswerBody,
        st: AppState = Depends(get_state),
    ) -> dict[str, Any]:
        if workspace_id != st.config.workspace.workspace_id:
            raise HTTPException(status_code=404, detail="workspace not found")
        request = QueryRequest(
            query=body.query,
            limit=body.limit,
            max_evidence=body.max_evidence,
            answer_language=body.answer_language,
            include_debug=body.include_debug,
            filters=SearchFilters(
                document_ids=tuple(body.document_ids),
                revision_ids=tuple(body.revision_ids),
                languages=tuple(body.languages),
            ),
        )
        response = await st.query.answer(request, workspace_id=workspace_id)
        result = response.model_dump(mode="json")
        if body.provider_consent:
            result["remote_fields_leaving_machine"] = [
                "prompt (derived from query + evidence snippets)",
            ]
            result["remote_note"] = (
                "Remote generation requires config allow_remote + pricing ack; "
                "extractive path remains default."
            )
        return result

    return app
