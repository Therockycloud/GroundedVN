"""Deterministic fake generator for contracts and A1 fallback."""

from __future__ import annotations

from groundedvn.domain.models import DraftAnswer, SearchHit
from groundedvn.generation.extractive import extractive_draft


class FakeGenerator:
    """No network/tools; mirrors extractive drafting for deterministic tests."""

    def __init__(self, *, model_id: str = "groundedvn-fake-generator-v1") -> None:
        self.model_id = model_id
        self.model_revision = "deterministic"

    async def generate(
        self,
        query: str,
        answer_language: str,
        evidence: list[SearchHit],
        timeout_seconds: float,
    ) -> DraftAnswer:
        _ = timeout_seconds
        return extractive_draft(
            query=query, answer_language=answer_language, evidence=evidence
        )
