"""S4-ALIASES recovery tests: bad candidate blocked; rollback without rebuild."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.activate_index import (
    ActivateIndexService,
    AliasBook,
    refuse_bad_candidate,
)
from groundedvn.application.ingest import IngestService
from groundedvn.domain.errors import ConflictError, ValidationError
from groundedvn.settings import AliasSettings, BaselineConfig, PathSettings

WS = "wsp_01JGVN0BASE000000000000001"


@pytest.fixture()
def alias_stack(tmp_path: Path):
    cfg = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "m.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
        aliases=AliasSettings(enabled=True),
    )
    store = SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)
    sources = LocalFileSourceStore(cfg.paths.source_root)
    ingest = IngestService(metadata=store, sources=sources, config=cfg)
    book = AliasBook()
    activate = ActivateIndexService(metadata=store, config=cfg, alias_book=book)
    return cfg, store, ingest, activate, book


@pytest.mark.asyncio
async def test_bad_candidate_cannot_activate(alias_stack) -> None:
    _cfg, _store, _ingest, _activate, _book = alias_stack
    with pytest.raises(ValidationError, match="bad candidate"):
        refuse_bad_candidate(verification_passed=False, failures=["vector count mismatch"])


@pytest.mark.asyncio
async def test_activate_then_rollback_without_rebuild(alias_stack) -> None:
    _cfg, store, ingest, activate, book = alias_stack
    m1 = await ingest.ingest_bytes(
        filename="a.md",
        content=b"# A\n\nYellow key lockout alpha.\n",
        workspace_id=WS,
        language="en",
        idempotency_key="alias-a",
    )
    assert await store.get_active_index_version(WS) is None
    r1 = await activate.activate(workspace_id=WS, index_version=m1.index_version)
    assert r1.index_version == m1.index_version
    assert await store.get_active_index_version(WS) == m1.index_version

    m2 = await ingest.ingest_bytes(
        filename="b.md",
        content=b"# B\n\nNebula arm maintenance beta.\n",
        workspace_id=WS,
        language="en",
        idempotency_key="alias-b",
    )
    await activate.activate(workspace_id=WS, index_version=m2.index_version)
    assert await store.get_active_index_version(WS) == m2.index_version
    assert book.prior[WS] == m1.index_version

    # Rollback switches alias to prior; prior collection still exists (no rebuild).
    rolled = await activate.rollback(workspace_id=WS)
    assert rolled.rolled_back is True
    assert rolled.index_version == m1.index_version
    assert await store.get_active_index_version(WS) == m1.index_version
    # Candidate m1 manifest still loadable — was retained, not rebuilt.
    kept = await store.get_manifest(m1.index_version)
    assert kept.index_version == m1.index_version


@pytest.mark.asyncio
async def test_missing_candidate_activation_fails(alias_stack) -> None:
    _cfg, _store, _ingest, activate, _book = alias_stack
    with pytest.raises(ValidationError, match="candidate missing"):
        await activate.activate(workspace_id=WS, index_version="idx_DOES_NOT_EXIST")


@pytest.mark.asyncio
async def test_unverified_candidate_blocked(alias_stack) -> None:
    _cfg, store, ingest, activate, _book = alias_stack
    manifest = await ingest.ingest_bytes(
        filename="bad.md",
        content=b"# Bad\n\nCorrupt candidate test.\n",
        workspace_id=WS,
        language="en",
        idempotency_key="alias-bad",
    )
    corrupt = await store.get_manifest(manifest.index_version)
    corrupt.chunk_count = 999_999
    await store.save_manifest(corrupt)
    with pytest.raises(ValidationError, match="bad candidate"):
        await activate.activate(workspace_id=WS, index_version=manifest.index_version)


@pytest.mark.asyncio
async def test_aliases_disabled_rejects_activate(tmp_path: Path) -> None:
    cfg = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "m.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
        aliases=AliasSettings(enabled=False),
    )
    store = SqliteStore(cfg.paths.sqlite_path, index_root=cfg.paths.index_root)
    activate = ActivateIndexService(metadata=store, config=cfg)
    with pytest.raises(ConflictError, match="disabled"):
        await activate.activate(workspace_id=WS, index_version="idx_x")
