"""Query / search / answer application service (Stage 2A)."""

from __future__ import annotations

import time
from typing import Any, Literal

from groundedvn.adapters.qdrant import QdrantIndexStore
from groundedvn.adapters.sqlite import SqliteStore
from groundedvn.domain.models import (
    QueryRequest,
    QueryResponse,
    SearchRequest,
    SearchResponse,
    new_ulid,
)
from groundedvn.domain.policies import EvidencePolicy
from groundedvn.generation.abstention import decide_abstention
from groundedvn.generation.citations import (
    abstained_response,
    answered_response,
    materialize_draft,
)
from groundedvn.generation.extractive import extractive_draft
from groundedvn.generation.fake import FakeGenerator
from groundedvn.generation.ollama import OllamaGenerator
from groundedvn.ports.generation import Generator
from groundedvn.retrieval.context import select_context
from groundedvn.retrieval.dense import EmbeddingEncoder
from groundedvn.retrieval.hybrid import HybridQueryService, InMemoryDenseIndex, RetrievalMode
from groundedvn.retrieval.rerank import build_reranker
from groundedvn.settings import BaselineConfig

AnswerMode = Literal["extractive", "local"]


class QueryService:
    """Search plus optional Stage 2A answer path with structural citations."""

    def __init__(
        self,
        *,
        metadata: SqliteStore,
        config: BaselineConfig,
        encoder: EmbeddingEncoder | None = None,
        qdrant: QdrantIndexStore | None = None,
        memory_dense: InMemoryDenseIndex | None = None,
        mode: RetrievalMode | None = None,
        reranker: Any | None = None,
        generator: Generator | None = None,
    ) -> None:
        self.config = config
        self._hybrid = HybridQueryService(
            metadata=metadata,
            config=config,
            encoder=encoder,
            qdrant=qdrant,
            memory_dense=memory_dense,
            mode=mode,
        )
        if reranker is not None:
            self._reranker = reranker
        else:
            self._reranker = build_reranker(
                enabled=config.reranker.enabled,
                model_id=config.reranker.model_id,
                model_revision=config.reranker.model_revision,
                prefer_fake=config.reranker.prefer_fake,
            )
        self._generator = generator

    def _resolve_generator(self) -> Generator | None:
        if self._generator is not None:
            return self._generator
        gen = self.config.generation
        if gen.mode == "off":
            return None
        if gen.adapter == "fake" or gen.mode == "extractive":
            return FakeGenerator()
        if gen.adapter == "ollama":
            if gen.allow_cloud:
                raise ValueError("cloud generation is forbidden for Stage 2A default path")
            if not gen.model_id:
                return FakeGenerator()
            return OllamaGenerator(
                model_id=gen.model_id,
                model_revision=gen.model_revision,
                base_url=gen.base_url,
            )
        return FakeGenerator()

    async def search(
        self,
        request: SearchRequest,
        *,
        workspace_id: str | None = None,
        mode: RetrievalMode | None = None,
        apply_rerank: bool | None = None,
    ) -> SearchResponse:
        response = await self._hybrid.search(request, workspace_id=workspace_id, mode=mode)
        should_rerank = self.config.reranker.enabled if apply_rerank is None else apply_rerank
        if not should_rerank or self._reranker is None or not response.hits:
            return response
        t0 = time.perf_counter()
        limit = min(request.limit, self.config.reranker.candidate_limit)
        reranked = await self._reranker.rerank(request.query, response.hits, limit)
        timings = dict(response.timings_ms)
        timings["rerank_ms"] = (time.perf_counter() - t0) * 1000.0
        return response.model_copy(update={"hits": reranked, "timings_ms": timings})

    async def answer(
        self,
        request: QueryRequest,
        *,
        workspace_id: str | None = None,
        mode: RetrievalMode | None = None,
        answer_mode: AnswerMode | None = None,
    ) -> QueryResponse:
        request_id = new_ulid("req")
        timings: dict[str, float] = {}
        search_limit = max(
            request.limit,
            self.config.reranker.candidate_limit if self.config.reranker.enabled else request.limit,
        )
        search_req = SearchRequest(
            query=request.query,
            filters=request.filters,
            limit=search_limit,
            include_debug=request.include_debug,
        )
        t0 = time.perf_counter()
        search = await self.search(search_req, workspace_id=workspace_id, mode=mode)
        timings.update(search.timings_ms)
        timings["search_total_ms"] = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        evidence = select_context(
            search.hits,
            max_evidence=min(request.max_evidence, self.config.context.max_evidence),
            max_chars=self.config.context.max_chars,
        )
        timings["context_ms"] = (time.perf_counter() - t0) * 1000.0

        lang = request.answer_language
        if lang == "auto":
            # crude: prefer Vietnamese if query has Latin+diacritics uncommon patterns else en
            lang = "vi" if any(ord(c) > 127 for c in request.query) else "en"

        policy = EvidencePolicy(
            min_evidence_hits=self.config.abstention.min_evidence_hits,
            min_top_score=self.config.abstention.min_top_score,
            min_quote_code_points=self.config.abstention.min_quote_code_points,
            max_context_hits=self.config.context.max_evidence,
        )
        reason = decide_abstention(evidence, policy=policy)
        if reason is not None:
            return abstained_response(
                request_id=request_id,
                reason=reason,
                evidence=evidence,
                answer_language=lang,
                index_version=search.index_version,
                pipeline_version=self.config.pipeline_version,
                timings_ms=timings,
            )

        resolved_mode: AnswerMode = answer_mode or (
            "extractive" if self.config.generation.mode in {"off", "extractive"} else "local"
        )
        model_id: str | None = None
        model_revision: str | None = None
        t0 = time.perf_counter()
        try:
            if resolved_mode == "extractive":
                scorer = getattr(self._reranker, "score_pairs", None)
                draft = extractive_draft(
                    query=request.query,
                    answer_language=lang,
                    evidence=evidence,
                    scorer=scorer,
                    min_score=self.config.abstention.min_sentence_score,
                )
                if not draft.claims:
                    return abstained_response(
                        request_id=request_id,
                        reason="insufficient_evidence",
                        evidence=evidence,
                        answer_language=lang,
                        index_version=search.index_version,
                        pipeline_version=self.config.pipeline_version,
                        timings_ms=timings,
                    )
                model_id = "groundedvn-extractive-a0"
                model_revision = "deterministic"
            else:
                generator = self._resolve_generator()
                if generator is None:
                    return abstained_response(
                        request_id=request_id,
                        reason="upstream_unavailable",
                        evidence=evidence,
                        answer_language=lang,
                        index_version=search.index_version,
                        pipeline_version=self.config.pipeline_version,
                        timings_ms=timings,
                    )
                model_id = generator.model_id
                model_revision = generator.model_revision
                draft = await generator.generate(
                    request.query,
                    lang,
                    evidence,
                    self.config.generation.timeout_seconds,
                )
        except Exception:
            timings["generation_ms"] = (time.perf_counter() - t0) * 1000.0
            return abstained_response(
                request_id=request_id,
                reason="upstream_unavailable",
                evidence=evidence,
                answer_language=lang,
                index_version=search.index_version,
                pipeline_version=self.config.pipeline_version,
                timings_ms=timings,
                model_id=model_id,
                model_revision=model_revision,
            )
        timings["generation_ms"] = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        material = materialize_draft(draft, evidence)
        timings["citation_ms"] = (time.perf_counter() - t0) * 1000.0
        if not material.ok:
            return abstained_response(
                request_id=request_id,
                reason="citation_validation_failed",
                evidence=evidence,
                answer_language=lang,
                index_version=search.index_version,
                pipeline_version=self.config.pipeline_version,
                timings_ms=timings,
                model_id=model_id,
                model_revision=model_revision,
            )
        return answered_response(
            request_id=request_id,
            material=material,
            evidence=evidence,
            answer_language=lang,
            index_version=search.index_version,
            pipeline_version=self.config.pipeline_version,
            timings_ms=timings,
            model_id=model_id,
            model_revision=model_revision,
        )
