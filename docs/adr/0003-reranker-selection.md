# ADR 0003 — Stage 2A reranker selection (R3)

## Status

Accepted for Stage 2A development evidence. **Selected retrieval remains `R0`
(lexical BM25).** R3 was measured and rejected under the pre-registered gate.

## Context

Stage 2A compares `R3` (hybrid RRF + multilingual cross-encoder reranker)
against the accepted Stage 1 incumbent `R0` on identical approved directional
development cases (48 ranking / 72 approved).

Registered candidate:

- `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` @
  `1427fd652930e4ba29e8149678df786c240d8825`
- candidate pool top 20, context later bounded to 6 for answers

Gate (same structure as Stage 1 §4.2/13.1; seed `20260728`):

- minimum absolute macro nDCG@10 delta +0.020
- bootstrap 95% CI lower bound for delta > 0
- max per-direction nDCG@10 regression 0.030
- max evidence-span Recall@10 regression 0.020
- candidate p95 ≤ min(2.0 s, 1.5 × incumbent p95)
- peak RSS ≤ 8 GiB; incremental RSS ≤ 2 GiB

## Evidence

Artifacts: `artifacts/private/evidence/stage-2a/reranker-results.json`,
`bootstrap.json`, `selected-config.yaml`.

| Pipeline | Macro nDCG@10 | Evidence-span Recall@10 | p95 latency (ms) | Peak RSS (GiB) |
|---|---:|---:|---:|---:|
| R0 BM25 | 0.6886 | 0.833 | ~0.91 | ~0.11 |
| R3 hybrid+CE | 0.8936 | 0.917 | ~164.3 | ~1.45 |

Quality delta favors R3, but **R3 fails** direction-regression and relative
latency checks against sub-millisecond R0 p95 (same binding pattern as Stage 1
R2). Fake reranker was **not** used.

## Decision

Keep **`R0`**. R3 remains a documented negative promotion result.

## Consequences

- Default search path stays lexical.
- Hybrid + reranker configs remain available for future re-registration with an
  explicit latency floor set **before** results.
- A1 experiments may still *measure* R3 retrieval but cannot promote it here.
