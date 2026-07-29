"""Frozen BM25 lexical analyzer for baseline R0."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field

from groundedvn.domain.models import Chunk, SearchFilters, SearchHit
from groundedvn.ingestion.normalize import normalize_text

ANALYZER_ID = "groundedvn-bm25-v1"
ANALYZER_REVISION = "1.0.0"
DEFAULT_K1 = 1.2
DEFAULT_B = 0.75
STOPWORDS: frozenset[str] = frozenset()

_WORD_RE = re.compile(r"\w+", re.UNICODE)


def tokenize(text: str) -> list[str]:
    """Unicode word tokenizer, lowercased, empty stopword list."""

    normalized = normalize_text(text).lower()
    tokens = [m.group(0) for m in _WORD_RE.finditer(normalized)]
    if not STOPWORDS:
        return tokens
    return [t for t in tokens if t not in STOPWORDS]


@dataclass
class IndexedChunk:
    chunk: Chunk
    tokens: list[str]
    term_freq: dict[str, int] = field(default_factory=dict)


class BM25Index:
    """Okapi BM25 over in-memory chunks with frozen analyzer parameters."""

    def __init__(
        self,
        *,
        k1: float = DEFAULT_K1,
        b: float = DEFAULT_B,
        index_version: str,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.index_version = index_version
        self._docs: list[IndexedChunk] = []
        self._df: dict[str, int] = {}
        self._avgdl = 0.0

    def build(self, chunks: list[Chunk]) -> None:
        self._docs = []
        self._df = {}
        total_len = 0
        for chunk in chunks:
            tokens = tokenize(chunk.text)
            tf: dict[str, int] = {}
            for token in tokens:
                tf[token] = tf.get(token, 0) + 1
            for term in tf:
                self._df[term] = self._df.get(term, 0) + 1
            total_len += len(tokens)
            self._docs.append(IndexedChunk(chunk=chunk, tokens=tokens, term_freq=tf))
        self._avgdl = (total_len / len(self._docs)) if self._docs else 0.0

    def _idf(self, term: str) -> float:
        n = len(self._docs)
        df = self._df.get(term, 0)
        # rank_bm25-compatible IDF
        return math.log(1.0 + (n - df + 0.5) / (df + 0.5))

    def score(self, query: str, doc: IndexedChunk) -> float:
        tokens = tokenize(query)
        if not tokens or self._avgdl <= 0:
            return 0.0
        score = 0.0
        doc_len = len(doc.tokens)
        for term in tokens:
            tf = doc.term_freq.get(term, 0)
            if tf == 0:
                continue
            idf = self._idf(term)
            denom = tf + self.k1 * (1.0 - self.b + self.b * doc_len / self._avgdl)
            score += idf * (tf * (self.k1 + 1.0)) / denom
        return score

    def search(
        self,
        query: str,
        *,
        limit: int,
        workspace_id: str,
        filters: SearchFilters | None = None,
    ) -> list[SearchHit]:
        filters = filters or SearchFilters()
        scored: list[tuple[float, IndexedChunk]] = []
        for doc in self._docs:
            chunk = doc.chunk
            # Workspace filtering is mandatory before return on every lexical search.
            if chunk.workspace_id != workspace_id:
                continue
            if filters.document_ids and chunk.document_id not in filters.document_ids:
                continue
            if filters.revision_ids and chunk.revision_id not in filters.revision_ids:
                continue
            if filters.languages and chunk.language not in filters.languages:
                continue
            value = self.score(query, doc)
            if value > 0:
                scored.append((value, doc))
        scored.sort(key=lambda item: (-item[0], item[1].chunk.chunk_id))
        hits: list[SearchHit] = []
        for rank, (_score, doc) in enumerate(scored[:limit], start=1):
            chunk = doc.chunk
            hits.append(
                SearchHit(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    revision_id=chunk.revision_id,
                    index_version=self.index_version,
                    title=chunk.title,
                    source_ref=chunk.source_ref,
                    public_source_url=chunk.public_source_url,
                    text=chunk.text,
                    page=chunk.page,
                    source_char_start=chunk.source_char_start,
                    source_char_end=chunk.source_char_end,
                    lexical_rank=rank,
                    dense_rank=None,
                    fused_rank=rank,
                    rerank_score=None,
                )
            )
        return hits
