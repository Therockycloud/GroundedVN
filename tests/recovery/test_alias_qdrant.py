"""S4-ALIASES Qdrant alias switch drill (mocked dense index)."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.activate_index import ActivateIndexService, AliasBook
from groundedvn.application.ingest import IngestService
from groundedvn.domain.errors import ConflictError
from groundedvn.settings import AliasSettings, BaselineConfig, PathSettings

WS = "wsp_01JGVN0BASE000000000000001"


class MockDenseAlias:
    def __init__(self) -> None:
        self.active: dict[str, str] = {}
        self.prior: dict[str, str | None] = {}
        self.switch_calls: list[tuple[str, str]] = []

    async def switch_alias(self, workspace_id: str, index_version: str) -> None:
        self.prior[workspace_id] = self.active.get(workspace_id)
        self.active[workspace_id] = index_version
        self.switch_calls.append((workspace_id, index_version))

    async def rollback_alias(self, workspace_id: str) -> str:
        prior = self.prior.get(workspace_id)
        if not prior:
            raise ConflictError("no prior alias target")
        await self.switch_alias(workspace_id, prior)
        return prior


@pytest.mark.asyncio
async def test_qdrant_alias_switch_and_rollback_drill(tmp_path: Path) -> None:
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
    dense = MockDenseAlias()
    activate = ActivateIndexService(
        metadata=store,
        config=cfg,
        dense_index=dense,
        alias_book=AliasBook(),
    )
    m1 = await ingest.ingest_bytes(
        filename="q1.md",
        content=b"# Q1\n\nAlias drill one.\n",
        workspace_id=WS,
        idempotency_key="q-alias-1",
    )
    m2 = await ingest.ingest_bytes(
        filename="q2.md",
        content=b"# Q2\n\nAlias drill two.\n",
        workspace_id=WS,
        idempotency_key="q-alias-2",
    )
    await activate.activate(workspace_id=WS, index_version=m1.index_version)
    await activate.activate(workspace_id=WS, index_version=m2.index_version)
    assert dense.active[WS] == m2.index_version
    rolled = await activate.rollback(workspace_id=WS)
    assert rolled.rolled_back is True
    assert dense.active[WS] == m1.index_version
    assert len(dense.switch_calls) >= 3
