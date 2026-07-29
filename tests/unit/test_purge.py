"""Unit tests for local purge / tombstone behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.delete_data import DeleteService
from groundedvn.application.ingest import IngestService
from groundedvn.settings import BaselineConfig, PathSettings, WorkspaceSettings


@pytest.mark.asyncio
async def test_purge_leaves_tombstone_and_zero_residue(tmp_path: Path) -> None:
    sqlite_path = tmp_path / "meta.sqlite3"
    source_root = tmp_path / "sources"
    index_root = tmp_path / "indexes"
    metadata = SqliteStore(sqlite_path, index_root=index_root)
    sources = LocalFileSourceStore(source_root)
    config = BaselineConfig(
        workspace=WorkspaceSettings(workspace_id="wsp_01JGVN0BASE000000000000001"),
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=sqlite_path,
            source_root=source_root,
            index_root=index_root,
        ),
    )
    ingest = IngestService(metadata=metadata, sources=sources, config=config)
    doc = tmp_path / "sample.md"
    doc.write_text("# Title\n\nYellow key lockout for Nebula Arm.\n", encoding="utf-8")
    manifest = await ingest.ingest_file(doc, language="en")
    assert manifest.chunk_count >= 1
    revision_ids = manifest.source_revision_ids
    assert len(revision_ids) == 1
    revision_id = revision_ids[0]
    assert await sources.exists(revision_id)

    deleter = DeleteService(metadata=metadata, sources=sources)
    verification = await deleter.delete_revision(
        workspace_id=config.workspace.workspace_id,
        revision_id=revision_id,
    )
    assert verification.passed
    assert verification.metadata_tombstoned
    assert verification.source_absent
    assert verification.snapshot_residue_count == 0
    assert await metadata.is_tombstoned(config.workspace.workspace_id, revision_id)
    assert not await sources.exists(revision_id)
