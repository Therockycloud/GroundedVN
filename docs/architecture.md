# Architecture — Stage 2A

GroundedVN Stage 2A adds a measured cross-encoder reranker path, bounded
context selection, extractive A0 answers, optional local Ollama A1 generation,
server-built structural citations, and calibrated abstention — evaluated on
development data only.

## Runtime components

```text
FastAPI (127.0.0.1) ── search / answer / sync upload / sync delete / health
        │
        ▼
Application services (ingest / query / delete)
        │
        ├── LocalFileSourceStore
        ├── SqliteStore (metadata + BM25 sparse snapshots)
        ├── HybridIndexFacade (+ optional dense)
        ├── Optional CrossEncoder reranker (R3 candidate)
        ├── Context selector (max 6, dedupe)
        ├── Abstention policy (pre-generation)
        ├── A0 extractive draft  OR  A1 local generator (no tools)
        └── Structural citation materializer (server-built IDs/offsets/quotes)
```

- **Domain / application** stay free of FastAPI/Qdrant/transformers imports where
  possible; generation adapters live under `src/groundedvn/generation/`.
- **Retrieval modes:** `lexical` (R0), `dense` (R1), `hybrid` RRF (R2), optional
  rerank (R3). Stage 2A selection kept **R0**.
- **Answers:** A0 extractive selected; A1 measured with loopback Ollama only
  (cloud tags forbidden). Runtime validates citation structure; semantic support
  is offline.
- **Network:** API/Qdrant/Ollama loopback; CORS deny-by-default.

## Evaluation

- Suite `groundedvn-bilingual-v1-dev`: **40 docs / 72 approved** development cases.
- Test split default-deny until pipeline-freeze commit + human sealing of 48 cases.
- Pilot suite remains frozen under `data/groundedvn_bilingual_v1_pilot/`.

## Stage 2A boundaries

Out of scope: Stage 2B test run, chat memory, PDF, Postgres, remote default
generation, RBAC admin, cloud deploy, tool-using agents.
