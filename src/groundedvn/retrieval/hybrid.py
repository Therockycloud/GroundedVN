"""Hybrid retrieval coordinating lexical + dense + RRF."""

from __future__ import annotations

import time
from typing import Literal

from groundedvn.adapters.qdrant import QdrantIndexStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.domain.errors import ConfigurationError, NotFoundError
from groundedvn.domain.models import (
    Chunk,
    IndexManifest,
    IndexVerification,
    SearchHit,
    SearchRequest,
    SearchResponse,
    new_ulid,
)
from groundedvn.ports.retrieval import DenseSearchRequest, SparseSearchRequest
from groundedvn.retrieval.dense import EmbeddingEncoder, cosine_search
from groundedvn.retrieval.rrf import reciprocal_rank_fusion
from groundedvn.settings import BaselineConfig

RetrievalMode = Literal["lexical", "dense", "hybrid"]


class InMemoryDenseIndex:
    """Ephemeral dense index for evaluation when Qdrant is unavailable."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[list[Chunk], list[list[float]]]] = {}

    def write(self, index_version: str, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        self._data[index_version] = (chunks, vectors)

    def search(
        self,
        request: DenseSearchRequest,
    ) -> list[SearchHit]:
        packed = self._data.get(request.index_version)
        if packed is None:
            raise NotFoundError(f"dense index missing: {request.index_version}")
        chunks, vectors = packed
        kept_chunks: list[Chunk] = []
        kept_vectors: list[list[float]] = []
        for chunk, vector in zip(chunks, vectors, strict=True):
            if chunk.workspace_id != request.workspace_id:
                continue
            if (
                request.filters.document_ids
                and chunk.document_id not in request.filters.document_ids
            ):
                continue
            if (
                request.filters.revision_ids
                and chunk.revision_id not in request.filters.revision_ids
            ):
                continue
            if request.filters.languages and chunk.language not in request.filters.languages:
                continue
            kept_chunks.append(chunk)
            kept_vectors.append(vector)
        ranked = cosine_search(
            request.query_vector,
            chunk_ids=[c.chunk_id for c in kept_chunks],
            vectors=kept_vectors,
            limit=request.limit,
        )
        by_id = {c.chunk_id: c for c in kept_chunks}
        hits: list[SearchHit] = []
        for chunk_id, _score, rank in ranked:
            chunk = by_id[chunk_id]
            hits.append(
                SearchHit(
                    chunk_id=chunk.chunk_id,
                    document_id=chunk.document_id,
                    revision_id=chunk.revision_id,
                    index_version=request.index_version,
                    title=chunk.title,
                    source_ref=chunk.source_ref,
                    public_source_url=chunk.public_source_url,
                    text=chunk.text,
                    page=chunk.page,
                    source_char_start=chunk.source_char_start,
                    source_char_end=chunk.source_char_end,
                    lexical_rank=None,
                    dense_rank=rank,
                    fused_rank=rank,
                    rerank_score=None,
                )
            )
        return hits

    def purge(self, workspace_id: str, revision_id: str) -> int:
        residue = 0
        for index_version, (chunks, vectors) in list(self._data.items()):
            kept_c: list[Chunk] = []
            kept_v: list[list[float]] = []
            for chunk, vector in zip(chunks, vectors, strict=True):
                if chunk.workspace_id == workspace_id and chunk.revision_id == revision_id:
                    continue
                kept_c.append(chunk)
                kept_v.append(vector)
            self._data[index_version] = (kept_c, kept_v)
            residue += sum(
                1 for c in kept_c if c.workspace_id == workspace_id and c.revision_id == revision_id
            )
        return residue

    def drop(self, index_version: str) -> None:
        self._data.pop(index_version, None)


class HybridIndexFacade:
    """Writes verified snapshots to SQLite (+ optional Qdrant/in-memory dense)."""

    def __init__(
        self,
        *,
        metadata: SqliteStore,
        encoder: EmbeddingEncoder | None = None,
        qdrant: QdrantIndexStore | None = None,
        memory_dense: InMemoryDenseIndex | None = None,
        config: BaselineConfig,
    ) -> None:
        self.metadata = metadata
        self.encoder = encoder
        self.qdrant = qdrant
        self.memory_dense = memory_dense or InMemoryDenseIndex()
        self.config = config

    async def write_complete_staging_snapshot(
        self,
        manifest: IndexManifest,
        chunks: list[Chunk],
    ) -> None:
        await self.metadata.write_complete_staging_snapshot(manifest, chunks)
        if self.encoder is None:
            return
        vectors = self.encoder.embed_documents([c.text for c in chunks]) if chunks else []
        self.memory_dense.write(manifest.index_version, chunks, vectors)
        if self.qdrant is not None:
            dense_manifest = manifest.model_copy(
                update={
                    "dense_model_id": self.encoder.model_id,
                    "dense_model_revision": self.encoder.model_revision,
                    "dense_dimension": self.encoder.dimension,
                    "physical_collection": self.qdrant._collection_name(manifest.index_version),
                }
            )
            await self.qdrant.write_complete_staging_snapshot(dense_manifest, chunks)

    async def verify(self, index_version: str) -> IndexVerification:
        verification = await self.metadata.verify(index_version)
        if not verification.passed:
            return verification
        if self.qdrant is not None and self.encoder is not None:
            dense_v = await self.qdrant.verify(index_version)
            if not dense_v.passed:
                return dense_v
        return verification

    async def drop_failed_staging(self, index_version: str) -> None:
        self.memory_dense.drop(index_version)
        if self.qdrant is not None:
            self.qdrant.drop_staging(index_version)


class HybridQueryService:
    def __init__(
        self,
        *,
        metadata: SqliteStore,
        config: BaselineConfig,
        encoder: EmbeddingEncoder | None = None,
        qdrant: QdrantIndexStore | None = None,
        memory_dense: InMemoryDenseIndex | None = None,
        mode: RetrievalMode | None = None,
    ) -> None:
        self.metadata = metadata
        self.config = config
        self.encoder = encoder
        self.qdrant = qdrant
        self.memory_dense = memory_dense or InMemoryDenseIndex()
        self.mode: RetrievalMode = mode or config.retrieval_mode

    async def search(
        self,
        request: SearchRequest,
        *,
        workspace_id: str | None = None,
        mode: RetrievalMode | None = None,
    ) -> SearchResponse:
        workspace_id = workspace_id or self.config.workspace.workspace_id
        index_version = await self.metadata.get_active_index_version(workspace_id)
        if index_version is None:
            raise NotFoundError("no active index for workspace")
        active_mode = mode or self.mode
        timings: dict[str, float] = {}
        channel_limit = self.config.fusion.channel_limit
        fused_limit = min(request.limit, self.config.fusion.fused_limit)

        lexical_hits: list[SearchHit] = []
        dense_hits: list[SearchHit] = []

        if active_mode in {"lexical", "hybrid"}:
            t0 = time.perf_counter()
            lexical_hits = await self.metadata.search_sparse(
                SparseSearchRequest(
                    workspace_id=workspace_id,
                    index_version=index_version,
                    query_text=request.query,
                    filters=request.filters,
                    limit=channel_limit if active_mode == "hybrid" else request.limit,
                )
            )
            timings["lexical_ms"] = (time.perf_counter() - t0) * 1000.0

        if active_mode in {"dense", "hybrid"}:
            if self.encoder is None:
                raise ConfigurationError("dense encoder required for dense/hybrid search")
            t0 = time.perf_counter()
            query_vector = self.encoder.embed_query(request.query)
            dense_req = DenseSearchRequest(
                workspace_id=workspace_id,
                index_version=index_version,
                query_vector=query_vector,
                filters=request.filters,
                limit=channel_limit if active_mode == "hybrid" else request.limit,
            )
            if self.qdrant is not None:
                try:
                    dense_hits = await self.qdrant.search_dense(dense_req)
                except NotFoundError:
                    dense_hits = self.memory_dense.search(dense_req)
            else:
                dense_hits = self.memory_dense.search(dense_req)
            timings["dense_ms"] = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        if active_mode == "lexical":
            hits = lexical_hits[: request.limit]
        elif active_mode == "dense":
            hits = dense_hits[: request.limit]
        else:
            hits = reciprocal_rank_fusion(
                lexical_hits,
                dense_hits,
                k=self.config.fusion.k,
                limit=fused_limit,
            )[: request.limit]
        timings["fusion_ms"] = (time.perf_counter() - t0) * 1000.0

        return SearchResponse(
            request_id=new_ulid("req"),
            hits=hits,
            index_version=index_version,
            pipeline_version=self.config.pipeline_version,
            timings_ms=timings,
        )
