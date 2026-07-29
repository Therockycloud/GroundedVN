"""S4-JOBS recovery tests: idempotency, crash reclaim, dead letter."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from groundedvn.jobs.recovery import worker_crash_drill
from groundedvn.jobs.store import JobStore
from groundedvn.jobs.worker import IngestExecutor, JobWorker, WorkerCrash
from groundedvn.jobs.models import MAX_ATTEMPTS


WS = "wsp_01JGVN0BASE000000000000001"


@pytest.fixture()
def store(tmp_path: Path) -> JobStore:
    return JobStore(f"sqlite:///{tmp_path / 'jobs.sqlite3'}")


@pytest.fixture()
def content_file(tmp_path: Path) -> tuple[Path, bytes]:
    data = b"Yellow key lockout for nebula arm maintenance.\n"
    path = tmp_path / "doc.txt"
    path.write_bytes(data)
    return path, data


def test_concurrent_duplicate_ingest_one_logical_result(
    store: JobStore, content_file: tuple[Path, bytes]
) -> None:
    path, data = content_file
    worker = JobWorker(store, worker_id="w1", lease_seconds=30)

    def enqueue_once() -> str:
        job, _ = worker.enqueue(
            workspace_id=WS,
            idempotency_key="idem-shared",
            filename="doc.txt",
            content=data,
            content_path=str(path),
        )
        return job.job_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        ids = list(pool.map(lambda _: enqueue_once(), range(16)))

    assert len(set(ids)) == 1
    job = store.list_by_idempotency(WS, "idem-shared")
    assert job is not None
    # Process to ACTIVE once
    final = None
    for _ in range(5):
        final = worker.process_one()
        if final and final.state == "ACTIVE":
            break
    assert final is not None
    assert final.state == "ACTIVE"
    assert store.count_active_jobs_for_content(WS, job.content_sha256) == 1


def test_worker_crash_reclaim_no_duplicate_activation(
    store: JobStore, content_file: tuple[Path, bytes]
) -> None:
    path, data = content_file
    result = worker_crash_drill(
        store,
        workspace_id=WS,
        content_path=str(path),
        content=data,
        idempotency_key="crash-drill-1",
        crash_before="VERIFYING",
    )
    assert result["crashed"] is True
    assert result["final_state"] == "ACTIVE"
    assert result["total_activations"] == 1
    assert result["active_jobs_for_content"] == 1
    assert len(set(result["index_versions"])) == 1


def test_retry_then_dead_letter(store: JobStore, content_file: tuple[Path, bytes]) -> None:
    path, data = content_file
    executor = IngestExecutor(fail_steps={"INDEXING"})
    worker = JobWorker(store, worker_id="w-dlq", executor=executor, lease_seconds=30)
    job, created = worker.enqueue(
        workspace_id=WS,
        idempotency_key="dlq-1",
        filename="doc.txt",
        content=data,
        content_path=str(path),
    )
    assert created
    final = None
    for _ in range(MAX_ATTEMPTS + 3):
        final = worker.process_one()
        assert final is not None
        if final.state == "DEAD_LETTER":
            break
        if final.state == "RETRY_WAIT":
            # Force immediate retry
            with store._session() as session:
                from groundedvn.jobs.store import JobRow

                row = session.get(JobRow, job.job_id)
                assert row is not None
                from groundedvn.domain.models import utcnow

                row.next_retry_at = utcnow()
                session.commit()
    assert final is not None
    assert final.state == "DEAD_LETTER"
    assert final.attempt >= MAX_ATTEMPTS
    # Previous active index untouched: zero ACTIVE for this content
    assert store.count_active_jobs_for_content(WS, job.content_sha256) == 0


def test_validation_failure_is_non_retryable(
    store: JobStore, tmp_path: Path
) -> None:
    missing = tmp_path / "missing.txt"
    worker = JobWorker(store, worker_id="w-val", lease_seconds=30)
    job, _ = worker.enqueue(
        workspace_id=WS,
        idempotency_key="val-1",
        filename="missing.txt",
        content=b"x",
        content_path=str(missing),
    )
    final = worker.process_one()
    assert final is not None
    assert final.state == "FAILED"
    assert final.error_code == "validation_missing_content"
    assert final.attempt == 1


def test_operator_requeue_dead_letter(store: JobStore, content_file: tuple[Path, bytes]) -> None:
    path, data = content_file
    executor = IngestExecutor(fail_steps={"INDEXING"})
    worker = JobWorker(store, worker_id="w-rq", executor=executor, lease_seconds=30)
    job, _ = worker.enqueue(
        workspace_id=WS,
        idempotency_key="rq-1",
        filename="doc.txt",
        content=data,
        content_path=str(path),
    )
    for _ in range(MAX_ATTEMPTS + 2):
        final = worker.process_one()
        if final and final.state == "DEAD_LETTER":
            break
        if final and final.state == "RETRY_WAIT":
            with store._session() as session:
                from groundedvn.jobs.store import JobRow
                from groundedvn.domain.models import utcnow

                row = session.get(JobRow, job.job_id)
                assert row is not None
                row.next_retry_at = utcnow()
                session.commit()
    requeued = store.requeue_dead_letter(job.job_id, reason="operator retry after fix", actor="ops")
    assert requeued.state == "PENDING"
    # Clear fail injection and succeed
    worker.executor = IngestExecutor()
    for _ in range(5):
        final = worker.process_one()
        if final and final.state == "ACTIVE":
            break
    assert final is not None
    assert final.state == "ACTIVE"
