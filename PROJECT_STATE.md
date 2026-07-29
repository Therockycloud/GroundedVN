# Project State

## Current stage

`BASELINE`

## Current milestone

- ID: groundedvn-stage-0
- Objective: Evaluation-first lexical BM25 baseline (`R0`) with bilingual pilot fixtures, local purge, and candidate evidence
- Owner: Phạm Hoàng Hải
- Branch: main
- Start date: 2026-07-29
- Blueprint path: `docs/blueprints/groundedvn-blueprint.md`
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Source commit: `51d61350fa3bff6e92cb84d1d6544a546fc1d56f`
- Worktree clean: no (PROJECT_STATE source-commit stamp)

## Approved scope

- Allowed work: Stage 0 paths only (scaffold, domain/ingestion/retrieval, evaluation, pilot data, CI, architecture/ADR, candidate evidence, PROJECT_STATE)
- Allowed files: as listed in blueprint §22.1
- Non-goals: dense/Qdrant/FastAPI/rerank/generation/PDF/auth/Postgres/telemetry/deployment/UI; Stage 1+

## Entry evidence

- [x] Previous stage gate passed (NONE — Stage 0 bootstrap)
- [x] Previous gate receipt hash verified (NONE)
- [x] Blueprint hash matches the approved receipt value `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- [ ] Source commit matches and worktree is clean
- [x] Required data/license verified (CC BY 4.0 pilot pack; Apache-2.0 code)
- [x] Baseline or dependency available (`uv.lock`, Python 3.12.13 via Miniforge)
- [x] User approval recorded (`START GROUNDEDVN STAGE 0.`)

## Required verification

```bash
export UV_PYTHON=/opt/homebrew/Caskroom/miniforge/base/bin/python
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src evaluation
uv run pytest tests/unit tests/contract tests/evaluation -q
uv run python scripts/verify_dataset.py --suite groundedvn-bilingual-v1-pilot
uv run python scripts/prepare_miracl_en.py --mode pooled-rerank
uv run python scripts/benchmark.py --config configs/baseline.yaml
```

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Pilot documents | 12 | `data/groundedvn_bilingual_v1/manifest.json` | 2026-07-29 |
| Pilot cases | 36 approved / 0 pending | `cases.dev.jsonl` (`reviewer_id=pham-hoang-hai`) | 2026-07-29 |
| Scored ranking rows | 24 directional | `artifacts/private/evidence/stage-0/metrics.json` | 2026-07-29 |
| macro nDCG@10 | 0.7159093079233166 | `metrics.json` | 2026-07-29 |
| MIRACL pooled-rerank | diagnostic_unavailable, non-blocking | `miracl-pooled-manifest-or-unavailable.json` | 2026-07-29 |
| Blueprint SHA-256 | `8d429e…7fcc54` | `docs/blueprints/groundedvn-blueprint.md` | 2026-07-29 |

## Open risks

| Risk | Impact | Mitigation | Owner |
|---|---|---|---|
| Single-author review | Limited independence | Recorded in review_independence; later independent review optional | Human |
| Clean public evidence packet not yet sealed | Gate receipt incomplete until clean rerun after commit | Commit, clean rerun, write `evidence/groundedvn-stage-0/` + `docs/gates/stage-0.yaml` | Human + agent |

## Blockers

- **Clean gate receipt** — after this commit, rerun Stage 0 required commands on a clean tree and write `docs/gates/stage-0.yaml` + `evidence/groundedvn-stage-0/` before Stage 1.
- Do not begin Stage 1 until: `GROUNDEDVN STAGE 0 APPROVED. Proceed to Stage 1.`

## Handoff

- Files changed: Stage 0 scaffold + human-approved pilot cases
- Reviewer: `pham-hoang-hai`, `reviewed_at=2026-07-29T05:29:48Z`, `review_independence=single_author`
- Remaining work: clean evidence packet + Stage 0 gate receipt after commit
- Do not begin the next milestone until: exact Stage 0 approval phrase is recorded with matching hashes
