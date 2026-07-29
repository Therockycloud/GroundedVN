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
- Source commit: `dbb893002404817ec9117d024b7d35d6087e159a`
- Worktree clean: yes (at evaluation); evidence/gate commit pending

## Approved scope

- Allowed work: Stage 1 complete; awaiting human gate approval for Stage 2A
- Non-goals: Stage 2A until approval phrase

## Entry evidence

- [x] Stage 0 approved
- [x] Stage 1 source `dbb893002404817ec9117d024b7d35d6087e159a`
- [x] 72 approved cases
- [x] Clean evidence packet pending commit

## Latest verified results

| Claim | Value | Artifact/ref | Verified date |
|---|---:|---|---|
| Selected pipeline | R0 | selected-config.yaml | 2026-07-29 |
| macro nDCG@10 (R0) | 0.7396945233227448 | candidate-results.json | 2026-07-29 |
| Approved cases | 72 | dataset-verification | 2026-07-29 |
| Pytest | 36 passed | tests.txt | 2026-07-29 |
| Gate receipt | pending | docs/gates/stage-1.yaml | 2026-07-29 |

## Blockers

- Human must approve `docs/gates/stage-1.yaml` with: `GROUNDEDVN STAGE 1 APPROVED. Proceed to Stage 2A.`

## Handoff

- Clean evidence: `evidence/groundedvn-stage-1/`
- Pending gate: `docs/gates/stage-1.yaml`
