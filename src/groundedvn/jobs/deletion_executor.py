"""S4-DELETION: durable async deletion jobs wrapping DeleteService."""

from __future__ import annotations

import asyncio
import hashlib

from groundedvn.application.delete_data import DeleteService
from groundedvn.domain.errors import NotFoundError, ValidationError
from groundedvn.jobs.models import JobCreateRequest, JobRecord
from groundedvn.jobs.store import JobStore
from groundedvn.jobs.worker import IngestExecutor, StepError

DELETION_FILENAME = "__deletion__.json"


def enqueue_deletion(
    store: JobStore,
    *,
    workspace_id: str,
    revision_id: str,
    idempotency_key: str | None = None,
) -> tuple[JobRecord, bool]:
    key = idempotency_key or f"delete:{workspace_id}:{revision_id}"
    content = revision_id.encode("utf-8")
    content_sha = hashlib.sha256(content).hexdigest()
    input_hash = hashlib.sha256(f"{workspace_id}\0{key}\0{content_sha}".encode()).hexdigest()
    content_path = f"deletion://{workspace_id}/{revision_id}"
    return store.create_or_get(
        JobCreateRequest(
            workspace_id=workspace_id,
            idempotency_key=key,
            filename=DELETION_FILENAME,
            content_sha256=content_sha,
            input_hash=input_hash,
            content_path=content_path,
        )
    )


def build_deletion_executor(delete: DeleteService) -> IngestExecutor:
    def run_ingest(job: JobRecord) -> str:
        if not job.content_path.startswith("deletion://"):
            raise StepError("validation_not_a_deletion_job", retryable=False)
        rest = job.content_path.removeprefix("deletion://")
        workspace_id, revision_id = rest.split("/", 1)

        async def _run() -> str:
            try:
                verification = await delete.delete_revision(
                    workspace_id=workspace_id,
                    revision_id=revision_id,
                )
            except NotFoundError as exc:
                raise StepError("validation_revision_not_found", retryable=False) from exc
            if not verification.passed:
                raise StepError(
                    f"validation_purge_failed:{','.join(verification.failures) or 'residue'}",
                    retryable=False,
                )
            return verification.verification_id

        try:
            try:
                asyncio.get_running_loop()
            except RuntimeError:
                return asyncio.run(_run())
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, _run()).result()
        except StepError:
            raise
        except ValidationError as exc:
            raise StepError(f"validation_{exc.code}", retryable=False) from exc

    return IngestExecutor(run_ingest=run_ingest)
