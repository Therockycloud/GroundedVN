# ADR 0002 — Stage 1 retrieval selection (R0/R1/R2)

## Status

Accepted for Stage 1 clean evidence. **Selected configuration: `R0` (lexical BM25).**

## Context

Stage 1 compares dense (`R1`) and RRF hybrid (`R2`) against the Stage 0
lexical incumbent (`R0`) on identical approved directional development cases,
using the exact section 4.2 / 13.1 gate registered before results were seen.

Registered gate (seed `20260728`, 10,000 paired direction-stratified bootstrap):

- minimum absolute macro nDCG@10 delta +0.020
- bootstrap 95% CI lower bound for delta > 0
- max per-direction nDCG@10 regression 0.030
- max evidence-span Recall@10 regression 0.020
- candidate p95 ≤ min(2.0 s, 1.5 × incumbent p95)
- peak RSS ≤ 8 GiB and incremental RSS ≤ 2 GiB

Dense candidate:
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` @
`e8f8c211226b894fcb81acc59f3b34ba3efd5f42`.

## Evidence

Clean-tree artifacts: `artifacts/private/evidence/stage-1-clean/` (private) and
sanitized packet `evidence/groundedvn-stage-1/` after seal.

| Pipeline | Macro nDCG@10 | Evidence-span Recall@10 | p95 latency (ms) | Peak RSS (GiB) |
|---|---:|---:|---:|---:|
| R0 BM25 | 0.7397 | 0.875 | ~0.96 | ~0.11 |
| R1 dense | 0.9261 | 1.000 | ~24.8 | ~1.17 |
| R2 RRF | 0.8552 | 1.000 | ~16.8 | ~1.64 |

Bootstrap vs R0 (72 approved / 48 ranking rows): R1 Δ≈+0.186 (CI lower > 0);
R2 Δ≈+0.115 (CI lower > 0). Quality deltas pass. **R1** fails the per-direction
nDCG regression limit (and the relative latency gate). **R2** passes direction
and recall guards but fails the relative latency gate because
`1.5 × R0_p95` ≈ 1.44 ms on this machine.

Scored approved cases: **72**. Pending drafts: **0**.

## Decision

Keep **`R0`** as the Stage 1 selected retriever under the pre-registered rule.
Dense and hybrid remain negative promotion results despite large nDCG gains.

Rollback option: remain on `configs/baseline.yaml` / BM25 analyzer
`groundedvn-bm25-v1`. Hybrid settings remain in `configs/hybrid.yaml` for a
future experiment that registers an explicit latency floor **before** results.

## Consequences

- Stage 1 API and Qdrant adapter ship; accepted scored configuration stays lexical.
- Qdrant Compose health verified on loopback during the clean seal run.
- A future latency-floor re-registration is required before dense/hybrid can win.
