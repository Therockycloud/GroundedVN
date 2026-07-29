"""Real IngestService-backed executor for S4-JOBS workers."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import TYPE_CHECKING

from groundedvn.domain.errors import ValidationError
from groundedvn.jobs.models import JobRecord
from groundedvn.jobs.worker import IngestExecutor, StepError

if TYPE_CHECKING:
    from groundedvn.application.ingest import IngestService


def build_ingest_executor(ingest: IngestService) -> IngestExecutor:
    """Return an executor that runs the real synchronous ingest pipeline once."""

    def run_ingest(job: JobRecord) -> str:
        path = Path(job.content_path)
        if not path.exists():
            raise StepError("validation_missing_content", retryable=False)
        meta_path = path.parent / "meta.json"
        language = "unknown"
        title: str | None = None
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            language = str(meta.get("language", "unknown"))
            title = meta.get("title")

        async def _ingest() -> str:
            manifest = await ingest.ingest_bytes(
                filename=job.filename,
                content=path.read_bytes(),
                workspace_id=job.workspace_id,
                language=language,
                title=title,
                idempotency_key=job.idempotency_key,
            )
            return manifest.index_version

        try:
            return asyncio.run(_ingest())
        except ValidationError as exc:
            raise StepError(f"validation_{exc.code}", retryable=False) from exc

    return IngestExecutor(run_ingest=run_ingest)
