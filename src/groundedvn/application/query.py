"""Query / search application service."""

from __future__ import annotations

import time

from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.domain.errors import NotFoundError
from groundedvn.domain.models import SearchRequest, SearchResponse, new_ulid
from groundedvn.ports.retrieval import SparseSearchRequest
from groundedvn.settings import BaselineConfig


class QueryService:
    def __init__(self, *, metadata: SqliteStore, config: BaselineConfig) -> None:
        self.metadata = metadata
        self.config = config

    async def search(
        self,
        request: SearchRequest,
        *,
        workspace_id: str | None = None,
    ) -> SearchResponse:
        workspace_id = workspace_id or self.config.workspace.workspace_id
        index_version = await self.metadata.get_active_index_version(workspace_id)
        if index_version is None:
            raise NotFoundError("no active index for workspace")
        started = time.perf_counter()
        hits = await self.metadata.search_sparse(
            SparseSearchRequest(
                workspace_id=workspace_id,
                index_version=index_version,
                query_text=request.query,
                filters=request.filters,
                limit=request.limit,
            )
        )
        elapsed = (time.perf_counter() - started) * 1000.0
        return SearchResponse(
            request_id=new_ulid("req"),
            hits=hits,
            index_version=index_version,
            pipeline_version=self.config.pipeline_version,
            timings_ms={"lexical_ms": elapsed},
        )
