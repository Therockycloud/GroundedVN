"""Unit tests for frozen BM25 analyzer behavior."""

from __future__ import annotations

from groundedvn.domain.models import Chunk, sha256_hex
from groundedvn.retrieval.lexical import ANALYZER_ID, BM25Index, tokenize


def _chunk(text: str, ordinal: int = 0) -> Chunk:
    return Chunk(
        workspace_id="wsp_01JGVN0BASE000000000000001",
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


def test_tokenizer_lowercases_unicode_words() -> None:
    assert tokenize("Nebula Arm 45Nm") == ["nebula", "arm", "45nm"]
    assert tokenize("Khóa An Toàn") == ["khóa", "an", "toàn"]


def test_bm25_ranks_matching_document_first() -> None:
    docs = [
        _chunk("yellow key lockout procedure for nebula arm", 0),
        _chunk("cafeteria menu and coffee schedule", 1),
        _chunk("nebula arm yellow key isolation steps", 2),
    ]
    # Distinct document ids for ranking assertions
    docs[1] = docs[1].model_copy(update={"document_id": "doc_01JGVN0AAA0000000000000002"})
    docs[2] = docs[2].model_copy(
        update={
            "document_id": "doc_01JGVN0AAA0000000000000003",
            "chunk_id": "chk_" + "c" * 24,
        }
    )
    index = BM25Index(index_version="idx_test")
    index.build(docs)
    hits = index.search(
        "nebula arm yellow key",
        limit=3,
        workspace_id="wsp_01JGVN0BASE000000000000001",
    )
    assert hits
    assert hits[0].document_id in {
        "doc_01JGVN0AAA0000000000000001",
        "doc_01JGVN0AAA0000000000000003",
    }
    assert hits[0].lexical_rank == 1
    assert ANALYZER_ID == "groundedvn-bm25-v1"


def test_bm25_empty_query_or_corpus() -> None:
    index = BM25Index(index_version="idx_empty")
    index.build([])
    ws = "wsp_01JGVN0BASE000000000000001"
    assert index.search("anything", limit=5, workspace_id=ws) == []
    index.build([_chunk("alpha beta")])
    assert index.search("", limit=5, workspace_id=ws) == []
