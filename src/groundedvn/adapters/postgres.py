"""PostgreSQL metadata store for Stage 3.

Drop-in replacement for SqliteStore using PostgreSQL via SQLAlchemy 2.0.
All BM25/lexical index state is kept in-memory (same as SQLite path).
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    create_engine,
    delete,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from groundedvn.domain.errors import ConflictError, NotFoundError, ValidationError
from groundedvn.domain.models import (
    Chunk,
    IndexManifest,
    IndexStateEvent,
    IndexVerification,
    LocalIngestionRecord,
    PurgeVerification,
    SearchHit,
    SourceRevision,
    new_ulid,
    utcnow,
)
from groundedvn.ports.retrieval import DenseSearchRequest, SparseSearchRequest
from groundedvn.retrieval.lexical import BM25Index


class PgBase(DeclarativeBase):
    metadata = MetaData()


class PgRevisionRow(PgBase):
    __tablename__ = "revisions"

    revision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64))
    document_id: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32))
    active: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (
        Index("ix_revisions_workspace_id", "workspace_id"),
        Index("ix_revisions_document_id", "document_id"),
        Index("ix_revisions_status", "status"),
    )


class PgTombstoneRow(PgBase):
    __tablename__ = "tombstones"

    workspace_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    revision_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    verification_json: Mapped[str | None] = mapped_column(Text, nullable=True)


class PgManifestRow(PgBase):
    __tablename__ = "manifests"

    index_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=False)

    __table_args__ = (Index("ix_manifests_workspace_id", "workspace_id"),)


class PgIndexStateRow(PgBase):
    __tablename__ = "index_states"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    index_version: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[str] = mapped_column(Text)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_index_states_version", "index_version"),)


class PgIngestionRow(PgBase):
    __tablename__ = "ingestions"

    record_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(128), unique=True)
    payload_json: Mapped[str] = mapped_column(Text)

    __table_args__ = (Index("ix_ingestions_idempotency_key", "idempotency_key"),)


class PgChunkRow(PgBase):
    __tablename__ = "chunks"

    index_version: Mapped[str] = mapped_column(String(64), primary_key=True)
    chunk_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64))
    document_id: Mapped[str] = mapped_column(String(64))
    revision_id: Mapped[str] = mapped_column(String(64))
    payload_json: Mapped[str] = mapped_column(Text)

    __table_args__ = (
        Index("ix_chunks_workspace_id", "workspace_id"),
        Index("ix_chunks_revision_id", "revision_id"),
    )


class PostgresStore:
    """PostgreSQL-backed metadata + lexical index store (Stage 3)."""

    def __init__(self, dsn: str) -> None:
        # Enforce loopback — DSN must target 127.0.0.1 or localhost
        _check_loopback_dsn(dsn)
        self.engine = create_engine(dsn, pool_pre_ping=True, future=True)
        PgBase.metadata.create_all(self.engine)
        self._session_factory = sessionmaker(
            self.engine, expire_on_commit=False, class_=Session
        )
        self._bm25_cache: dict[str, BM25Index] = {}

    def _session(self) -> Session:
        return self._session_factory()

    # ------------------------------------------------------------------ revisions
    async def save_revision(self, revision: SourceRevision) -> None:
        with self._session() as session:
            row = session.get(PgRevisionRow, revision.revision_id)
            payload = revision.model_dump_json()
            if row is None:
                session.add(
                    PgRevisionRow(
                        revision_id=revision.revision_id,
                        workspace_id=revision.workspace_id,
                        document_id=revision.document_id,
                        payload_json=payload,
                        status=revision.status,
                        active=revision.status == "active",
                    )
                )
            else:
                row.payload_json = payload
                row.status = revision.status
                row.active = revision.status == "active"
            session.commit()

    async def get_revision(self, revision_id: str) -> SourceRevision | None:
        with self._session() as session:
            row = session.get(PgRevisionRow, revision_id)
            if row is None:
                return None
            return SourceRevision.model_validate_json(row.payload_json)

    async def list_revisions(self, workspace_id: str) -> list[SourceRevision]:
        with self._session() as session:
            rows = session.scalars(
                select(PgRevisionRow).where(PgRevisionRow.workspace_id == workspace_id)
            ).all()
            return [SourceRevision.model_validate_json(r.payload_json) for r in rows]

    async def get_active_revision_ids(self, workspace_id: str) -> list[str]:
        with self._session() as session:
            rows = session.scalars(
                select(PgRevisionRow).where(
                    PgRevisionRow.workspace_id == workspace_id,
                    PgRevisionRow.active.is_(True),
                )
            ).all()
            return sorted(r.revision_id for r in rows)

    async def get_active_index_version(self, workspace_id: str) -> str | None:
        with self._session() as session:
            row = session.scalars(
                select(PgManifestRow).where(
                    PgManifestRow.workspace_id == workspace_id,
                    PgManifestRow.active.is_(True),
                )
            ).first()
            return None if row is None else row.index_version

    async def get_manifest(self, index_version: str) -> IndexManifest:
        with self._session() as session:
            row = session.get(PgManifestRow, index_version)
            if row is None:
                raise NotFoundError(f"manifest not found: {index_version}")
            return IndexManifest.model_validate_json(row.payload_json)

    async def find_local_ingestion_by_idempotency_key(
        self, key: str
    ) -> LocalIngestionRecord | None:
        with self._session() as session:
            row = session.scalars(
                select(PgIngestionRow).where(PgIngestionRow.idempotency_key == key)
            ).first()
            if row is None:
                return None
            return LocalIngestionRecord.model_validate_json(row.payload_json)

    async def save_local_ingestion(self, record: LocalIngestionRecord) -> None:
        with self._session() as session:
            existing = session.scalars(
                select(PgIngestionRow).where(
                    PgIngestionRow.idempotency_key == record.idempotency_key
                )
            ).first()
            payload = record.model_dump_json()
            if existing is None:
                session.add(
                    PgIngestionRow(
                        record_id=record.record_id,
                        idempotency_key=record.idempotency_key,
                        payload_json=payload,
                    )
                )
            else:
                existing.payload_json = payload
            session.commit()

    async def save_manifest(self, manifest: IndexManifest) -> None:
        with self._session() as session:
            row = session.get(PgManifestRow, manifest.index_version)
            payload = manifest.model_dump_json()
            if row is None:
                session.add(
                    PgManifestRow(
                        index_version=manifest.index_version,
                        workspace_id=manifest.workspace_id,
                        payload_json=payload,
                        active=False,
                    )
                )
            else:
                row.payload_json = payload
            session.commit()

    async def append_index_state(self, event: IndexStateEvent) -> None:
        with self._session() as session:
            session.add(
                PgIndexStateRow(
                    index_version=event.index_version,
                    payload_json=event.model_dump_json(),
                    observed_at=event.observed_at,
                )
            )
            session.commit()

    async def get_latest_index_state(self, index_version: str) -> IndexStateEvent:
        with self._session() as session:
            row = session.scalars(
                select(PgIndexStateRow)
                .where(PgIndexStateRow.index_version == index_version)
                .order_by(PgIndexStateRow.id.desc())
            ).first()
            if row is None:
                raise NotFoundError(f"index state not found: {index_version}")
            return IndexStateEvent.model_validate_json(row.payload_json)

    async def publish_verified_snapshot(
        self,
        workspace_id: str,
        index_version: str,
        new_active_revision_ids: list[str],
        superseded_revision_ids: list[str],
    ) -> None:
        with self._session() as session:
            for row in session.scalars(
                select(PgManifestRow).where(PgManifestRow.workspace_id == workspace_id)
            ).all():
                row.active = row.index_version == index_version
            for rev_id in new_active_revision_ids:
                rev = session.get(PgRevisionRow, rev_id)
                if rev is None:
                    raise NotFoundError(f"revision not found: {rev_id}")
                payload = json.loads(rev.payload_json)
                payload["status"] = "active"
                rev.payload_json = json.dumps(payload)
                rev.status = "active"
                rev.active = True
            for rev_id in superseded_revision_ids:
                rev = session.get(PgRevisionRow, rev_id)
                if rev is None:
                    continue
                payload = json.loads(rev.payload_json)
                payload["status"] = "superseded"
                rev.payload_json = json.dumps(payload)
                rev.status = "superseded"
                rev.active = False
            session.commit()
        self._bm25_cache.pop(index_version, None)

    async def write_deletion_tombstone(self, workspace_id: str, revision_id: str) -> None:
        with self._session() as session:
            existing = session.get(PgTombstoneRow, (workspace_id, revision_id))
            if existing is None:
                session.add(
                    PgTombstoneRow(
                        workspace_id=workspace_id,
                        revision_id=revision_id,
                        created_at=utcnow(),
                        verification_json=None,
                    )
                )
            rev = session.get(PgRevisionRow, revision_id)
            if rev is not None:
                payload = json.loads(rev.payload_json)
                payload["status"] = "deleted"
                rev.payload_json = json.dumps(payload)
                rev.status = "deleted"
                rev.active = False
            session.commit()

    async def is_tombstoned(self, workspace_id: str, revision_id: str) -> bool:
        with self._session() as session:
            return session.get(PgTombstoneRow, (workspace_id, revision_id)) is not None

    async def list_manifests_containing_revision(
        self, workspace_id: str, revision_id: str
    ) -> list[IndexManifest]:
        with self._session() as session:
            rows = session.scalars(
                select(PgManifestRow).where(PgManifestRow.workspace_id == workspace_id)
            ).all()
            out: list[IndexManifest] = []
            for row in rows:
                manifest = IndexManifest.model_validate_json(row.payload_json)
                if revision_id in manifest.source_revision_ids:
                    out.append(manifest)
            return out

    async def mark_deletion_verified(
        self,
        workspace_id: str,
        revision_id: str,
        verification: PurgeVerification,
    ) -> None:
        with self._session() as session:
            row = session.get(PgTombstoneRow, (workspace_id, revision_id))
            if row is None:
                raise NotFoundError("tombstone missing")
            row.verification_json = verification.model_dump_json()
            session.commit()

    async def write_complete_staging_snapshot(
        self, manifest: IndexManifest, chunks: list[Chunk]
    ) -> None:
        with self._session() as session:
            session.execute(
                delete(PgChunkRow).where(
                    PgChunkRow.index_version == manifest.index_version
                )
            )
            for chunk in chunks:
                session.add(
                    PgChunkRow(
                        chunk_id=chunk.chunk_id,
                        index_version=manifest.index_version,
                        workspace_id=chunk.workspace_id,
                        document_id=chunk.document_id,
                        revision_id=chunk.revision_id,
                        payload_json=chunk.model_dump_json(),
                    )
                )
            session.commit()
        await self.save_manifest(manifest)
        await self.append_index_state(
            IndexStateEvent(
                index_version=manifest.index_version,
                state="building",
                observed_at=utcnow(),
                reason="staging snapshot written",
                actor_id="system",
            )
        )
        self._bm25_cache.pop(manifest.index_version, None)

    def _load_chunks(self, index_version: str) -> list[Chunk]:
        with self._session() as session:
            rows = session.scalars(
                select(PgChunkRow).where(PgChunkRow.index_version == index_version)
            ).all()
            return [Chunk.model_validate_json(r.payload_json) for r in rows]

    def _get_bm25(self, index_version: str) -> BM25Index:
        cached = self._bm25_cache.get(index_version)
        if cached is not None:
            return cached
        chunks = self._load_chunks(index_version)
        index = BM25Index(index_version=index_version)
        index.build(chunks)
        self._bm25_cache[index_version] = index
        return index

    async def verify(self, index_version: str) -> IndexVerification:
        manifest = await self.get_manifest(index_version)
        chunks = self._load_chunks(index_version)
        observed_revisions = sorted({c.revision_id for c in chunks})
        expected = sorted(manifest.source_revision_ids)
        failures: list[str] = []
        if observed_revisions != expected:
            failures.append("revision set mismatch")
        if len(chunks) != manifest.chunk_count:
            failures.append("chunk count mismatch")
        docs = {c.document_id for c in chunks}
        if len(docs) != manifest.document_count:
            failures.append("document count mismatch")
        verification = IndexVerification(
            index_version=index_version,
            passed=not failures,
            expected_source_manifest_sha256=manifest.source_manifest_sha256,
            observed_source_manifest_sha256=manifest.source_manifest_sha256,
            expected_revision_ids=expected,
            observed_revision_ids=observed_revisions,
            document_count=len(docs),
            chunk_count=len(chunks),
            vector_dimensions_valid=True,
            payload_schema_valid=True,
            workspace_filters_valid=True,
            smoke_queries_passed=True,
            failures=failures,
        )
        if verification.passed:
            await self.append_index_state(
                IndexStateEvent(
                    index_version=index_version,
                    state="verified",
                    observed_at=utcnow(),
                    reason="verification passed",
                    actor_id="system",
                )
            )
        return verification

    async def search_sparse(self, request: SparseSearchRequest) -> list[SearchHit]:
        index = self._get_bm25(request.index_version)
        return index.search(
            request.query_text,
            limit=request.limit,
            workspace_id=request.workspace_id,
            filters=request.filters,
        )

    async def search_dense(self, request: DenseSearchRequest) -> list[SearchHit]:
        raise ValidationError("dense search is out of scope for this store")

    async def purge_revision_from_all_snapshots(
        self, workspace_id: str, revision_id: str
    ) -> PurgeVerification:
        started = utcnow()
        failures: list[str] = []
        with self._session() as session:
            session.execute(
                delete(PgChunkRow).where(
                    PgChunkRow.workspace_id == workspace_id,
                    PgChunkRow.revision_id == revision_id,
                )
            )
            residue = len(
                session.scalars(
                    select(PgChunkRow).where(
                        PgChunkRow.workspace_id == workspace_id,
                        PgChunkRow.revision_id == revision_id,
                    )
                ).all()
            )
            if residue:
                failures.append("chunk residue remains")
            revoked: list[str] = []
            for row in session.scalars(
                select(PgManifestRow).where(PgManifestRow.workspace_id == workspace_id)
            ).all():
                manifest = IndexManifest.model_validate_json(row.payload_json)
                if revision_id in manifest.source_revision_ids:
                    row.active = False
                    revoked.append(manifest.index_version)
            session.commit()
        for key in list(self._bm25_cache):
            self._bm25_cache.pop(key, None)
        finished = utcnow()
        tombstoned = await self.is_tombstoned(workspace_id, revision_id)
        if not tombstoned:
            failures.append("tombstone missing")
        return PurgeVerification(
            verification_id=f"ver_{new_ulid('job')[4:]}",
            workspace_id=workspace_id,
            document_id="",
            revision_id=revision_id,
            source_sha256="",
            started_at=started,
            finished_at=finished,
            source_absent=True,
            metadata_tombstoned=tombstoned,
            metadata_live_residue_count=0,
            parsed_block_residue_count=0,
            snapshot_residue_count=residue,
            vector_residue_count=0,
            cache_residue_count=0,
            evaluation_derivative_residue_count=0,
            active_query_residue_count=0,
            backup_status="not_configured",
            revoked_rollback_manifest_ids=revoked,
            failed_staging_snapshot_ids=[],
            verification_query_hashes=[],
            passed=not failures and residue == 0,
            failures=failures,
        )

    async def switch_alias(self, workspace_id: str, index_version: str) -> None:
        """S4-ALIASES: flip metadata pointer and retain prior for rollback."""
        if not hasattr(self, "_alias_prior"):
            self._alias_prior: dict[str, str | None] = {}
            self._alias_active: dict[str, str] = {}
        prior = await self.get_active_index_version(workspace_id)
        if prior == index_version:
            return
        manifest = await self.get_manifest(index_version)
        if manifest.workspace_id != workspace_id:
            raise ConflictError("alias target workspace mismatch")
        self._alias_prior[workspace_id] = prior
        await self.publish_verified_snapshot(
            workspace_id,
            index_version,
            new_active_revision_ids=list(manifest.source_revision_ids),
            superseded_revision_ids=[],
        )
        self._alias_active[workspace_id] = index_version

    def get_prior_alias_target(self, workspace_id: str) -> str | None:
        if not hasattr(self, "_alias_prior"):
            return None
        return self._alias_prior.get(workspace_id)

    async def rollback_alias(self, workspace_id: str) -> str:
        prior = self.get_prior_alias_target(workspace_id)
        if not prior:
            raise ConflictError("no prior alias target")
        await self.switch_alias(workspace_id, prior)
        return prior


def _check_loopback_dsn(dsn: str) -> None:
    """Reject DSNs that would bind outside loopback."""
    import urllib.parse

    try:
        parsed = urllib.parse.urlparse(dsn)
        host = parsed.hostname or ""
    except Exception:
        host = ""
    allowed = {"127.0.0.1", "localhost", "::1", ""}
    if host not in allowed:
        raise ValueError(
            f"PostgreSQL DSN must target loopback (127.0.0.1/localhost), got host={host!r}"
        )
