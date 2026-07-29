"""Integration tests requiring local Qdrant. Skip cleanly when Docker is down."""

from __future__ import annotations

from pathlib import Path

import pytest

from groundedvn.adapters.qdrant import QdrantIndexStore
from groundedvn.domain.models import (
    Chunk,
    IndexManifest,
    SearchFilters,
    chunker_config_sha256,
    sha256_hex,
    source_manifest_sha256,
    utcnow,
)
from groundedvn.ports.retrieval import DenseSearchRequest
from groundedvn.retrieval.dense import HashingEmbedder

QDRANT_URL = "http://127.0.0.1:6333"


def _qdrant_available() -> bool:
    try:
        store = QdrantIndexStore(url=QDRANT_URL, encoder=HashingEmbedder(dimension=32))
        return store.health()
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _qdrant_available(),
    reason="Qdrant not reachable on 127.0.0.1:6333 (Docker daemon down or compose not started)",
)


def _chunk(text: str, *, workspace_id: str, ordinal: int) -> Chunk:
    return Chunk(
        workspace_id=workspace_id,
        document_id="doc_01JGVN0AAA0000000000000001",
        revision_id="rev_01JGVN0BBB0000000000000001",
        chunk_id="chk_" + f"{ordinal:024x}",
        ordinal=ordinal,
        text=text,
        title="t",
        language="en",
        source_ref="src",
        source_char_start=0,
        source_char_end=len(text),
        content_sha256=sha256_hex(text),
        chunker_version="groundedvn-chunker-v1",
    )


@pytest.mark.asyncio
async def test_qdrant_workspace_filter_and_persist(tmp_path: Path) -> None:
    encoder = HashingEmbedder(dimension=32)
    store = QdrantIndexStore(
        url=QDRANT_URL,
        collection_prefix="gvn_test",
        encoder=encoder,
    )
    ws = "wsp_01JGVN0BASE000000000000001"
    other = "wsp_01JGVN0BASE000000000000002"
    chunks = [
        _chunk("nebula arm yellow key", workspace_id=ws, ordinal=1),
        _chunk("nebula arm secret other workspace", workspace_id=other, ordinal=2),
    ]
    index_version = "idx_01JGVN0TEST000000000000001"
    manifest = IndexManifest(
        index_version=index_version,
        physical_collection=store._collection_name(index_version),
        workspace_id=ws,
        pipeline_version="test",
        created_at=utcnow(),
        source_revision_ids=["rev_01JGVN0BBB0000000000000001"],
        source_manifest_sha256=source_manifest_sha256(["rev_01JGVN0BBB0000000000000001"]),
        document_count=1,
        chunk_count=2,
        dense_model_id=encoder.model_id,
        dense_model_revision=encoder.model_revision,
        dense_dimension=32,
        sparse_model_id="n/a",
        sparse_model_revision="1",
        chunker_config_sha256=chunker_config_sha256(
            words=500, overlap_words=75, version="groundedvn-chunker-v1"
        ),
        payload_schema_version="1",
        verification_report_ref="vrf_test",
        verification_report_sha256=sha256_hex(b"test"),
    )
    await store.write_complete_staging_snapshot(manifest, chunks)
    verification = await store.verify(index_version)
    assert verification.passed
    hits = await store.search_dense(
        DenseSearchRequest(
            workspace_id=ws,
            index_version=index_version,
            query_vector=encoder.embed_query("nebula arm"),
            filters=SearchFilters(),
            limit=10,
        )
    )
    assert hits
    assert all(h.chunk_id == chunks[0].chunk_id for h in hits)
    store.drop_staging(index_version)
