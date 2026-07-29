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
- Source commit: `d87821b1c8bd74f689cfe16c418ba1f527d02afa`
- Worktree clean: yes (at evaluation); evidence/gate commit pending

## Approved scope

- Allowed work: Stage 0 paths only
- Allowed files: as listed in blueprint §22.1; post-source evidence/gates/PROJECT_STATE
- Non-goals: Stage 1+

## Entry evidence

- [x] Previous stage gate passed (NONE — Stage 0 bootstrap)
- [x] Previous gate receipt hash verified (NONE)
- [x] Blueprint hash matches `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- [x] Source commit matches and worktree was clean for evaluation rerun
- [x] Required data/license verified
- [x] Baseline or dependency available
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
| Source commit | `d87821b1c8bd74f689cfe16c418ba1f527d02afa` | git | 2026-07-29 |
| Pytest | 24 passed | run-manifest | 2026-07-29 |
| Approved pilot cases | 36 | dataset-verification | 2026-07-29 |
| macro nDCG@10 | 0.7159093079233166 | evidence/groundedvn-stage-0/metrics/metrics.json | 2026-07-29 |
| Evaluation run | `evr_01KYP5SKH2H8ZA7Y3GCM9KR1PS` | run-manifest | 2026-07-29 |
| MIRACL diagnostic | unavailable / non-blocking | miracl-diagnostic.json | 2026-07-29 |
| Gate receipt | pending | docs/gates/stage-0.yaml | 2026-07-29 |

## Open risks

| Risk | Impact | Mitigation | Owner |
|---|---|---|---|
| Single-author review | Limited independence | Explicit in claims/notes | Human |
| Pending human gate approval | Stage 1 blocked | Review packet + approve receipt | Human |

## Blockers

- Human must set `docs/gates/stage-0.yaml` status to `approved` with exact phrase before Stage 1.
- Do not begin Stage 1 until: `GROUNDEDVN STAGE 0 APPROVED. Proceed to Stage 1.`

## Handoff

- Clean evidence packet: `evidence/groundedvn-stage-0/`
- Pending gate receipt: `docs/gates/stage-0.yaml`
- Remaining work: human approve Stage 0 gate receipt
