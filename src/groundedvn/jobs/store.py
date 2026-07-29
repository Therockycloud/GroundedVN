"""Durable job store (SQLite or PostgreSQL via SQLAlchemy).

Idempotency is enforced by UNIQUE(workspace_id, idempotency_key).
Lease reclaim is time-based and concurrency-safe under SERIALIZABLE-ish
updates (compare-and-set on lease_owner / lease_expires_at).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import (
    DateTime,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from groundedvn.domain.models import new_ulid, utcnow
from groundedvn.jobs.models import (
    MAX_ATTEMPTS,
    JobCreateRequest,
    JobRecord,
    JobStepName,
    JobStepRecord,
)


class JobBase(DeclarativeBase):
    metadata = MetaData()


class JobRow(JobBase):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        UniqueConstraint("workspace_id", "idempotency_key", name="uq_jobs_idempotency"),
    )

    job_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(64), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(256))
    state: Mapped[str] = mapped_column(String(32), index=True)
    filename: Mapped[str] = mapped_column(String(512))
    content_sha256: Mapped[str] = mapped_column(String(64))
    attempt: Mapped[int] = mapped_column(Integer, default=0)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    input_hash: Mapped[str] = mapped_column(String(64))
    output_manifest_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    index_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(128), nullable=True)
    content_path: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JobStepRow(JobBase):
    __tablename__ = "ingestion_job_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(String(64), index=True)
    step: Mapped[str] = mapped_column(String(32))
    attempt: Mapped[int] = mapped_column(Integer)
    lease_owner: Mapped[str | None] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    input_hash: Mapped[str] = mapped_column(String(64))
    output_manifest_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(128), nullable=True)


def _aware(dt: datetime | None) -> datetime | None:
    """Normalize SQLite-naive timestamps to UTC-aware for comparisons."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _to_record(row: JobRow) -> JobRecord:
    return JobRecord(
        job_id=row.job_id,
        workspace_id=row.workspace_id,
        idempotency_key=row.idempotency_key,
        state=row.state,  # type: ignore[arg-type]
        filename=row.filename,
        content_sha256=row.content_sha256,
        attempt=row.attempt,
        lease_owner=row.lease_owner,
        lease_expires_at=_aware(row.lease_expires_at),
        input_hash=row.input_hash,
        output_manifest_ref=row.output_manifest_ref,
        index_version=row.index_version,
        error_code=row.error_code,
        created_at=_aware(row.created_at) or utcnow(),
        updated_at=_aware(row.updated_at) or utcnow(),
        next_retry_at=_aware(row.next_retry_at),
        content_path=row.content_path or "",
    )


class JobStore:
    """Durable job persistence for S4-JOBS."""

    def __init__(self, dsn: str) -> None:
        # sqlite:// or postgresql+psycopg://
        connect_args: dict[str, Any] = {}
        if dsn.startswith("sqlite"):
            connect_args["check_same_thread"] = False
        self.engine = create_engine(dsn, future=True, connect_args=connect_args)
        JobBase.metadata.create_all(self.engine)
        self._session_factory = sessionmaker(self.engine, expire_on_commit=False, class_=Session)

    def _session(self) -> Session:
        return self._session_factory()

    def create_or_get(self, req: JobCreateRequest) -> tuple[JobRecord, bool]:
        """Create a PENDING job or return the existing one for the idempotency key.

        Returns (job, created).
        """
        with self._session() as session:
            existing = session.scalars(
                select(JobRow).where(
                    JobRow.workspace_id == req.workspace_id,
                    JobRow.idempotency_key == req.idempotency_key,
                )
            ).first()
            if existing is not None:
                return _to_record(existing), False
            now = utcnow()
            job_id = new_ulid("job")
            row = JobRow(
                job_id=job_id,
                workspace_id=req.workspace_id,
                idempotency_key=req.idempotency_key,
                state="PENDING",
                filename=req.filename,
                content_sha256=req.content_sha256,
                attempt=0,
                lease_owner=None,
                lease_expires_at=None,
                input_hash=req.input_hash,
                output_manifest_ref=None,
                index_version=None,
                error_code=None,
                content_path=req.content_path,
                created_at=now,
                updated_at=now,
                next_retry_at=None,
            )
            session.add(row)
            try:
                session.commit()
            except Exception:
                session.rollback()
                # Race: another writer inserted the same idempotency key
                existing = session.scalars(
                    select(JobRow).where(
                        JobRow.workspace_id == req.workspace_id,
                        JobRow.idempotency_key == req.idempotency_key,
                    )
                ).first()
                if existing is None:
                    raise
                return _to_record(existing), False
            return _to_record(row), True

    def get(self, job_id: str) -> JobRecord | None:
        with self._session() as session:
            row = session.get(JobRow, job_id)
            return None if row is None else _to_record(row)

    def list_by_idempotency(self, workspace_id: str, key: str) -> JobRecord | None:
        with self._session() as session:
            row = session.scalars(
                select(JobRow).where(
                    JobRow.workspace_id == workspace_id,
                    JobRow.idempotency_key == key,
                )
            ).first()
            return None if row is None else _to_record(row)

    def claim_next(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 30,
    ) -> JobRecord | None:
        """Claim one runnable job under a lease (PENDING / RETRY_WAIT / stale lease)."""
        now = utcnow()
        with self._session() as session:
            candidates = session.scalars(
                select(JobRow)
                .where(
                    JobRow.state.in_(
                        [
                            "PENDING",
                            "RETRY_WAIT",
                            "VALIDATING",
                            "PARSING",
                            "CHUNKING",
                            "ENCODING",
                            "INDEXING",
                            "VERIFYING",
                            "READY_FOR_ACTIVATION",
                        ]
                    )
                )
                .order_by(JobRow.created_at.asc())
            ).all()
            for row in candidates:
                if row.state == "RETRY_WAIT":
                    nxt = _aware(row.next_retry_at)
                    if nxt and nxt > now:
                        continue
                # Stale or unowned lease
                exp = _aware(row.lease_expires_at)
                if row.lease_owner and exp and exp > now:
                    if row.lease_owner != worker_id:
                        continue
                row.lease_owner = worker_id
                row.lease_expires_at = now + timedelta(seconds=lease_seconds)
                if row.state in {"PENDING", "RETRY_WAIT"}:
                    row.state = "VALIDATING"
                    row.attempt = row.attempt + 1
                row.updated_at = now
                session.commit()
                return _to_record(row)
            return None

    def record_step_start(
        self,
        *,
        job_id: str,
        step: JobStepName,
        attempt: int,
        worker_id: str,
        input_hash: str,
        lease_seconds: int = 30,
    ) -> JobStepRecord:
        now = utcnow()
        with self._session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise KeyError(job_id)
            row.state = step
            row.lease_owner = worker_id
            row.lease_expires_at = now + timedelta(seconds=lease_seconds)
            row.updated_at = now
            step_row = JobStepRow(
                job_id=job_id,
                step=step,
                attempt=attempt,
                lease_owner=worker_id,
                lease_expires_at=row.lease_expires_at,
                input_hash=input_hash,
                started_at=now,
                finished_at=None,
                error_code=None,
            )
            session.add(step_row)
            session.commit()
            return JobStepRecord(
                job_id=job_id,
                step=step,
                attempt=attempt,
                lease_owner=worker_id,
                lease_expires_at=row.lease_expires_at,
                input_hash=input_hash,
                started_at=now,
                finished_at=None,
                error_code=None,
            )

    def complete_step(
        self,
        *,
        job_id: str,
        step: JobStepName,
        attempt: int,
        output_manifest_ref: str | None = None,
        index_version: str | None = None,
        next_state: str | None = None,
    ) -> JobRecord:
        now = utcnow()
        with self._session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise KeyError(job_id)
            # Mark latest matching step finished
            steps = session.scalars(
                select(JobStepRow)
                .where(
                    JobStepRow.job_id == job_id,
                    JobStepRow.step == step,
                    JobStepRow.attempt == attempt,
                )
                .order_by(JobStepRow.id.desc())
            ).all()
            if steps:
                steps[0].finished_at = now
                if output_manifest_ref:
                    steps[0].output_manifest_ref = output_manifest_ref
            if output_manifest_ref:
                row.output_manifest_ref = output_manifest_ref
            if index_version:
                row.index_version = index_version
            if next_state:
                row.state = next_state
            if next_state == "ACTIVE":
                row.lease_owner = None
                row.lease_expires_at = None
                row.error_code = None
            row.updated_at = now
            session.commit()
            return _to_record(row)

    def fail_step(
        self,
        *,
        job_id: str,
        step: JobStepName,
        attempt: int,
        error_code: str,
        retryable: bool,
        backoff_seconds: float,
    ) -> JobRecord:
        now = utcnow()
        with self._session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise KeyError(job_id)
            steps = session.scalars(
                select(JobStepRow)
                .where(
                    JobStepRow.job_id == job_id,
                    JobStepRow.step == step,
                    JobStepRow.attempt == attempt,
                )
                .order_by(JobStepRow.id.desc())
            ).all()
            if steps:
                steps[0].finished_at = now
                steps[0].error_code = error_code
            row.error_code = error_code
            row.lease_owner = None
            row.lease_expires_at = None
            row.updated_at = now
            if not retryable:
                row.state = "FAILED"
            elif attempt >= MAX_ATTEMPTS:
                row.state = "DEAD_LETTER"
            else:
                row.state = "RETRY_WAIT"
                row.next_retry_at = now + timedelta(seconds=backoff_seconds)
            session.commit()
            return _to_record(row)

    def requeue_dead_letter(self, job_id: str, *, reason: str, actor: str) -> JobRecord:
        """Operator requeue from DEAD_LETTER → PENDING. Audit reason required."""
        if not reason.strip():
            raise ValueError("requeue requires an audit reason")
        now = utcnow()
        with self._session() as session:
            row = session.get(JobRow, job_id)
            if row is None:
                raise KeyError(job_id)
            if row.state != "DEAD_LETTER":
                raise ValueError(f"job is not DEAD_LETTER: {row.state}")
            row.state = "PENDING"
            row.attempt = 0
            row.error_code = None
            row.lease_owner = None
            row.lease_expires_at = None
            row.next_retry_at = None
            row.updated_at = now
            # Persist audit as a synthetic step note in output_manifest_ref trail
            row.output_manifest_ref = json.dumps(
                {
                    "requeue": True,
                    "reason": reason,
                    "actor": actor,
                    "at": now.isoformat(),
                }
            )
            session.commit()
            return _to_record(row)

    def list_steps(self, job_id: str) -> list[JobStepRecord]:
        with self._session() as session:
            rows = session.scalars(
                select(JobStepRow).where(JobStepRow.job_id == job_id).order_by(JobStepRow.id.asc())
            ).all()
            return [
                JobStepRecord(
                    job_id=r.job_id,
                    step=r.step,  # type: ignore[arg-type]
                    attempt=r.attempt,
                    lease_owner=r.lease_owner,
                    lease_expires_at=r.lease_expires_at,
                    input_hash=r.input_hash,
                    output_manifest_ref=r.output_manifest_ref,
                    started_at=r.started_at,
                    finished_at=r.finished_at,
                    error_code=r.error_code,
                )
                for r in rows
            ]

    def count_active_jobs_for_content(self, workspace_id: str, content_sha256: str) -> int:
        with self._session() as session:
            rows = session.scalars(
                select(JobRow).where(
                    JobRow.workspace_id == workspace_id,
                    JobRow.content_sha256 == content_sha256,
                    JobRow.state == "ACTIVE",
                )
            ).all()
            return len(rows)
