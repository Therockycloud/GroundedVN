"""A0 extractive evidence baseline (no generator)."""

from __future__ import annotations

from groundedvn.domain.models import DraftAnswer, DraftClaim, ProposedCitation, SearchHit
from groundedvn.ingestion.normalize import normalize_text


def _best_quote_window(text: str, query: str, *, max_len: int = 180) -> tuple[int, int]:
    chars = list(normalize_text(text))
    if not chars:
        return 0, 0
    q_tokens = [t for t in query.lower().split() if t]
    best = (0, min(len(chars), max_len))
    best_score = -1
    window = min(len(chars), max_len)
    step = max(1, window // 8)
    for start in range(0, max(1, len(chars) - window + 1), step):
        end = start + window
        snippet = "".join(chars[start:end]).lower()
        score = sum(1 for t in q_tokens if t in snippet)
        if score > best_score:
            best_score = score
            best = (start, end)
    # shrink to sentence-ish bounds when possible
    start, end = best
    while start < end and chars[start].isspace():
        start += 1
    while end > start and chars[end - 1].isspace():
        end -= 1
    if end - start < 12:
        end = min(len(chars), start + min(max_len, len(chars) - start))
    return start, end


def extractive_draft(
    *,
    query: str,
    answer_language: str,
    evidence: list[SearchHit],
) -> DraftAnswer:
    if not evidence:
        return DraftAnswer(answer_language="vi" if answer_language == "vi" else "en", claims=[])
    hit = evidence[0]
    start, end = _best_quote_window(hit.text, query)
    quote = "".join(list(normalize_text(hit.text))[start:end]).strip()
    claim_text = quote
    lang = "vi" if answer_language == "vi" else "en"
    return DraftAnswer(
        answer_language=lang,
        claims=[
            DraftClaim(
                claim_id="clm_extract_1",
                text=claim_text,
                proposed_citations=[
                    ProposedCitation(
                        chunk_id=hit.chunk_id,
                        quote_start_in_chunk=start,
                        quote_end_in_chunk=end,
                    )
                ],
            )
        ],
    )
