# Data Retention Policy — GroundedVN Stage 3

**Scope:** Local-reference single-workspace implementation.

## Retained Data

| Data type | Storage | Retention |
|-----------|---------|-----------|
| Source documents (raw bytes) | Local filesystem (`data/sources/`) | Until explicit deletion request |
| Parsed text blocks | In-memory + DB chunks table | Until revision deletion |
| Token hashes | In-memory (LocalTokenStore) | Until expiry or revocation; lost on restart |
| Ingestion records | PostgreSQL `ingestions` table | Indefinite (idempotency) |
| Index manifests | PostgreSQL `manifests` table | Until index is retired |
| Deletion tombstones | PostgreSQL `tombstones` table | Permanent (audit trail) |
| Structured logs | stderr (not persisted by default) | Session only |
| Prometheus metrics | In-memory | Resets on restart |
| Budget ledger | File (`artifacts/private/budget-ledger.json`) | Calendar month granularity |
| Evaluation artifacts | `artifacts/private/evidence/` | Indefinite |

## Deletion Process

When a revision is deleted:
1. A tombstone row is written to the `tombstones` table (cannot be removed).
2. All chunk rows for the revision are deleted from the `chunks` table.
3. All manifests containing the revision have their `active` flag cleared.
4. Source bytes are deleted from the local file store.
5. Qdrant vectors for the revision are purged (if a dense index exists).
6. A `PurgeVerification` record is written confirming zero residue in each store.

## Tombstone Policy

Tombstones are permanent by design. A tombstoned revision_id can never be re-ingested
under the same ID. This provides a durable audit trail for deletion events.

## No Cloud Retention

No data is sent to remote services unless remote generation is explicitly opted in
per-request with provider_consent=True and a known pricing acknowledgment.
Even then, only the prompt is transmitted; raw source documents are never sent.

## Limitations

- No scheduled retention sweep (Stage 4+ feature).
- Backup/restore is operator-managed (see runbook.md).
- Log retention depends on the operator's container log driver configuration.
