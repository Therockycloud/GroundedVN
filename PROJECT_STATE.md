# Project State

## Current stage

`STAGE_4_S4_JOBS_CANDIDATE`

## Current milestone

- ID: groundedvn-stage-4-s4-jobs
- Objective: Durable ingestion jobs (`S4-JOBS` only)
- Owner: Phạm Hoàng Hải
- Branch: main
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Trigger ADR: `docs/adr/0005-stage4-trigger-s4-jobs.md`
- Approval phrase: `GROUNDEDVN STAGE 4 TRIGGER APPROVED. Implement only: S4-JOBS.`
- Stage 3 gate: `docs/gates/stage-3.yaml`

## Approved Stage 4 extensions

- `S4-JOBS` — in candidate review
- All other `S4-*` — **not triggered**

## Evidence

- `artifacts/private/evidence/stage-4/tests.txt` — 5/5 recovery tests passed
- `artifacts/private/evidence/stage-4/recovery-drill.md` — crash reclaim, 1 activation
- `artifacts/private/evidence/stage-4/retry-dead-letter-results.json`
- `artifacts/private/evidence/stage-4/stage-report.md`
- Full suite: **107 passed**

## Blockers

- Human review / Stage 4 gate receipt for `S4-JOBS` only
- Do not implement other Stage 4 extensions without a new approved ADR

## Handoff

Stop for human review. Suggested next phrase after review:

`GROUNDEDVN STAGE 4 S4-JOBS APPROVED.`
