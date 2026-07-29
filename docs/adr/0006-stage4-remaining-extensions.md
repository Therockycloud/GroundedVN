# ADR 0006 — Stage 4 remaining extensions

## Status

**Accepted.** Explicit operator authorization (self-review / final-delivery mandate):

```text
GROUNDEDVN STAGE 4 REMAINING APPROVED. Implement: S4-ALIASES, S4-RBAC, S4-DELETION, S4-RECOVERY, S4-OPERATIONS.
```

Approved at: 2026-07-29  
Actor: Phạm Hoàng Hải  
Previous gate: `docs/gates/stage-4.yaml` (`S4-JOBS` only)  
Prior ADR: `docs/adr/0005-stage4-trigger-s4-jobs.md` (superseded for remaining IDs only; `S4-JOBS` remains in force)

## Problem

Stage 4 sealed `S4-JOBS` only. The local reference still has measured gaps:

| Gap | Observation | Extension |
|---|---|---|
| Immediate metadata publish with no Qdrant-native rollback | Ingest auto-calls `publish_verified_snapshot`; `switch_alias` stubs raise | `S4-ALIASES` |
| Single configured workspace; flat token scopes | Hard 404 on non-configured workspace; no membership matrix | `S4-RBAC` |
| Sync-only deletion | Long purge blocked on request; no durable deletion job | `S4-DELETION` |
| Rebuild-only recovery | Runbook `pg_dump` only; no tombstone-aware restore drill | `S4-RECOVERY` |
| No ongoing ops evidence | No redacted audit sink, SLO report, capacity/threat/postmortem packet | `S4-OPERATIONS` |

## Decision

Implement **exactly** these extension IDs (in dependency order):

1. `S4-ALIASES`
2. `S4-RBAC`
3. `S4-DELETION`
4. `S4-RECOVERY`
5. `S4-OPERATIONS`

`S4-JOBS` remains complete and unchanged in contract.

## Forbidden without a further ADR

Redis, Celery, Kafka, Kubernetes, MinIO/object storage, Qdrant clustering, microservices, agent/tool execution.

## Allowed paths (all remaining extensions)

- `docs/adr/0006-stage4-remaining-extensions.md`
- `src/groundedvn/application/activate_index.py`
- `src/groundedvn/application/delete_data.py`
- `src/groundedvn/application/ingest.py` (alias-gated publish only)
- `src/groundedvn/adapters/**` (alias, RBAC, purge, restore helpers)
- `src/groundedvn/api/app.py`
- `src/groundedvn/adapters/auth.py`
- `src/groundedvn/jobs/**` (deletion job type)
- `src/groundedvn/observability/**`
- `src/groundedvn/settings.py`, `configs/production-local.yaml`
- `alembic/versions/*_s4_*.py`
- `scripts/backup_restore.py`, `scripts/load_test.py` (SLO emit)
- `tests/recovery/test_alias*`, `tests/recovery/test_deletion*`
- `tests/security/test_tenant*`, `tests/integration/test_rbac*`
- `tests/recovery/test_restore*` (or equivalent recovery drills)
- `docs/runbook.md`, `docs/data-retention.md`, `docs/threat-model.md`
- `PROJECT_STATE.md`
- `artifacts/private/evidence/stage-4/**`
- `evidence/groundedvn-stage-4/**`
- `docs/gates/stage-4-complete.yaml`

## Required tests / drills

```text
S4-ALIASES   -> pytest tests/recovery/test_alias* + bad-index/alias-rollback drills
S4-RBAC      -> pytest tests/security/test_tenant* tests/integration/test_rbac*
S4-DELETION  -> pytest tests/recovery/test_deletion* + verified-deletion drill
S4-RECOVERY  -> restore-active-index and delete-then-restore drills
S4-OPERATIONS-> declared soak/load/SLO commands + audit/threat/postmortem artifacts
```

## Cost

- Engineering: one continuous local session across five extensions  
- Runtime: existing Postgres + Qdrant loopback; no new paid services  
- Ops: optional backup/worker/activate runbook steps

## Reversal

Feature-flag each extension (`aliases.enabled`, `rbac.enabled`, `deletion.async_enabled`, backups off by default). Reversal of one ID does not revoke others already gated.

## Consequences

- Local reference gains verify-then-activate aliases, multi-workspace RBAC, async deletion jobs, backup/restore with tombstone fail-closed, and ops evidence packet.
- All claims remain “local reference implementation only.”
