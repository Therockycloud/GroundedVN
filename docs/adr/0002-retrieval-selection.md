# ADR 0002 — Stage 1 retrieval selection (R0/R1/R2)

## Status

Accepted for Stage 1 candidate evidence. **Selected configuration: `R0` (lexical BM25).**

## Context

Stage 1 must compare dense (`R1`) and RRF hybrid (`R2`) against the Stage 0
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

Raw artifacts: `artifacts/private/evidence/stage-1/`.

| Pipeline | Macro nDCG@10 | Evidence-span Recall@10 | p95 latency (ms) | Peak RSS (GiB) |
|---|---:|---:|---:|---:|
| R0 BM25 | 0.7118 | 0.875 | ~1.1 | ~0.11 |
| R1 dense | 0.9484 | 1.000 | ~24.9 | ~1.2 |
| R2 RRF | 0.8304 | 1.000 | ~16.9 | ~1.6 |

Bootstrap vs R0: R1 Δ≈+0.237 (CI lower > 0); R2 Δ≈+0.119 (CI lower > 0).
Quality and recall gates pass for both candidates. **Latency gate fails** for
both because `1.5 × R0_p95` is ≈1.65 ms on this machine, and dense/hybrid p95
exceeds that bound while remaining well under the absolute 2.0 s cap.

Scored approved cases: **36** (not 72). Pending drafts: 36 (never scored).

## Decision

Keep **`R0`** as the Stage 1 selected retriever under the pre-registered rule.
Dense and hybrid are negative results for promotion despite large nDCG gains,
because the registered latency relative rule is not satisfied.

Rollback option: remain on `configs/baseline.yaml` / BM25 analyzer
`groundedvn-bm25-v1`. Hybrid settings remain available in `configs/hybrid.yaml`
for future re-registration with an explicit latency floor declared **before**
seeing results.

## Consequences

- Stage 1 API and Qdrant adapter ship, but the accepted scored configuration is
  lexical until a future registered experiment passes the full gate.
- Human review must approve 36 pending cases before the 72-approved stop-gate
  item can pass.
- Docker Compose Qdrant was unavailable during this run; integration tests
  skipped cleanly. In-memory dense index covered evaluation.
