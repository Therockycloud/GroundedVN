# Project State

## Current stage

`MVP`

## Current milestone

- ID: groundedvn-stage-1
- Objective: Dense/hybrid retrieval with Qdrant, FastAPI evidence API, 72 approved dev cases, registered R0/R1/R2 selection
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit: `d87821b1c8bd74f689cfe16c418ba1f527d02afa` (Stage 0 evaluation source); Stage 0 gate commit pending stamp after approval
- Worktree clean: pending Stage 0 approval commit

## Approved scope

- Allowed work: Stage 1 paths only (blueprint §22.3)
- Allowed files: docker-compose, hybrid/experiment configs, retrieval/qdrant/api, evaluation, tests, ADR 0002, model-registry, PROJECT_STATE, CI, stage-1 private evidence
- Non-goals: reranker, generator, PDF, remote providers, async queue, RBAC, Qdrant aliases, test split, Stage 2A+

## Entry evidence

- [x] Previous stage gate passed (Stage 0 approved)
- [x] Previous gate receipt path `docs/gates/stage-0.yaml`
- [x] Blueprint hash matches `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- [x] Stage 0 evidence packet `evidence/groundedvn-stage-0/`
- [x] User approval recorded (`GROUNDEDVN STAGE 0 APPROVED. Proceed to Stage 1.`)

## Required verification

```bash
export UV_PYTHON=/opt/homebrew/Caskroom/miniforge/base/bin/python
docker compose up -d qdrant
uv run pytest tests/unit tests/contract tests/integration tests/evaluation -q
uv run python scripts/benchmark.py --config configs/experiments/stage-1-retrieval.yaml --split dev
uv run uvicorn groundedvn.api.app:create_app --factory --host 127.0.0.1 --port 8000
```

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Stage 0 macro nDCG@10 | 0.7159093079233166 | evidence/groundedvn-stage-0/metrics/metrics.json | 2026-07-29 |
| Stage 0 gate | approved | docs/gates/stage-0.yaml | 2026-07-29 |
| Stage 1 | in progress | — | 2026-07-29 |

## Open risks

| Risk | Impact | Mitigation | Owner |
|---|---|---|---|
| Need +36 approved cases for Stage 1 | Gate blocked until human review | Draft pending rows; human approve | Human |
| Embedding download threshold | May need approval if > Stage 1 budget | Preflight first; small model only | Implementer |

## Blockers

- Expand pilot to 72 approved dev cases before Stage 1 scored gate can pass.
- Do not begin Stage 2A until: `GROUNDEDVN STAGE 1 APPROVED. Proceed to Stage 2A.`

## Handoff

- Stage 0 receipt approved with phrase above.
- Begin Stage 1 implementation.
