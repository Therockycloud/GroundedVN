"""Retriever and related Stage 0 port signatures."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict

from groundedvn.domain.models import SearchFilters, SearchHit, SearchRequest


class SparseSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    index_version: str
    query_text: str
    filters: SearchFilters
    limit: int


class DenseSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    index_version: str
    query_vector: list[float]
    filters: SearchFilters
    limit: int


class Retriever(Protocol):
    async def search(self, request: SearchRequest, workspace_id: str) -> list[SearchHit]: ...


class Reranker(Protocol):
    async def rerank(self, query: str, hits: list[SearchHit], limit: int) -> list[SearchHit]: ...
