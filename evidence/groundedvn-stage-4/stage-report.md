# Stage 4 Evidence Report — S4-JOBS only

**Date:** 2026-07-29  
**Preceding gate:** Stage 3 (`docs/gates/stage-3.yaml`)  
**Trigger ADR:** `docs/adr/0005-stage4-trigger-s4-jobs.md`  
**Status:** Approved (self-reviewed local reference)

## Scope

Implemented **only** `S4-JOBS`. Not triggered:

- `S4-ALIASES`, `S4-RBAC`, `S4-DELETION`, `S4-RECOVERY`, `S4-OPERATIONS`

## Deliverables

| Item | Path |
|---|---|
| Job models / store / worker / recovery | `src/groundedvn/jobs/**` |
| Staging + real ingest executor | `staging.py`, `ingest_executor.py` |
| API async ingest routes | `POST/GET .../async-ingestions` |
| CLI worker (real IngestService) | `scripts/job_worker.py` |
| Alembic migration | `alembic/versions/4a15c597bc67_s4_jobs_ingestion_jobs.py` |
| Recovery + integration tests | `tests/recovery/test_jobs.py`, `tests/integration/test_stage4_async_ingest.py` |

## Stop-gate results (`S4-JOBS`)

| Check | Result |
|---|---|
| Concurrent duplicate ingest → one logical job | PASS |
| Worker crash + reclaim → one activation | PASS (`total_activations=1`) |
| Retry exhaustion → DEAD_LETTER; no ACTIVE | PASS |
| Validation / path traversal → FAILED / 400 | PASS |
| Async API enqueue → worker real ingest → search | PASS |
| Auth: async POST requires ingest scope | PASS |
| Previous active index untouched on DLQ | PASS |

## Commands run

```bash
uv run pytest tests/recovery/test_jobs* tests/integration/test_stage4_async_ingest.py -q
uv run pytest -q
# → 112 passed
# worker-crash drill → ACTIVE, 1 activation
```

## Disclaimer

Local reference implementation only. No production availability claim.
No other Stage 4 extensions were authorized or shipped.
