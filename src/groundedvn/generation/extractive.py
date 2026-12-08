"""A0 extractive evidence baseline (no generator)."""

from __future__ import annotations

import re
from collections.abc import Callable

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


_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")
_TOKEN = re.compile(r"\w+", re.UNICODE)


def _tokens(text: str) -> set[str]:
    return {t for t in _TOKEN.findall(text.lower()) if len(t) > 1}


def _best_sentence(text: str, query: str) -> tuple[int, int] | None:
    """Span of the sentence sharing the most query tokens (None if no overlap)."""

    q_tokens = _tokens(query)
    best: tuple[int, int] | None = None
    best_score = 0
    for start, end in _segments(text):
        score = len(q_tokens & _tokens(text[start:end]))
        if score > best_score:
            best_score, best = score, (start, end)
    return best


_QUESTION_PREFIX = re.compile(r"^(hỏi|q)\s*:", re.IGNORECASE)


def _segments(text: str) -> list[tuple[int, int]]:
    """Sentence/line spans, skipping Markdown headings; an FAQ question line is merged
    with the line that answers it."""

    spans: list[tuple[int, int]] = []
    start = 0
    for match in [*_SENTENCE_END.finditer(text), None]:
        end = match.start() if match else len(text)
        segment = text[start:end]
        stripped = segment.strip()
        if stripped and not stripped.startswith("#"):
            lead = len(segment) - len(segment.lstrip())
            spans.append((start + lead, start + lead + len(stripped)))
        if match:
            start = match.end()
    merged: list[tuple[int, int]] = []
    i = 0
    while i < len(spans):
        s0, e0 = spans[i]
        if _QUESTION_PREFIX.match(text[s0:e0]) and i + 1 < len(spans):
            merged.append((s0, spans[i + 1][1]))
            i += 2
            continue
        merged.append((s0, e0))
        i += 1
    return merged


SentenceScorer = Callable[[str, list[str]], list[float]]


def _scored_choice(
    query: str, evidence: list[SearchHit], scorer: SentenceScorer, max_hits: int = 3
) -> tuple[SearchHit, int, int, float] | None:
    candidates: list[tuple[SearchHit, int, int]] = []
    for hit in evidence[:max_hits]:
        text = normalize_text(hit.text)
        candidates.extend((hit, s, e) for s, e in _segments(text))
    if not candidates:
        return None
    scores = scorer(query, [normalize_text(h.text)[s:e] for h, s, e in candidates])
    best = max(range(len(candidates)), key=lambda i: scores[i])
    hit, s, e = candidates[best]
    return hit, s, e, scores[best]


def extractive_draft(
    *,
    query: str,
    answer_language: str,
    evidence: list[SearchHit],
    scorer: SentenceScorer | None = None,
    min_score: float | None = None,
) -> DraftAnswer:
    """Quote one sentence from the evidence.

    With a scorer (cross-encoder), every sentence of the top hits is scored against the
    query and the best one is quoted; below ``min_score`` no claim is returned (abstain).
    Without a scorer, the sentence of the top hit with the most query tokens is used.
    """

    lang = "vi" if answer_language == "vi" else "en"
    if not evidence:
        return DraftAnswer(answer_language=lang, claims=[])
    hit = evidence[0]
    text = normalize_text(hit.text)
    choice = _scored_choice(query, evidence, scorer) if scorer is not None else None
    if choice is not None:
        hit, start, end, score = choice
        text = normalize_text(hit.text)
        if min_score is not None and score < min_score:
            return DraftAnswer(answer_language=lang, claims=[])
    else:
        span = _best_sentence(text, query)
        start, end = span if span else _best_quote_window(hit.text, query)
    quote = text[start:end].strip()
    claim_text = quote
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
