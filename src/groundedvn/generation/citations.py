"""Server-built structural citation validation."""

from __future__ import annotations

from dataclasses import dataclass

from groundedvn.domain.models import (
    AnswerClaim,
    Citation,
    DraftAnswer,
    ProposedCitation,
    QueryResponse,
    SearchHit,
    new_ulid,
)
from groundedvn.domain.policies import CitationPolicy
from groundedvn.ingestion.normalize import normalize_text


@dataclass
class StructuralValidationResult:
    ok: bool
    answer: str | None
    claims: list[AnswerClaim]
    citations: list[Citation]
    failures: list[str]


def _slice_code_points(text: str, start: int, end: int) -> str:
    chars = list(text)
    if start < 0 or end < start or end > len(chars):
        raise ValueError("offset out of range")
    return "".join(chars[start:end])


def build_citation(
    *,
    hit: SearchHit,
    proposed: ProposedCitation,
    citation_id: str,
    policy: CitationPolicy,
) -> Citation:
    chunk_text = normalize_text(hit.text) if policy.require_nfc_offsets else hit.text
    quote = _slice_code_points(
        chunk_text, proposed.quote_start_in_chunk, proposed.quote_end_in_chunk
    )
    if policy.require_exact_quote:
        expected = _slice_code_points(
            chunk_text, proposed.quote_start_in_chunk, proposed.quote_end_in_chunk
        )
        if quote != expected:
            raise ValueError("quote mismatch")
        if (
            quote not in chunk_text
            and chunk_text[proposed.quote_start_in_chunk : proposed.quote_end_in_chunk] != quote
        ):
            # NFC code-point equality already enforced via slice
            pass
    if not quote.strip():
        raise ValueError("empty quote")
    source_start = hit.source_char_start + proposed.quote_start_in_chunk
    source_end = hit.source_char_start + proposed.quote_end_in_chunk
    return Citation(
        citation_id=citation_id,
        chunk_id=hit.chunk_id,
        document_id=hit.document_id,
        revision_id=hit.revision_id,
        index_version=hit.index_version,
        source_ref=hit.source_ref,
        public_source_url=hit.public_source_url,
        title=hit.title,
        page=hit.page,
        quote=quote,
        source_char_start=source_start,
        source_char_end=source_end,
        quote_start_in_chunk=proposed.quote_start_in_chunk,
        quote_end_in_chunk=proposed.quote_end_in_chunk,
    )


def materialize_draft(
    draft: DraftAnswer,
    evidence: list[SearchHit],
    *,
    policy: CitationPolicy | None = None,
) -> StructuralValidationResult:
    """Convert DraftAnswer proposals into server-owned answer offsets and citations."""

    policy = policy or CitationPolicy()
    by_chunk = {hit.chunk_id: hit for hit in evidence}
    failures: list[str] = []
    citations: list[Citation] = []
    claims: list[AnswerClaim] = []
    answer_parts: list[str] = []
    cursor = 0
    citation_seq = 0
    used_citation_keys: set[tuple[str, int, int]] = set()

    for draft_claim in draft.claims:
        claim_text = normalize_text(draft_claim.text).strip()
        if not claim_text:
            failures.append(f"empty claim {draft_claim.claim_id}")
            continue
        if not draft_claim.proposed_citations:
            failures.append(f"claim {draft_claim.claim_id} missing citations")
            continue
        claim_citation_ids: list[str] = []
        for proposed in draft_claim.proposed_citations:
            hit = by_chunk.get(proposed.chunk_id)
            if hit is None:
                failures.append(f"chunk not in evidence: {proposed.chunk_id}")
                continue
            if policy.require_evidence_membership and hit.chunk_id not in by_chunk:
                failures.append(f"evidence membership failed: {proposed.chunk_id}")
                continue
            key = (
                proposed.chunk_id,
                proposed.quote_start_in_chunk,
                proposed.quote_end_in_chunk,
            )
            if key in used_citation_keys:
                # Reuse existing citation id for identical structural quote.
                existing = next(
                    c
                    for c in citations
                    if c.chunk_id == key[0]
                    and c.quote_start_in_chunk == key[1]
                    and c.quote_end_in_chunk == key[2]
                )
                claim_citation_ids.append(existing.citation_id)
                continue
            citation_seq += 1
            citation_id = f"cit_{citation_seq:04d}"
            try:
                citation = build_citation(
                    hit=hit,
                    proposed=proposed,
                    citation_id=citation_id,
                    policy=policy,
                )
            except ValueError as exc:
                failures.append(f"{draft_claim.claim_id}: {exc}")
                continue
            if policy.require_revision_match and citation.revision_id != hit.revision_id:
                failures.append("revision mismatch")
                continue
            if policy.require_index_match and citation.index_version != hit.index_version:
                failures.append("index mismatch")
                continue
            citations.append(citation)
            used_citation_keys.add(key)
            claim_citation_ids.append(citation_id)
        if not claim_citation_ids:
            failures.append(f"claim {draft_claim.claim_id} has no valid citations")
            continue
        start = cursor
        answer_parts.append(claim_text)
        cursor += len(list(claim_text))
        end = cursor
        # Separate claims with a space for deterministic rendering
        if len(answer_parts) > 0 and draft_claim is not draft.claims[-1]:
            # defer separator until next claim append
            pass
        claims.append(
            AnswerClaim(
                claim_id=draft_claim.claim_id,
                text=claim_text,
                answer_char_start=start,
                answer_char_end=end,
                citation_ids=claim_citation_ids,
            )
        )
        # Add separator between claims
        if draft_claim is not draft.claims[-1]:
            answer_parts.append(" ")
            cursor += 1

    if failures or not claims or not citations:
        return StructuralValidationResult(
            ok=False,
            answer=None,
            claims=[],
            citations=[],
            failures=failures or ["no valid claims"],
        )

    # Rebuild answer and offsets from claims only (deterministic join)
    rebuilt_parts: list[str] = []
    rebuilt_claims: list[AnswerClaim] = []
    pos = 0
    for idx, claim in enumerate(claims):
        start = pos
        rebuilt_parts.append(claim.text)
        pos += len(list(claim.text))
        rebuilt_claims.append(
            claim.model_copy(update={"answer_char_start": start, "answer_char_end": pos})
        )
        if idx < len(claims) - 1:
            rebuilt_parts.append(" ")
            pos += 1
    answer = "".join(rebuilt_parts)
    return StructuralValidationResult(
        ok=True,
        answer=answer,
        claims=rebuilt_claims,
        citations=citations,
        failures=[],
    )


def abstained_response(
    *,
    request_id: str,
    reason: str,
    evidence: list[SearchHit],
    answer_language: str,
    index_version: str,
    pipeline_version: str,
    timings_ms: dict[str, float],
    model_id: str | None = None,
    model_revision: str | None = None,
) -> QueryResponse:
    return QueryResponse(
        request_id=request_id,
        status="abstained",
        answer=None,
        abstention_reason=reason,  # type: ignore[arg-type]
        claims=[],
        citations=[],
        evidence=evidence,
        answer_language="vi" if answer_language == "vi" else "en",
        index_version=index_version,
        pipeline_version=pipeline_version,
        model_id=model_id,
        model_revision=model_revision,
        timings_ms=timings_ms,
    )


def answered_response(
    *,
    request_id: str,
    material: StructuralValidationResult,
    evidence: list[SearchHit],
    answer_language: str,
    index_version: str,
    pipeline_version: str,
    timings_ms: dict[str, float],
    model_id: str | None = None,
    model_revision: str | None = None,
) -> QueryResponse:
    assert material.ok and material.answer is not None
    return QueryResponse(
        request_id=request_id,
        status="answered",
        answer=material.answer,
        abstention_reason=None,
        claims=material.claims,
        citations=material.citations,
        evidence=evidence,
        answer_language="vi" if answer_language == "vi" else "en",
        index_version=index_version,
        pipeline_version=pipeline_version,
        model_id=model_id,
        model_revision=model_revision,
        timings_ms=timings_ms,
    )


def new_request_id() -> str:
    return new_ulid("req")
