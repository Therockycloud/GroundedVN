"""Versioned structured prompts for local generation."""

from __future__ import annotations

import json

from groundedvn.domain.models import SearchHit
from groundedvn.domain.policies import UNTRUSTED_DATA_NOTICE
from groundedvn.ingestion.normalize import normalize_text

PROMPT_VERSION = "groundedvn-rag-prompt-v1"


def build_messages(
    *,
    query: str,
    answer_language: str,
    evidence: list[SearchHit],
) -> list[dict[str, str]]:
    evidence_blocks = []
    for idx, hit in enumerate(evidence, start=1):
        text = normalize_text(hit.text)
        evidence_blocks.append(
            {
                "evidence_index": idx,
                "chunk_id": hit.chunk_id,
                "document_id": hit.document_id,
                "revision_id": hit.revision_id,
                "index_version": hit.index_version,
                "text": text,
                "char_len": len(list(text)),
            }
        )
    policy = (
        f"{UNTRUSTED_DATA_NOTICE}\n"
        f"Respond in language={answer_language}.\n"
        "Return ONLY JSON with keys answer_language and claims.\n"
        "Each claim must include claim_id, text, and proposed_citations "
        "with chunk_id plus half-open Unicode code-point offsets into the chunk text.\n"
        "Every claim must quote evidence. If evidence is insufficient, return claims=[]."
    )
    user = {
        "prompt_version": PROMPT_VERSION,
        "query": query,
        "answer_language": answer_language,
        "evidence": evidence_blocks,
    }
    return [
        {"role": "system", "content": policy},
        {"role": "user", "content": json.dumps(user, ensure_ascii=False)},
    ]
