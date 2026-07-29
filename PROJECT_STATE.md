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
- Source commit: pending Stage 1 implementation commit
- Worktree clean: no (pre-commit)

## Approved scope

- Allowed work: Stage 1 paths only (blueprint §22.3)
- Non-goals: Stage 2A+

## Entry evidence

- [x] Stage 0 gate approved (`docs/gates/stage-0.yaml`)
- [x] Blueprint hash matches
- [x] 72 approved dev cases (`reviewer_id=pham-hoang-hai`)
- [x] User authorized Stage 1 after Stage 0 approval phrase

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
| Dev pack | 24 docs / 72 approved | manifest | 2026-07-29 |
| Candidate selection | R0 (latency gate) | ADR 0002 / private evidence | 2026-07-29 |

## Blockers

- Clean Stage 1 evidence packet + gate receipt after implementation commit and Docker Qdrant verification.
- Do not begin Stage 2A until: `GROUNDEDVN STAGE 1 APPROVED. Proceed to Stage 2A.`

## Handoff

- Human approved remaining Stage 1 cases; seal in progress.
