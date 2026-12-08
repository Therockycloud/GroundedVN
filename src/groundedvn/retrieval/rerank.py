"""Cross-encoder and deterministic fake rerankers."""

from __future__ import annotations

import re
from typing import Any

from groundedvn.domain.models import SearchHit

_TOKEN = re.compile(r"\w+", re.UNICODE)


def _overlap_score(query: str, text: str) -> float:
    q = set(_TOKEN.findall(query.lower()))
    d = set(_TOKEN.findall(text.lower()))
    if not q:
        return 0.0
    return len(q & d) / float(len(q))


class FakeReranker:
    """Deterministic token-overlap reranker for contracts and offline fallback."""

    model_id = "groundedvn-fake-reranker-v1"
    model_revision = "deterministic"

    def score_pairs(self, query: str, texts: list[str]) -> list[float]:
        return [_overlap_score(query, t) for t in texts]

    async def rerank(self, query: str, hits: list[SearchHit], limit: int) -> list[SearchHit]:
        scored: list[tuple[float, SearchHit]] = []
        for hit in hits:
            scored.append((_overlap_score(query, hit.text), hit))
        scored.sort(key=lambda item: (-item[0], item[1].fused_rank, item[1].chunk_id))
        out: list[SearchHit] = []
        for rank, (score, hit) in enumerate(scored[:limit], start=1):
            out.append(hit.model_copy(update={"fused_rank": rank, "rerank_score": float(score)}))
        return out


class CrossEncoderReranker:
    """Sentence-Transformers cross-encoder reranker (local only)."""

    def __init__(
        self,
        *,
        model_id: str,
        model_revision: str,
        max_length: int = 512,
    ) -> None:
        from sentence_transformers import CrossEncoder

        self.model_id = model_id
        self.model_revision = model_revision
        self._model: Any = CrossEncoder(
            model_id,
            revision=model_revision,
            max_length=max_length,
            trust_remote_code=False,
        )

    def score_pairs(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        return [float(s) for s in self._model.predict([(query, t) for t in texts])]

    async def rerank(self, query: str, hits: list[SearchHit], limit: int) -> list[SearchHit]:
        if not hits:
            return []
        pairs = [(query, hit.text) for hit in hits]
        scores = self._model.predict(pairs)
        ranked = sorted(
            zip(hits, scores, strict=True),
            key=lambda item: (-float(item[1]), item[0].fused_rank, item[0].chunk_id),
        )
        out: list[SearchHit] = []
        for rank, (hit, score) in enumerate(ranked[:limit], start=1):
            out.append(hit.model_copy(update={"fused_rank": rank, "rerank_score": float(score)}))
        return out


def build_reranker(
    *,
    enabled: bool,
    model_id: str | None,
    model_revision: str | None,
    prefer_fake: bool = False,
) -> FakeReranker | CrossEncoderReranker | None:
    if not enabled:
        return None
    if prefer_fake or not model_id or not model_revision:
        return FakeReranker()
    try:
        return CrossEncoderReranker(model_id=model_id, model_revision=model_revision)
    except Exception:
        return FakeReranker()
