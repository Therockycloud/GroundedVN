"""S4-DELETION recovery: async purge leaves no residue."""

from __future__ import annotations

import asyncio
from pathlib import Path

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.delete_data import DeleteService
from groundedvn.application.ingest import IngestService
from groundedvn.jobs.deletion_executor import build_deletion_executor, enqueue_deletion
from groundedvn.jobs.store import JobStore
from groundedvn.jobs.worker import JobWorker
from groundedvn.settings import BaselineConfig, PathSettings

WS = "wsp_01JGVN0BASE000000000000001"


def test_async_deletion_no_residue(tmp_path: Path) -> None:
    cfg = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "m.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        )
    )
    store = SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)
    sources = LocalFileSourceStore(cfg.paths.source_root)
    ingest = IngestService(metadata=store, sources=sources, config=cfg)
    delete = DeleteService(metadata=store, sources=sources)

    manifest = asyncio.run(
        ingest.ingest_bytes(
            filename="gone.md",
            content=b"# Gone\n\nTemporary content for deletion.\n",
            workspace_id=WS,
            language="en",
            idempotency_key="del-1",
        )
    )
    revision_id = list(manifest.source_revision_ids)[0]

    jobs = JobStore(f"sqlite:///{tmp_path / 'jobs.sqlite3'}")
    job, created = enqueue_deletion(
        jobs,
        workspace_id=WS,
        revision_id=revision_id,
        idempotency_key="async-del-1",
    )
    assert created
    worker = JobWorker(
        jobs,
        worker_id="del-worker",
        executor=build_deletion_executor(delete),
    )
    final = worker.process_one()
    assert final is not None
    assert final.state == "ACTIVE"

    assert asyncio.run(store.is_tombstoned(WS, revision_id)) is True
    assert asyncio.run(sources.exists(revision_id)) is False
    live = asyncio.run(store.get_active_revision_ids(WS))
    assert revision_id not in live
