"""S4-RECOVERY drills: restore-active-index and tombstone fail-closed."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.ingest import IngestService
from groundedvn.domain.errors import ConflictError
from groundedvn.recovery.backup import (
    canary_verify_restored_index,
    create_backup,
    restore_active_index,
)
from groundedvn.settings import BaselineConfig, PathSettings, RecoverySettings

WS = "wsp_01JGVN0BASE000000000000001"


@pytest.mark.asyncio
async def test_restore_active_index_and_tombstone_block(tmp_path: Path) -> None:
    cfg = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path / "live",
            sqlite_path=tmp_path / "live" / "m.sqlite3",
            source_root=tmp_path / "live" / "sources",
            index_root=tmp_path / "live" / "indexes",
        ),
        recovery=RecoverySettings(enabled=True, backup_root=tmp_path / "backups"),
    )
    store = SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)
    sources = LocalFileSourceStore(cfg.paths.source_root)
    ingest = IngestService(metadata=store, sources=sources, config=cfg)
    manifest = await ingest.ingest_bytes(
        filename="keep.md",
        content=b"# Keep\n\nRestore me later.\n",
        workspace_id=WS,
        language="en",
        idempotency_key="restore-1",
    )
    active = await store.get_active_index_version(WS)
    revs = list(manifest.source_revision_ids)
    bak = create_backup(
        backup_root=cfg.recovery.backup_root,
        workspace_id=WS,
        sqlite_path=cfg.paths.sqlite_path,
        source_root=cfg.paths.source_root,
        index_root=cfg.paths.index_root,
        active_index_version=active,
        source_revision_ids=revs,
        rto_minutes=cfg.recovery.rto_minutes,
        rpo_hours=cfg.recovery.rpo_hours,
    )
    assert bak.backup_id.startswith("bak_")
    backup_dir = cfg.recovery.backup_root / bak.backup_id

    # Happy path restore into a fresh tree.
    target_sqlite = tmp_path / "restored" / "m.sqlite3"
    target_sources = tmp_path / "restored" / "sources"
    result = restore_active_index(
        backup_dir=backup_dir,
        tombstoned_revision_ids=set(),
        target_sqlite=target_sqlite,
        target_sources=target_sources,
        target_indexes=tmp_path / "restored" / "indexes",
    )
    assert result["status"] == "restored"
    assert result["restored_index_version"] == active
    assert target_sqlite.exists()

    restored_store = SqliteStore(target_sqlite, index_root=tmp_path / "restored" / "indexes")
    canary = canary_verify_restored_index(
        get_active_index_version=restored_store.get_active_index_version,
        workspace_id=WS,
        expected_index_version=active,
    )
    assert canary["canary_passed"] is True

    # Delete-then-restore must fail closed once revision is tombstoned.
    await store.write_deletion_tombstone(WS, revs[0])
    with pytest.raises(ConflictError, match="tombstoned"):
        restore_active_index(
            backup_dir=backup_dir,
            tombstoned_revision_ids={revs[0]},
            target_sqlite=tmp_path / "blocked" / "m.sqlite3",
            target_sources=tmp_path / "blocked" / "sources",
        )
