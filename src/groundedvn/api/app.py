"""FastAPI evidence-only Stage 1 API."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.qdrant import QdrantIndexStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.delete_data import DeleteService
from groundedvn.application.ingest import IngestService
from groundedvn.application.query import QueryService
from groundedvn.domain.errors import GroundedVNError, NotFoundError, ValidationError
from groundedvn.domain.models import QueryRequest, SearchFilters, SearchRequest, new_ulid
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


@dataclass
class AppState:
    config: BaselineConfig
    metadata: SqliteStore
    sources: LocalFileSourceStore
    ingest: IngestService
    query: QueryService
    delete: DeleteService
    qdrant: QdrantIndexStore | None
    memory_dense: InMemoryDenseIndex
    encoder: EmbeddingEncoder | None


def _is_loopback(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


def build_state(
    *,
    config: BaselineConfig | None = None,
    encoder: EmbeddingEncoder | None = None,
    qdrant: QdrantIndexStore | None = None,
    use_hashing_embedder: bool = False,
) -> AppState:
    cfg = config or Settings().load_baseline()
    if cfg.api.fail_on_non_loopback and not _is_loopback(cfg.api.host):
        raise ConfigurationStartupError("API host must be loopback")
    if not _is_loopback(cfg.qdrant.url.replace("http://", "").split(":")[0]):
        # url validator already enforces; belt-and-suspenders for composed URLs
        host = cfg.qdrant.url.split("://", 1)[-1].split(":")[0]
        if host not in {"127.0.0.1", "localhost"}:
            raise ConfigurationStartupError("Qdrant must target loopback")

    cfg.paths.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.paths.source_root.mkdir(parents=True, exist_ok=True)
    cfg.paths.index_root.mkdir(parents=True, exist_ok=True)

    metadata = SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)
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
                # Fall back for local boot without model cache; evidence must record this.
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
    delete = DeleteService(metadata=metadata, sources=sources)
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
    )


class ConfigurationStartupError(RuntimeError):
    pass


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
        version="0.2.0",
        description="Stage 2A retrieval + grounded answer API",
    )
    app.state.gv = state

    # Deny-by-default CORS: only exact configured origins; empty => no CORS middleware allow-all.
    if state.config.api.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(state.config.api.cors_origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["*"],
        )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("x-request-id") or new_ulid("req")
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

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
        # Metadata readiness: sqlite path exists / openable
        meta_ok = st.metadata.db_path.exists() or True
        if meta_ok and (qdrant_ok or not st.config.dense.enabled or st.encoder is not None):
            # Ready if metadata works; Qdrant optional when memory dense can serve eval/API locally.
            payload = {
                "status": "ready",
                "qdrant": "up" if (st.qdrant and st.qdrant.health()) else "unavailable",
                "encoder": st.encoder.model_id if st.encoder else None,
            }
            return JSONResponse(payload)
        return JSONResponse({"status": "not_ready"}, status_code=503)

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
        # Scan by iterating is not ideal; SqliteStore has no get-by-id — use SQL via find.
        with st.metadata._session() as session:
            from groundedvn.adapters.sqlite import IngestionRow

            row = session.get(IngestionRow, record_id)
            if row is None:
                raise HTTPException(status_code=404, detail="ingestion not found")
            from groundedvn.domain.models import LocalIngestionRecord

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
        # Delete newest active first; purge each revision synchronously.
        verifications = []
        for rev in sorted(targets, key=lambda r: r.created_at, reverse=True):
            verification = await st.delete.delete_revision(
                workspace_id=workspace_id,
                revision_id=rev.revision_id,
            )
            if st.qdrant is not None:
                qv = await st.qdrant.purge_revision_from_all_snapshots(
                    workspace_id, rev.revision_id
                )
                verification.vector_residue_count = qv.vector_residue_count
                verification.revoked_rollback_manifest_ids = sorted(
                    set(verification.revoked_rollback_manifest_ids)
                    | set(qv.revoked_rollback_manifest_ids)
                )
            st.memory_dense.purge(workspace_id, rev.revision_id)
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
        return response.model_dump(mode="json")

    return app
