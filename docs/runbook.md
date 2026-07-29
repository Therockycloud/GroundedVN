# Runbook — GroundedVN Stage 3 (Local Reference)

**Audience:** Operator running the local production-shaped service.

---

## 1. Start the stack

```bash
# Copy and fill env file first
cp .env.example .env.production-local
# Edit DATABASE_URL, POSTGRES_PASSWORD, etc.

# Create secrets directory (gitignored)
mkdir -p secrets
echo "CHANGE_ME" > secrets/pg_password.txt

# Start all services
docker compose --profile production-local up -d

# Verify health
docker compose ps
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:6333/readyz
```

## 2. Run migrations

```bash
export DATABASE_URL=postgresql+psycopg://groundedvn:CHANGE_ME@127.0.0.1:5432/groundedvn
uv run alembic upgrade head
```

To rollback one revision:
```bash
uv run alembic downgrade -1
```

## 3. Issue and revoke auth tokens

```python
from groundedvn.adapters.auth import LocalTokenStore
store = LocalTokenStore()
token = store.issue(workspace_id="wsp_...", scopes=["query"], ttl_seconds=3600)
print(token)  # store securely; never log
```

Revoke a token:
```python
store.revoke(token)
```

Revoke all tokens for a workspace:
```python
store.revoke_all_for_workspace("wsp_...")
```

## 4. Ingest a PDF document (sync)

```bash
curl -X POST http://127.0.0.1:8000/ingest \
  -H "Authorization: Bearer <token>" \
  -F "workspace_id=wsp_..." \
  -F "document_id=doc_..." \
  -F "file=@/path/to/document.pdf" \
  -F "idempotency_key=unique-key-001"
```

Limits enforced: 20 MiB, 100 pages, 30s timeout.

## 4b. Async ingest (S4-JOBS)

Requires `jobs.enabled: true` in config (see `configs/production-local.yaml`) and Alembic migration applied on the jobs DSN (same as `DATABASE_URL` in production-local).

**Enqueue (202 Accepted):**

```bash
curl -X POST "http://127.0.0.1:8000/v1/workspaces/wsp_.../async-ingestions" \
  -H "Authorization: Bearer <ingest-token>" \
  -H "Idempotency-Key: unique-key-001" \
  -F "file=@/path/to/document.md" \
  -F "language=en" \
  -F "title=My document"
```

**Poll job status:**

```bash
curl "http://127.0.0.1:8000/v1/workspaces/wsp_.../async-ingestions/job_..." \
  -H "Authorization: Bearer <read-token>"
```

**Run the worker** (separate process; uses real `IngestService`):

```bash
export DATABASE_URL=postgresql+psycopg://groundedvn:...@127.0.0.1:5432/groundedvn
uv run python scripts/job_worker.py --poll 2
```

One-shot drain:

```bash
uv run python scripts/job_worker.py --once
```

**DLQ requeue** (operator, Python REPL):

```python
from groundedvn.jobs.store import JobStore
store = JobStore("postgresql+psycopg://...")
job = store.requeue_dead_letter("job_...")
print(job.state)
```

## 4c. Alias activate / rollback (S4-ALIASES)

When `aliases.enabled: true`, ingest leaves candidates **verified**. Activate:

```bash
curl -X POST "http://127.0.0.1:8000/v1/workspaces/wsp_.../indexes/idx_.../activate" \
  -H "Authorization: Bearer <admin-token>"
```

Rollback to prior retained collection:

```bash
curl -X POST "http://127.0.0.1:8000/v1/workspaces/wsp_.../indexes/rollback" \
  -H "Authorization: Bearer <admin-token>"
```

## 4d. Async deletion (S4-DELETION)

```bash
curl -X POST "http://127.0.0.1:8000/v1/workspaces/wsp_.../async-deletions" \
  -H "Authorization: Bearer <ingest-token>" \
  -H "Idempotency-Key: del-001" \
  -F "revision_id=rev_..."
uv run python scripts/job_worker.py --once
```

## 4e. Backup / restore (S4-RECOVERY)

```bash
uv run python scripts/backup_restore.py backup \
  --workspace-id wsp_... \
  --sqlite data/local/metadata.sqlite3 \
  --sources data/local/sources \
  --backup-root data/local/backups
```

Restore fails closed if a tombstoned revision is listed via `--tombstone`.

## 5. Query

```bash
curl -X POST http://127.0.0.1:8000/search \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"query": "kinh nghiệm làm việc", "limit": 5}'
```

## 6. Check metrics

```bash
curl http://127.0.0.1:9090/metrics | grep groundedvn
```

## 7. Stop the stack

```bash
docker compose --profile production-local down
```

## 8. Backup PostgreSQL data

```bash
docker exec groundedvn-postgres pg_dump -U groundedvn groundedvn \
  > backup_$(date +%Y%m%d_%H%M%S).sql
```

## 9. Restore PostgreSQL data

```bash
docker exec -i groundedvn-postgres psql -U groundedvn groundedvn \
  < backup_YYYYMMDD_HHMMSS.sql
```

## 10. Rotate a compromised token

1. Revoke the old token via `store.revoke(token)`.
2. Issue a new token with `store.issue(...)`.
3. Distribute the new token to the affected client.
4. Verify the old token is rejected: `store.verify(old_token, ...)` should return `None`.

## 11. Check budget usage

```python
from pathlib import Path
from groundedvn.generation.openai_compatible import BudgetLedger
ledger = BudgetLedger(Path("artifacts/private/budget-ledger.json"))
print("Daily used:", ledger.daily_used())
print("Monthly used:", ledger.monthly_used())
```

## Known limitations

- Single-workspace local service; no multi-tenant isolation (Stage 4).
- Token store is in-memory; revocations are lost on restart.
- SIGALRM PDF timeout is POSIX-only.
