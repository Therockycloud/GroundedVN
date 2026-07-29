# Architecture — Stage 1

GroundedVN Stage 1 adds dense retrieval, RRF hybrid fusion, a loopback FastAPI
evidence API, and a Qdrant adapter while preserving Stage 0 BM25 as the
registered incumbent unless a measured gate promotes a candidate.

## Runtime components

```text
FastAPI (127.0.0.1) ── evidence search / sync upload / sync delete / health
        │
        ▼
Application services (ingest / query / delete)
        │
        ├── LocalFileSourceStore
        ├── SqliteStore (metadata + BM25 sparse snapshots)
        ├── HybridIndexFacade (optional dense write path)
        └── QdrantIndexStore (dense vectors; loopback only) or InMemoryDenseIndex
```

- **Domain / application** stay free of FastAPI, Qdrant, and sentence-transformers imports.
- **Retrieval modes:** `lexical` (R0), `dense` (R1), `hybrid` RRF(k=60) (R2).
- **Publication:** upload returns `201` only after complete-snapshot verify +
  atomic metadata pointer switch; failed builds leave the prior pointer.
- **Deletion:** tombstone + purge snapshots/vectors + revoke dirty rollback manifests.
- **Network:** API/Qdrant bind loopback; CORS deny-by-default (exact origin allowlist only).

## Evaluation

- Suite `groundedvn-bilingual-v1-dev`: 24 docs / 72 cases (36 approved + 36 pending).
- Pending rows have null reviewer fields and are never scored.
- Pilot suite remains frozen under `data/groundedvn_bilingual_v1_pilot/`.

## Stage 1 boundaries

Out of scope: reranker, generator, PDF, remote providers, async queues, RBAC,
Qdrant aliases, test-split access, Stage 2A+.
