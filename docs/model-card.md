# GroundedVN Model Card (Stage 2A)

## Intended use

Local-first Vietnamese/English grounded retrieval and extractive answering over
operator-supplied Harbor Robotics–style documents. Development selection only;
no sealed test evaluation in this card.

## Selected configuration (Stage 2A)

| Component | Selection | Notes |
|---|---|---|
| Retriever | **R0** BM25 (`groundedvn-bm25-v1`) | R3 measured; failed promotion gate |
| Reranker | Not selected | Candidate CE pinned but rejected |
| Answer | **A0** extractive | A1 local generator failed §13.2.1 gates |
| Prompt | `groundedvn-rag-prompt-v1` | Used for A1 experiment only |

## Candidates measured

- Embedding (Stage 1 carry-forward): `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` @ `e8f8c211226b894fcb81acc59f3b34ba3efd5f42`
- Reranker candidate: `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` @ `1427fd652930e4ba29e8149678df786c240d8825`
- Generator candidate: Ollama `qwen2.5:1.5b` Q4_K_M digest `65ec06548149` (loopback only)

## Data

- Pack: `groundedvn-bilingual-v1-dev`
- 40 documents / 72 approved development cases
- License: CC BY 4.0 project-authored text
- Review: single-author bilingual (`pham-hoang-hai`)
- Test split: **absent / default-deny** until pipeline freeze + human sealing

## Evaluation summary

See `docs/adr/0003-reranker-selection.md` and `docs/adr/0004-generator-selection.md`.
Runtime validates citation structure only; semantic support is offline/heuristic
pending human review.

## Safety

- Generator has no tools, shell, network fetch, or DB mutation.
- Retrieved text and user input treated as untrusted data.
- Cloud/remote Ollama endpoints forbidden on the Stage 2A default path.
- Adversarial successes on A0 are recorded; injection is **not** claimed solved.

## Limitations

- Synthetic corpus; single-author review.
- A0 abstention F1 on development unanswerable/adversarial slices is weak.
- A1 with 1.5B local model did not meet citation/claim/latency gates.
