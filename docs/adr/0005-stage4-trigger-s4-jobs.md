# ADR 0005 — Stage 4 trigger: S4-JOBS only

## Status

**Accepted.** Explicit human approval:

```text
GROUNDEDVN STAGE 4 TRIGGER APPROVED. Implement only: S4-JOBS.
```

Approved at: 2026-07-29  
Actor: Phạm Hoàng Hải  
Previous gate: `docs/gates/stage-3.yaml`

## Problem (one reliability problem)

Stage 3 ingestion is **synchronous and process-local**. If the API/worker
process crashes after accepting bytes but before `publish_verified_snapshot`,
accepted work is lost and clients must retry blindly. Concurrent duplicate
uploads with the same idempotency key can race against in-memory handling.

This is a measured reliability / crash-recovery problem, not a capacity or
multi-tenant problem.

## Observed Stage 3 measurements

From `artifacts/private/evidence/stage-3/` and Stage 3 gate notes:

| Observation | Evidence |
|---|---|
| Sync ingest only; no durable step ledger | Stage 3 accepted subject + runbook |
| Load profile: 50/50 OK, p50≈11 ms, p95≈81 ms (empty corpus routing) | `load-profile.json` |
| Token / auth state is process-local (restart loses revocation) | Stage 3 limitations |
| PDF parse can take up to 30s (SIGALRM) — long enough to be interrupted mid-flight | `pdf.max_seconds=30` |
| Migration/Postgres control plane exists and is loopback-bound | `migration-upgrade-downgrade.txt` |

Trigger matches blueprint default for `S4-JOBS`:  
“Requests exceed timeout or crash recovery loses accepted work.”

## Options compared

| Option | Pros | Cons |
|---|---|---|
| Keep sync ingest (status quo) | Simple | Crash loses in-flight work; no lease/DLQ |
| External broker (Redis/Celery/Kafka) | Popular | Forbidden without separate ADR; out of Stage 4 modular monolith |
| **PostgreSQL durable jobs + leases (`S4-JOBS`)** | Fits existing Postgres; exactly-once logical ingest via idempotency; resumable | More schema/worker code |

## Decision

Implement **only** `S4-JOBS`.

All other Stage 4 IDs remain **forbidden**:
`S4-ALIASES`, `S4-RBAC`, `S4-DELETION`, `S4-RECOVERY`, `S4-OPERATIONS`.

## Extension IDs

- `S4-JOBS`

## Allowed paths

- `docs/adr/0005-stage4-trigger-s4-jobs.md` (this ADR)
- `src/groundedvn/jobs/**`
- `src/groundedvn/domain/models.py` (job-related fields only if required)
- `src/groundedvn/adapters/postgres.py` (job table helpers only if required)
- `src/groundedvn/api/app.py` (async-ingestion route only)
- `src/groundedvn/application/ingest.py` (hooks to enqueue/resume only)
- `alembic/versions/*_s4_jobs*.py`
- `tests/recovery/test_jobs*`
- `scripts/job_worker.py` (optional CLI worker)
- `PROJECT_STATE.md`
- `artifacts/private/evidence/stage-4/**`
- `evidence/groundedvn-stage-4/**` (candidate packet only when sealing)

## Required tests / drills

```bash
uv run pytest tests/recovery/test_jobs* -q
# worker-crash drill (recorded under artifacts/private/evidence/stage-4/)
```

Stop-gate for `S4-JOBS`:

1. Concurrent duplicate ingestion → **one** logical result  
2. Worker termination/retry → **no** duplicate active chunks  
3. Previous active index remains untouched on failure / DLQ

## Cost

- Engineering: ~1 local session for jobs schema + worker + recovery tests  
- Runtime: PostgreSQL (already Stage 3); no new paid services  
- Ops: optional long-running `scripts/job_worker.py` on loopback only

## Reversal trigger

Remove or feature-flag durable async ingest and revert to Stage 3 sync
`IngestService` if:

- lease reclaim duplicates active chunks in recovery tests, or
- idempotency uniqueness fails under concurrent submit, or
- operator decides sync-only is sufficient.

Reversal does **not** authorize any other `S4-*` extension.

## Consequences

- Sync ingest remains available for Stage 3 paths.  
- Async ingest creates a durable job with leased steps, max 5 attempts,
  exponential backoff + jitter, `DEAD_LETTER` on exhaustion.  
- No Redis, Celery, Kafka, Kubernetes, or microservices.  
- No alias activation, RBAC, async deletion, or recovery drills beyond
  job/worker crash reclaim.
