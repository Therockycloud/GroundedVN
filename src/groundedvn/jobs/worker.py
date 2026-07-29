"""Bounded S4-JOBS worker: leased steps, backoff, no duplicate activation."""

from __future__ import annotations

import hashlib
import random
import time
from pathlib import Path
from typing import Any, Callable

from groundedvn.jobs.models import (
    MAX_ATTEMPTS,
    NON_RETRYABLE_ERROR_PREFIXES,
    RETRYABLE_STEPS,
    STEP_ORDER,
    JobCreateRequest,
    JobRecord,
    JobStepName,
)
from groundedvn.jobs.store import JobStore


def _backoff_seconds(attempt: int) -> float:
    """Exponential backoff with jitter: base 0.05 * 2^(attempt-1) + U(0, 0.05)."""
    base = 0.05 * (2 ** max(attempt - 1, 0))
    return base + random.uniform(0, 0.05)


def is_retryable_error(error_code: str, step: str) -> bool:
    if any(error_code.startswith(p) for p in NON_RETRYABLE_ERROR_PREFIXES):
        return False
    return step in RETRYABLE_STEPS


class IngestExecutor:
    """Pluggable executor so tests can inject crash / failure behavior."""

    def __init__(
        self,
        *,
        run_ingest: Callable[..., str] | None = None,
        fail_steps: set[str] | None = None,
        crash_before_step: str | None = None,
    ) -> None:
        self._run_ingest = run_ingest
        self.fail_steps = fail_steps or set()
        self.crash_before_step = crash_before_step
        self.activation_count = 0
        self.published_index_versions: list[str] = []

    @property
    def uses_real_ingest(self) -> bool:
        return self._run_ingest is not None

    def run_ingest(self, job: JobRecord) -> str:
        if self._run_ingest is None:
            raise RuntimeError("run_ingest called without a real ingest hook")
        index_version = self._run_ingest(job)
        self.published_index_versions.append(index_version)
        return index_version


class StepError(Exception):
    def __init__(self, code: str, *, retryable: bool) -> None:
        super().__init__(code)
        self.code = code
        self.retryable = retryable


class WorkerCrash(Exception):
    """Simulates process death mid-job; lease not released cleanly."""


class JobWorker:
    def __init__(
        self,
        store: JobStore,
        *,
        worker_id: str,
        executor: IngestExecutor | None = None,
        lease_seconds: int = 30,
    ) -> None:
        self.store = store
        self.worker_id = worker_id
        self.executor = executor or IngestExecutor()
        self.lease_seconds = lease_seconds

    def enqueue(
        self,
        *,
        workspace_id: str,
        idempotency_key: str,
        filename: str,
        content: bytes,
        content_path: str,
    ) -> tuple[JobRecord, bool]:
        content_sha = hashlib.sha256(content).hexdigest()
        input_hash = hashlib.sha256(
            f"{workspace_id}\0{idempotency_key}\0{content_sha}".encode()
        ).hexdigest()
        return self.store.create_or_get(
            JobCreateRequest(
                workspace_id=workspace_id,
                idempotency_key=idempotency_key,
                filename=filename,
                content_sha256=content_sha,
                input_hash=input_hash,
                content_path=content_path,
            )
        )

    def process_one(self) -> JobRecord | None:
        job = self.store.claim_next(worker_id=self.worker_id, lease_seconds=self.lease_seconds)
        if job is None:
            return None
        attempt = job.attempt
        if self.executor.uses_real_ingest:
            return self._process_real_ingest(job, attempt)
        return self._process_stub_pipeline(job, attempt)

    def _process_real_ingest(self, job: JobRecord, attempt: int) -> JobRecord:
        """Run leased steps around one real IngestService call at PARSING."""
        current_step: JobStepName = "VALIDATING"
        index_version: str | None = job.index_version
        try:
            for step in STEP_ORDER:
                current_step = step
                self.store.record_step_start(
                    job_id=job.job_id,
                    step=step,
                    attempt=attempt,
                    worker_id=self.worker_id,
                    input_hash=job.input_hash,
                    lease_seconds=self.lease_seconds,
                )
                if self.executor.crash_before_step == step:
                    raise WorkerCrash(f"crash before {step}")
                if step in self.executor.fail_steps:
                    raise StepError(f"retryable_{step.lower()}_error", retryable=True)
                if step == "VALIDATING":
                    if job.content_path.startswith("deletion://"):
                        pass
                    elif not Path(job.content_path).exists():
                        raise StepError("validation_missing_content", retryable=False)
                elif step == "PARSING":
                    index_version = self.executor.run_ingest(job)
                elif step == "ACTIVE":
                    self.executor.activation_count += 1
                    return self.store.complete_step(
                        job_id=job.job_id,
                        step=step,
                        attempt=attempt,
                        output_manifest_ref=index_version,
                        index_version=index_version,
                        next_state="ACTIVE",
                    )
                next_idx = STEP_ORDER.index(step) + 1
                next_state = STEP_ORDER[next_idx] if next_idx < len(STEP_ORDER) else "ACTIVE"
                job = self.store.complete_step(
                    job_id=job.job_id,
                    step=step,
                    attempt=attempt,
                    output_manifest_ref=index_version,
                    index_version=index_version,
                    next_state=next_state,
                )
            return job
        except WorkerCrash:
            raise
        except StepError as exc:
            return self.store.fail_step(
                job_id=job.job_id,
                step=current_step,
                attempt=attempt,
                error_code=exc.code,
                retryable=exc.retryable and is_retryable_error(exc.code, current_step),
                backoff_seconds=_backoff_seconds(attempt),
            )
        except Exception as exc:  # noqa: BLE001
            code = f"retryable_unexpected_{type(exc).__name__}"
            return self.store.fail_step(
                job_id=job.job_id,
                step=current_step,
                attempt=attempt,
                error_code=code,
                retryable=is_retryable_error(code, current_step),
                backoff_seconds=_backoff_seconds(attempt),
            )

    def _process_stub_pipeline(self, job: JobRecord, attempt: int) -> JobRecord:
        current_step: JobStepName = "VALIDATING"
        try:
            for step in STEP_ORDER:
                current_step = step
                self.store.record_step_start(
                    job_id=job.job_id,
                    step=step,
                    attempt=attempt,
                    worker_id=self.worker_id,
                    input_hash=job.input_hash,
                    lease_seconds=self.lease_seconds,
                )
                if self.executor.crash_before_step == step:
                    # Do not release lease — simulates hard crash
                    raise WorkerCrash(f"crash before {step}")
                if step in self.executor.fail_steps:
                    raise StepError(f"retryable_{step.lower()}_error", retryable=True)
                if step == "VALIDATING":
                    if job.content_path.startswith("deletion://"):
                        pass
                    elif not Path(job.content_path).exists():
                        raise StepError("validation_missing_content", retryable=False)
                if step == "ACTIVE":
                    # Publish once
                    index_version = (
                        job.index_version
                        or f"idx_{hashlib.sha256(job.input_hash.encode()).hexdigest()[:26].upper()}"
                    )
                    if self.executor._run_ingest is not None and job.index_version is None:
                        index_version = self.executor._run_ingest(job)
                    self.executor.activation_count += 1
                    self.executor.published_index_versions.append(index_version)
                    return self.store.complete_step(
                        job_id=job.job_id,
                        step=step,
                        attempt=attempt,
                        output_manifest_ref=index_version,
                        index_version=index_version,
                        next_state="ACTIVE",
                    )
                # Intermediate steps: mark complete and continue
                next_idx = STEP_ORDER.index(step) + 1
                next_state = STEP_ORDER[next_idx] if next_idx < len(STEP_ORDER) else "ACTIVE"
                # For INDEXING/VERIFYING produce a provisional index_version
                index_version = None
                if step == "INDEXING":
                    if self.executor._run_ingest is not None:
                        index_version = self.executor._run_ingest(job)
                    else:
                        index_version = (
                            f"idx_{hashlib.sha256(job.input_hash.encode()).hexdigest()[:26].upper()}"
                        )
                job = self.store.complete_step(
                    job_id=job.job_id,
                    step=step,
                    attempt=attempt,
                    output_manifest_ref=index_version,
                    index_version=index_version,
                    next_state=next_state,
                )
            return job
        except WorkerCrash:
            # Lease remains; recovery reclaim will resume
            raise
        except StepError as exc:
            return self.store.fail_step(
                job_id=job.job_id,
                step=current_step,
                attempt=attempt,
                error_code=exc.code,
                retryable=exc.retryable and is_retryable_error(exc.code, current_step),
                backoff_seconds=_backoff_seconds(attempt),
            )
        except Exception as exc:  # noqa: BLE001
            code = f"retryable_unexpected_{type(exc).__name__}"
            return self.store.fail_step(
                job_id=job.job_id,
                step=current_step,
                attempt=attempt,
                error_code=code,
                retryable=is_retryable_error(code, current_step),
                backoff_seconds=_backoff_seconds(attempt),
            )

    def run_until_idle(self, *, max_iterations: int = 100) -> list[JobRecord]:
        done: list[JobRecord] = []
        for _ in range(max_iterations):
            try:
                result = self.process_one()
            except WorkerCrash:
                break
            if result is None:
                break
            done.append(result)
            if result.state in {"RETRY_WAIT"}:
                # Wait for backoff then continue
                wait = 0.0
                if result.next_retry_at:
                    wait = max(0.0, (result.next_retry_at - result.updated_at).total_seconds())
                time.sleep(min(wait, 0.2))
        return done
