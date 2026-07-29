"""Bounded context selection with duplicate suppression."""

from __future__ import annotations

from groundedvn.domain.models import SearchHit
from groundedvn.ingestion.normalize import normalize_text


def select_context(
    hits: list[SearchHit],
    *,
    max_evidence: int = 6,
    max_chars: int = 6000,
) -> list[SearchHit]:
    """Keep top unique chunks by document+normalized-text fingerprint within budgets."""

    selected: list[SearchHit] = []
    seen_chunk: set[str] = set()
    seen_fp: set[str] = set()
    used_chars = 0
    for hit in hits:
        if hit.chunk_id in seen_chunk:
            continue
        text = normalize_text(hit.text)
        fp = f"{hit.document_id}|{text[:240]}"
        if fp in seen_fp:
            continue
        if selected and used_chars + len(text) > max_chars:
            continue
        selected.append(hit)
        seen_chunk.add(hit.chunk_id)
        seen_fp.add(fp)
        used_chars += len(text)
        if len(selected) >= max_evidence:
            break
    return selected
