# GroundedVN

Local-first **Vietnamese/English grounded Q&A** system: workspace-bounded retrieval, exact structural citations, calibrated abstention, and Stage 4 operations (jobs, aliases, RBAC, deletion, recovery).

Primary identity of the builder: **Phạm Hoàng Hải** (Mighty Raccoon). The résumé signal is senior applied-AI discipline — evaluation gates, security boundaries, and recoverable operations — not a chat demo.

## Problem

Answer questions **only** from an authorized document workspace. Prefer abstention over fluent hallucination. Keep PII and credentials out of logs. Prove retrieval quality with bilingual, adversarial evaluation — never with invented Vietnamese public benchmarks.

## Architecture (Stage 4)

```text
FastAPI (loopback-first)
  ├── Ingest / search / answer / delete / jobs
  ├── LocalFileSourceStore + metadata (SQLite → Postgres path)
  ├── HybridIndexFacade (lexical BM25 · dense · RRF hybrid · optional rerank)
  ├── Context selector + abstention policy
  ├── Extractive A0 or local provider-neutral generation (citations server-built)
  ├── Workspace auth + route_action RBAC
  ├── Qdrant alias drills · verified deletion · backup/canary recovery
  └── Tracing / redacted logs / SLO + audit reports
```

Complexity is gated: durable multi-writer orchestration and cloud defaults enter only after measured triggers (see Stage 4 ADRs).

## Sealed stages

| Stage | Outcome |
|---|---|
| 0 | Lexical BM25 baseline, bilingual pilot fixtures, purge/tombstones |
| 1 | Deterministic ingest, hybrid retrieval, evidence-only search API |
| 2A/2B | Rerank + generation candidates; frozen test run; citation/abstention gates |
| 3 | Operable release path: auth, rate/cost, injection suite, demo API |
| 4 | JOBS · ALIASES · RBAC · DELETION · RECOVERY · OPERATIONS — all sealed |

Current state: `STAGE_4_FULL_COMPLETE` — see `PROJECT_STATE.md` and `docs/gates/stage-4-reviewed.yaml`. Full suite: **128 passed**.

## Quick start

```bash
uv sync --frozen
make stage0   # or: uv run pytest -q
uv run groundedvn ingest path/to/file.md
uv run groundedvn search "câu hỏi"
uv run groundedvn evaluate --config configs/baseline.yaml
```

Production-local compose (when configured):

```bash
docker compose up --build
```

## Evaluation discipline

- Project-authored bilingual suites under `evaluation/` — pending/rejected cases excluded from scoring.
- MIRACL-en pooled-rerank is optional/diagnostic; default path may record `diagnostic_unavailable`.
- Test-split access is denied until a sealed freeze commit.
- Public claims must cite packets under `evidence/groundedvn-stage-*`.

## Security & privacy

- Workspace boundary enforced on every retrieval branch.
- Prompt-injection suite before operable release.
- No biometric/face data in this repository.
- See `SECURITY.md`, `docs/threat-model.md`, `docs/data-retention.md`.

## Limitations (honest)

- Local-first portfolio system; not a multi-tenant SaaS claim.
- Generation quality depends on the selected local provider; cloud tags are forbidden by default config.
- Stage 4 extensions are sealed for the named IDs only — further complexity needs a new ADR.

## License

Apache-2.0 for project code. Project-authored evaluation text is CC BY 4.0.
