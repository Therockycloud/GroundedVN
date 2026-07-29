"""Persistence: failed build leaves prior pointer; deletion tombstones."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.local_files import LocalFileSourceStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.application.delete_data import DeleteService
from groundedvn.application.ingest import IngestService
from groundedvn.domain.errors import ValidationError
from groundedvn.retrieval.dense import HashingEmbedder
from groundedvn.retrieval.hybrid import HybridIndexFacade
from groundedvn.settings import BaselineConfig


@pytest.mark.asyncio
async def test_failed_verification_leaves_prior_pointer(tmp_path: Path) -> None:
    metadata = SqliteStore(tmp_path / "meta.sqlite3", index_root=tmp_path / "indexes")
    sources = LocalFileSourceStore(tmp_path / "sources")
    config = BaselineConfig()
    encoder = HashingEmbedder(dimension=32)
    facade = HybridIndexFacade(
        metadata=metadata,
        encoder=encoder,
        qdrant=None,
        config=config,
    )
    ingest = IngestService(
        metadata=metadata,
        sources=sources,
        config=config,
        index_facade=facade,
    )
    doc = tmp_path / "a.md"
    doc.write_text("# Hello\n\nNebula arm yellow key procedure.\n", encoding="utf-8")
    first = await ingest.ingest_file(doc, language="en")
    prior = await metadata.get_active_index_version(config.workspace.workspace_id)
    assert prior == first.index_version

    # Force a verify failure by monkeypatching facade.verify
    async def bad_verify(index_version: str):
        from groundedvn.domain.models import IndexVerification

        return IndexVerification(
            index_version=index_version,
            passed=False,
            expected_source_manifest_sha256="x",
            observed_source_manifest_sha256="y",
            expected_revision_ids=[],
            observed_revision_ids=[],
            document_count=0,
            chunk_count=0,
            vector_dimensions_valid=False,
            payload_schema_valid=False,
            workspace_filters_valid=False,
            smoke_queries_passed=False,
            failures=["forced"],
        )

    facade.verify = bad_verify  # type: ignore[method-assign]
    doc2 = tmp_path / "b.md"
    doc2.write_text("# Other\n\nCafeteria menu.\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        await ingest.ingest_file(doc2, language="en")
    after = await metadata.get_active_index_version(config.workspace.workspace_id)
    assert after == prior


@pytest.mark.asyncio
async def test_deletion_tombstones_and_revokes_manifests(tmp_path: Path) -> None:
    metadata = SqliteStore(tmp_path / "meta.sqlite3", index_root=tmp_path / "indexes")
    sources = LocalFileSourceStore(tmp_path / "sources")
    config = BaselineConfig()
    ingest = IngestService(metadata=metadata, sources=sources, config=config)
    doc = tmp_path / "a.md"
    doc.write_text("# Hello\n\nNebula arm yellow key procedure.\n", encoding="utf-8")
    manifest = await ingest.ingest_file(doc, language="en")
    revisions = await metadata.get_active_revision_ids(config.workspace.workspace_id)
    assert len(revisions) == 1
    revision_id = revisions[0]
    delete = DeleteService(metadata=metadata, sources=sources)
    verification = await delete.delete_revision(
        workspace_id=config.workspace.workspace_id,
        revision_id=revision_id,
    )
    assert verification.passed
    assert await metadata.is_tombstoned(config.workspace.workspace_id, revision_id)
    assert verification.snapshot_residue_count == 0
    assert manifest.index_version in verification.revoked_rollback_manifest_ids
    assert await sources.exists(revision_id) is False
