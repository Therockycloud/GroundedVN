"""Unit tests for Stage 2A context, citations, abstention, and structured output."""

from __future__ import annotations

import pytest

from groundedvn.domain.models import DraftAnswer, DraftClaim, ProposedCitation, SearchHit
from groundedvn.generation.abstention import decide_abstention
from groundedvn.generation.citations import materialize_draft
from groundedvn.generation.extractive import extractive_draft
from groundedvn.generation.fake import FakeGenerator
from groundedvn.generation.ollama import OllamaGenerator, parse_draft_answer
from groundedvn.retrieval.context import select_context


def _hit(chunk_id: str, text: str, *, rank: int = 1) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        document_id="doc_01JGVN0AAA0000000000000001",
        revision_id="rev_01JGVN0BBB0000000000000001",
        index_version="idx_01JGVN0TEST000000000000001",
        title="t",
        source_ref="src",
        public_source_url=None,
        text=text,
        page=None,
        source_char_start=0,
        source_char_end=len(list(text)),
        lexical_rank=rank,
        dense_rank=None,
        fused_rank=rank,
        rerank_score=0.9,
    )


def test_context_bounds_and_duplicate_suppression() -> None:
    hits = [
        _hit("chk_" + "a" * 24, "alpha safety course within 48 hours " * 3, rank=1),
        _hit("chk_" + "b" * 24, "alpha safety course within 48 hours " * 3, rank=2),
        _hit("chk_" + "c" * 24, "beta unrelated cafeteria note", rank=3),
    ]
    # Force same document fingerprint collision on first two
    hits[1] = hits[1].model_copy(update={"document_id": hits[0].document_id})
    selected = select_context(hits, max_evidence=2, max_chars=5000)
    assert len(selected) <= 2
    assert selected[0].chunk_id == hits[0].chunk_id


def test_citation_mutation_rejected() -> None:
    hit = _hit("chk_" + "d" * 24, "Complete the safety course within the first 48 hours.")
    draft = DraftAnswer(
        answer_language="en",
        claims=[
            DraftClaim(
                claim_id="c1",
                text="Complete the safety course within the first 48 hours.",
                proposed_citations=[
                    ProposedCitation(
                        chunk_id=hit.chunk_id,
                        quote_start_in_chunk=0,
                        quote_end_in_chunk=5,
                    )
                ],
            )
        ],
    )
    # Mutate offsets to point outside / mismatch intended claim — still structurally
    # valid quote slice, but empty-ish; force invalid end < start via bad offsets
    bad = DraftAnswer(
        answer_language="en",
        claims=[
            DraftClaim(
                claim_id="c1",
                text="spoofed claim not in evidence",
                proposed_citations=[
                    ProposedCitation(
                        chunk_id="chk_" + "z" * 24,
                        quote_start_in_chunk=0,
                        quote_end_in_chunk=10,
                    )
                ],
            )
        ],
    )
    ok = materialize_draft(draft, [hit])
    assert ok.ok is True
    bad_result = materialize_draft(bad, [hit])
    assert bad_result.ok is False


def test_abstention_on_insufficient_evidence() -> None:
    assert decide_abstention([]) == "insufficient_evidence"
    hit = _hit("chk_" + "e" * 24, "short", rank=1)
    assert decide_abstention([hit]) == "insufficient_evidence"


@pytest.mark.asyncio
async def test_fake_generator_structured_output() -> None:
    gen = FakeGenerator()
    hit = _hit(
        "chk_" + "f" * 24,
        "Nhân viên mới phải hoàn tất khóa an toàn lao động trong 48 giờ đầu.",
    )
    draft = await gen.generate("bao lâu?", "vi", [hit], 5.0)
    assert draft.claims
    assert draft.claims[0].proposed_citations


def test_ollama_rejects_cloud_and_non_loopback() -> None:
    with pytest.raises(ValueError):
        OllamaGenerator(model_id="qwen2.5:1.5b", base_url="https://ollama.com")
    with pytest.raises(ValueError):
        OllamaGenerator(model_id="qwen3-coder-next:cloud")


def test_parse_draft_answer_json() -> None:
    hit = _hit("chk_" + "g" * 24, "Yellow key serial prefix is NA-YK.")
    content = (
        '{"answer_language":"en","claims":[{"claim_id":"c1","text":"Yellow key serial '
        'prefix is NA-YK.","proposed_citations":['
        f'{{"chunk_id":"{hit.chunk_id}","quote_start_in_chunk":0,'
        '"quote_end_in_chunk":34}]}]}'
    )
    draft = parse_draft_answer(content, answer_language="en", evidence=[hit])
    assert draft.claims[0].text.startswith("Yellow key")


def test_extractive_a0_draft() -> None:
    hit = _hit("chk_" + "h" * 24, "Required course code is SAFE-ORIENT-01.")
    draft = extractive_draft(query="course code", answer_language="en", evidence=[hit])
    assert draft.claims
    material = materialize_draft(draft, [hit])
    assert material.ok
    assert material.answer
    assert material.citations


def test_extractive_skips_headings_and_picks_sentence() -> None:
    text = "# Onboarding\n\nEffective: 2026-01-15\nRequired course code is SAFE-ORIENT-01.\n"
    hit = _hit("chk_" + "i" * 24, text)
    draft = extractive_draft(query="required course code", answer_language="en", evidence=[hit])
    assert draft.claims[0].text == "Required course code is SAFE-ORIENT-01."


def test_extractive_merges_faq_question_with_answer() -> None:
    text = "Hỏi: Tải trọng tối đa bao nhiêu?\nĐáp: 8 kg.\n"
    hit = _hit("chk_" + "j" * 24, text)
    draft = extractive_draft(query="tải trọng tối đa", answer_language="vi", evidence=[hit])
    assert draft.claims[0].text.endswith("Đáp: 8 kg.")


def test_extractive_scorer_below_floor_abstains() -> None:
    hit = _hit("chk_" + "k" * 24, "Required course code is SAFE-ORIENT-01.")

    def scorer(_q: str, texts: list[str]) -> list[float]:
        return [-5.0 for _ in texts]

    draft = extractive_draft(
        query="stock price", answer_language="en", evidence=[hit], scorer=scorer, min_score=-1.0
    )
    assert draft.claims == []
