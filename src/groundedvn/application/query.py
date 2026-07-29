"""Query / search application service (Stage 1 hybrid-capable)."""

from __future__ import annotations

from groundedvn.adapters.qdrant import QdrantIndexStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.domain.models import SearchRequest, SearchResponse
from groundedvn.retrieval.dense import EmbeddingEncoder
from groundedvn.retrieval.hybrid import HybridQueryService, InMemoryDenseIndex, RetrievalMode
from groundedvn.settings import BaselineConfig


class QueryService:
    """Thin wrapper preserving Stage 0 call sites while supporting R0/R1/R2."""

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
        self._hybrid = HybridQueryService(
            metadata=metadata,
            config=config,
            encoder=encoder,
            qdrant=qdrant,
            memory_dense=memory_dense,
            mode=mode,
        )

    async def search(
        self,
        request: SearchRequest,
        *,
        workspace_id: str | None = None,
        mode: RetrievalMode | None = None,
    ) -> SearchResponse:
        return await self._hybrid.search(request, workspace_id=workspace_id, mode=mode)
