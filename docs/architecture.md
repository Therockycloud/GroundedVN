# Architecture — Stage 0

GroundedVN Stage 0 is an evaluation-first lexical retrieval baseline. It proves
document identity, deterministic chunking, BM25 search, local purge, and
reproducible evaluation artifacts before any neural or service layer is added.

## Runtime components

```text
CLI (ingest | search | evaluate | verify-data | delete-revision)
        │
        ▼
Application services (ingest / query / delete)
        │
        ├── LocalFileSourceStore  (quarantined source bytes)
        └── SqliteStore           (metadata + lexical snapshot + BM25)
```

- **Domain** models enforce identifier prefixes, revision/chunk contracts, and
  purge verification records.
- **Ingestion** validates UTF-8 Markdown/plain text, normalizes to NFC+LF,
  chunkers with fixed word/overlap settings, and publishes a verified complete
  snapshot via a metadata pointer switch.
- **Retrieval** is BM25 only (`R0`), using frozen analyzer id
  `groundedvn-bm25-v1` (k1=1.2, b=0.75, empty stopword list, Unicode word
  lowercase tokenizer).
- **Evaluation** loads the bilingual pilot pack, scores only
  `review_status=approved` rows, and writes predictions/metrics under
  `artifacts/private/`.

## Explicit Stage 0 boundaries

Out of scope: dense embeddings, Qdrant, FastAPI, reranking, generation, PDF,
auth, PostgreSQL, observability, and deployment.

## Data separation

- Pilot fixtures live under `data/groundedvn_bilingual_v1/`.
- Local runtime state lives under `data/local/` (gitignored).
- MIRACL-en pooled-rerank is optional/non-blocking and never downloads the full
  English corpus on the default path.
- Test-split access is denied by default.
