# ADR 0001 — Local-first Stage 0 baseline

## Status

Accepted for Stage 0.

## Context

GroundedVN must demonstrate grounded retrieval quality without requiring paid
APIs, cloud services, or large model downloads on the default path. Stage 0
needs a reproducible lexical baseline that later stages can beat with measured
evidence.

## Decision

- Keep Stage 0 fully local: SQLite metadata, filesystem source objects, and an
  in-process BM25 index.
- Ship evaluation before neural retrieval: bilingual pilot fixtures, metric
  implementations with hand-checked fixtures, and candidate evidence under
  `artifacts/private/`.
- Treat AI-drafted evaluation rows as `review_status=pending` until a human
  approves them; pending/rejected rows are never scored.
- Vendor the career-system gate contracts and blueprint snapshot into
  `docs/contracts/career-system/` and `docs/blueprints/` so later stages do not
  depend on absolute external paths.

## Consequences

- No network dependency for the Stage 0 happy path.
- Observed BM25 metrics become the incumbent `R0`; later stages must beat them
  under registered gates rather than replacing them silently.
- The 36-case human-approval gate can block Stage 0 promotion even when code
  and tooling are complete.
