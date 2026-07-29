"""Workspace isolation for lexical and dense search."""

from __future__ import annotations

from groundedvn.domain.models import Chunk, SearchFilters, sha256_hex
from groundedvn.ports.retrieval import DenseSearchRequest
from groundedvn.retrieval.dense import HashingEmbedder
from groundedvn.retrieval.hybrid import InMemoryDenseIndex
from groundedvn.retrieval.lexical import BM25Index

WS_A = "wsp_01JGVN0BASE000000000000001"
WS_B = "wsp_01JGVN0BASE000000000000002"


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


def test_lexical_search_filters_workspace() -> None:
    docs = [
        _chunk("nebula arm yellow key", workspace_id=WS_A, ordinal=1),
        _chunk("nebula arm yellow key other", workspace_id=WS_B, ordinal=2),
    ]
    index = BM25Index(index_version="idx_iso")
    index.build(docs)
    hits = index.search("nebula arm", limit=10, workspace_id=WS_A)
    assert hits
    assert all(h.chunk_id == docs[0].chunk_id for h in hits)
    assert index.search("nebula arm", limit=10, workspace_id="wsp_01JGVN0BASE000000000000099") == []


def test_dense_memory_search_filters_workspace() -> None:
    encoder = HashingEmbedder(dimension=32)
    chunks = [
        _chunk("nebula arm yellow key", workspace_id=WS_A, ordinal=1),
        _chunk("nebula arm yellow key other", workspace_id=WS_B, ordinal=2),
    ]
    vectors = encoder.embed_documents([c.text for c in chunks])
    store = InMemoryDenseIndex()
    store.write("idx_iso", chunks, vectors)
    hits = store.search(
        DenseSearchRequest(
            workspace_id=WS_A,
            index_version="idx_iso",
            query_vector=encoder.embed_query("nebula arm"),
            filters=SearchFilters(),
            limit=10,
        )
    )
    assert hits
    assert all(h.chunk_id == chunks[0].chunk_id for h in hits)
