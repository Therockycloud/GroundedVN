"""Stale-lease reclaim and dead-letter operator helpers for S4-JOBS."""

from __future__ import annotations

from groundedvn.domain.models import utcnow
from groundedvn.jobs.models import JobRecord
from groundedvn.jobs.store import JobStore
from groundedvn.jobs.worker import JobWorker


def reclaim_stale_leases(store: JobStore, *, worker_id: str) -> JobRecord | None:
    """Claim a job whose lease has expired (crash recovery entry point)."""
    return store.claim_next(worker_id=worker_id, lease_seconds=30)


def worker_crash_drill(
    store: JobStore,
    *,
    workspace_id: str,
    content_path: str,
    content: bytes,
    idempotency_key: str = "drill-key-1",
    crash_before: str = "VERIFYING",
) -> dict[str, object]:
    """Prove crash + reclaim does not double-activate.

    1. Worker A crashes before VERIFYING (lease abandoned).
    2. Lease is expired / cleared (simulates TTL expiry after crash).
    3. Worker B reclaims and finishes to ACTIVE exactly once.
    """
    from groundedvn.jobs.worker import IngestExecutor

    exec_a = IngestExecutor(crash_before_step=crash_before)
    worker_a = JobWorker(store, worker_id="worker-a", executor=exec_a, lease_seconds=30)
    job, created = worker_a.enqueue(
        workspace_id=workspace_id,
        idempotency_key=idempotency_key,
        filename="drill.txt",
        content=content,
        content_path=content_path,
    )
    assert created is True
    crashed = False
    try:
        worker_a.process_one()
    except Exception:
        crashed = True

    # Simulate lease TTL expiry after process death
    with store._session() as session:
        from groundedvn.jobs.store import JobRow

        row = session.get(JobRow, job.job_id)
        assert row is not None
        row.lease_owner = None
        row.lease_expires_at = None
        session.commit()

    exec_b = IngestExecutor()
    worker_b = JobWorker(store, worker_id="worker-b", executor=exec_b, lease_seconds=30)
    final = None
    for _ in range(10):
        final = worker_b.process_one()
        if final is None:
            break
        if final.state == "ACTIVE":
            break
        if final.state == "RETRY_WAIT":
            with store._session() as session:
                from groundedvn.jobs.store import JobRow

                row = session.get(JobRow, final.job_id)
                if row is not None:
                    row.next_retry_at = utcnow()
                    session.commit()

    refreshed = store.get(job.job_id)
    active_count = store.count_active_jobs_for_content(workspace_id, job.content_sha256)
    return {
        "crashed": crashed,
        "final_state": None if refreshed is None else refreshed.state,
        "activation_count_a": exec_a.activation_count,
        "activation_count_b": exec_b.activation_count,
        "total_activations": exec_a.activation_count + exec_b.activation_count,
        "active_jobs_for_content": active_count,
        "index_versions": exec_a.published_index_versions + exec_b.published_index_versions,
    }
