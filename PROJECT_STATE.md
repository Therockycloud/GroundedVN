# Project State

## Current stage

`STAGE_4_COMPLETE`

## Current milestone

- ID: groundedvn-stage-4-s4-jobs
- Objective: Durable ingestion jobs (`S4-JOBS` only) — API + real worker + gate
- Owner: Phạm Hoàng Hải
- Branch: main
- Blueprint SHA-256: `8d429e1339187d1ca64fdb39c04881f344e72289d7f531d4d13ed1a12c7fcc54`
- Trigger ADR: `docs/adr/0005-stage4-trigger-s4-jobs.md`
- Gate: `docs/gates/stage-4.yaml`
- Approval phrase: `GROUNDEDVN STAGE 4 S4-JOBS APPROVED.`

## Approved Stage 4 extensions

- `S4-JOBS` — complete
- All other `S4-*` — **not triggered**

## Evidence

- `artifacts/private/evidence/stage-4/` — recovery drill + suite logs (private)
- `evidence/groundedvn-stage-4/` — public packet
- Full suite: **112 passed**

## Wired

- `POST /v1/workspaces/{id}/async-ingestions` → 202
- `GET /v1/workspaces/{id}/async-ingestions/{job_id}`
- `scripts/job_worker.py` real ingest
- `configs/production-local.yaml`: `jobs.enabled: true`

## Blockers

- None for `S4-JOBS`
- Other Stage 4 extensions require a new accepted trigger ADR

## Handoff

Stage 4 (`S4-JOBS` only) sealed. Next work needs a new ADR naming exact extension IDs.
