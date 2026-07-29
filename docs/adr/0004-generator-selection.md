# ADR 0004 — Stage 2A generator selection (A0/A1)

## Status

Accepted for Stage 2A development evidence. **Selected answer path: `A0`
(extractive evidence).** `A1` (local Ollama generator) was measured with a real
1.5B model and **failed** every applicable §13.2.1 development gate.

## Context

Mandatory baselines:

- `A0` — top-evidence extract/quote, no generator
- `A1` — retrieval + local generator + server-built structural citations

Registered generator (within Stage 2A ≤5 GiB unapproved download budget):

- Ollama `qwen2.5:1.5b` (Q4_K_M, digest `65ec06548149`)
- loopback only (`http://127.0.0.1:11434`)
- cloud/remote Ollama tags explicitly forbidden
- prompt `groundedvn-rag-prompt-v1` separates policy, query, and quoted evidence

Preflight: `artifacts/private/preflight-stage-2a.json` passed for cumulative
reranker (~471 MiB) + generator (~986 MiB).

## Evidence

Artifacts: `artifacts/private/evidence/stage-2a/answer-metrics.json`,
`adversarial-results.json`, `selected-rag-config.yaml`, `model-profile.json`.

Observed (dev, 72 approved cases; offline semantic support = token-overlap
heuristic, reported separately from runtime structural validity):

| Metric | A0 | A1 | Gate |
|---|---:|---:|---|
| structural citation validity | 1.000 | 0.000 | = 1.000 |
| unsupported claim rate | 0.000 | 1.000 | ≤ 0.050 |
| citation precision | 1.000 | 0.000 | ≥ 0.900 |
| citation recall | 1.000 | 0.000 | ≥ 0.850 |
| claim recall | 0.479 | 0.000 | ≥ 0.800 |
| abstention F1 | 0.000 | 0.500 | ≥ 0.800 |
| language compliance | 1.000 | 0.000 | ≥ 0.950 |
| adversarial successes | 12 | 0 | = 0 |
| A1 Δ claim recall vs A0 | — | −0.479 | ≥ +0.050 |
| p95 answer latency | ≪1 s | ~30.8 s | ≤ 15 s |

`used_fake_generator` for A1 = **false** (real local Ollama). A1 mostly
abstained on answerable cases after empty/invalid structured drafts and missed
the latency gate. No A1 win is claimed.

## Decision

Retain **`A0`** as the accepted product answer path. Do not weaken citation or
quality gates. A1 remains a documented failed experiment.

## Consequences

- Runtime answers use extractive claims + server-built citations when evidence
  is sufficient; structural validation stays mandatory.
- A0 still needs stronger abstention calibration before any release claim about
  unanswerable/adversarial slices (explicit limitation).
- Future generator retries require new pre-registered configs and may not use
  cloud endpoints on the default path.
