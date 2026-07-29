"""Generator protocol for Stage 2A."""

from __future__ import annotations

from typing import Protocol

from groundedvn.domain.models import DraftAnswer, SearchHit


class Generator(Protocol):
    model_id: str
    model_revision: str | None

    async def generate(
        self,
        query: str,
        answer_language: str,
        evidence: list[SearchHit],
        timeout_seconds: float,
    ) -> DraftAnswer: ...
