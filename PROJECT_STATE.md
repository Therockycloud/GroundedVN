# Project State

## Current stage

`PORTFOLIO`

## Current milestone

- ID: groundedvn-stage-2a
- Objective: Reranker R3, A0/A1 RAG selection on dev only, citation/abstention gates, corpus to 40 docs, pipeline freeze before any test authoring
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit: Stage 1 evaluation source `dbb893002404817ec9117d024b7d35d6087e159a`; Stage 1 gate approval commit pending
- Worktree clean: pending Stage 1 approval commit

## Approved scope

- Allowed work: Stage 2A paths only (blueprint §22.5)
- Non-goals: test execution, Stage 2B, remote generation, PDF, Postgres, tools/side-effects

## Entry evidence

- [x] Stage 1 gate approved with exact phrase
- [x] Stage 1 packet `evidence/groundedvn-stage-1/`
- [x] Previous receipt `docs/gates/stage-1.yaml`
- [x] Blueprint hash `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- [x] User approval recorded (`GROUNDEDVN STAGE 1 APPROVED. Proceed to Stage 2A.`)

## Required verification

```bash
export UV_PYTHON=/opt/homebrew/Caskroom/miniforge/base/bin/python
ollama list
uv run pytest tests/unit tests/contract tests/integration tests/evaluation tests/security -q
uv run python scripts/benchmark.py --config configs/experiments/stage-2-reranker.yaml --split dev
uv run python scripts/benchmark.py --config configs/experiments/stage-2-rag.yaml --split dev
uv run python scripts/verify_dataset.py --suite groundedvn-bilingual-v1 --verify-dev
```

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Stage 1 selected | R0 | evidence/groundedvn-stage-1 | 2026-07-29 |
| Stage 1 gate | approved | docs/gates/stage-1.yaml | 2026-07-29 |
| Stage 2A | in progress | — | 2026-07-29 |

## Blockers

- Do not author/read/seal test cases until pipeline-freeze commit exists and human authorizes that workflow.
- Do not begin Stage 2B until: `GROUNDEDVN STAGE 2A APPROVED. Authorize the one-time Stage 2B test run.` (exact blueprint phrase for 2B authorization may differ — check receipt)

## Handoff

- Begin Stage 2A implementation on development split only.
