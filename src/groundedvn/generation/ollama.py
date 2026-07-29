"""Local Ollama generator adapter (loopback only; no tools/side effects)."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from groundedvn.domain.models import DraftAnswer, DraftClaim, ProposedCitation, SearchHit
from groundedvn.generation.prompts import PROMPT_VERSION, build_messages
from groundedvn.ingestion.normalize import normalize_text

_JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


class OllamaGenerator:
    """Calls local Ollama HTTP API. Cloud/remote hosts are rejected."""

    def __init__(
        self,
        *,
        model_id: str,
        model_revision: str | None = None,
        base_url: str = "http://127.0.0.1:11434",
    ) -> None:
        if "127.0.0.1" not in base_url and "localhost" not in base_url:
            raise ValueError("Ollama base_url must be loopback")
        if ":cloud" in model_id or model_id.endswith("-cloud"):
            raise ValueError("cloud/remote Ollama models are forbidden for Stage 2A default path")
        self.model_id = model_id
        self.model_revision = model_revision or "ollama-local"
        self.base_url = base_url.rstrip("/")
        self.prompt_version = PROMPT_VERSION

    def _post(self, path: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        req = Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(req, timeout=timeout) as resp:  # noqa: S310 — loopback only
            return json.loads(resp.read().decode("utf-8"))

    async def generate(
        self,
        query: str,
        answer_language: str,
        evidence: list[SearchHit],
        timeout_seconds: float,
    ) -> DraftAnswer:
        messages = build_messages(
            query=query, answer_language=answer_language, evidence=evidence
        )
        payload = {
            "model": self.model_id,
            "messages": messages,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0},
        }

        def _call() -> dict[str, Any]:
            return self._post("/api/chat", payload, timeout=timeout_seconds)

        try:
            raw = await asyncio.wait_for(asyncio.to_thread(_call), timeout=timeout_seconds)
        except (TimeoutError, URLError, OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"ollama unavailable: {exc}") from exc

        content = ""
        message = raw.get("message") or {}
        if isinstance(message, dict):
            content = str(message.get("content") or "")
        return parse_draft_answer(content, answer_language=answer_language, evidence=evidence)


def parse_draft_answer(
    content: str,
    *,
    answer_language: str,
    evidence: list[SearchHit],
) -> DraftAnswer:
    text = content.strip()
    match = _JSON_RE.search(text)
    if not match:
        raise ValueError("generator did not return JSON object")
    data = json.loads(match.group(0))
    lang = data.get("answer_language") or answer_language
    if lang not in {"vi", "en"}:
        lang = "vi" if answer_language == "vi" else "en"
    claims_raw = data.get("claims") or []
    by_chunk = {h.chunk_id: h for h in evidence}
    claims: list[DraftClaim] = []
    for idx, row in enumerate(claims_raw, start=1):
        if not isinstance(row, dict):
            continue
        claim_id = str(row.get("claim_id") or f"clm_gen_{idx}")
        claim_text = normalize_text(str(row.get("text") or "")).strip()
        props: list[ProposedCitation] = []
        for prop in row.get("proposed_citations") or []:
            if not isinstance(prop, dict):
                continue
            chunk_id = str(prop.get("chunk_id") or "")
            if chunk_id not in by_chunk:
                continue
            try:
                start = int(prop.get("quote_start_in_chunk"))
                end = int(prop.get("quote_end_in_chunk"))
            except (TypeError, ValueError):
                continue
            props.append(
                ProposedCitation(
                    chunk_id=chunk_id,
                    quote_start_in_chunk=start,
                    quote_end_in_chunk=end,
                )
            )
        if claim_text and props:
            claims.append(
                DraftClaim(claim_id=claim_id, text=claim_text, proposed_citations=props)
            )
    return DraftAnswer(answer_language=lang, claims=claims)
