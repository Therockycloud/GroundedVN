# GroundedVN

Local-first Vietnamese/English grounded retrieval baseline.

Stage 0 delivers a reproducible lexical BM25 (`R0`) pipeline, bilingual pilot
fixtures, evaluation plumbing, and local purge/tombstones — without FastAPI,
Qdrant, dense embeddings, LLMs, or PDF.

## Requirements

- Python 3.12
- [uv](https://github.com/astral-sh/uv)

## Setup

```bash
uv sync --frozen
```

If `uv.lock` is being created for the first time:

```bash
uv sync --group dev
```

## Stage 0 commands

```bash
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run mypy src evaluation
uv run pytest tests/unit tests/contract tests/evaluation -q
uv run python scripts/verify_dataset.py --suite groundedvn-bilingual-v1-pilot
uv run python scripts/prepare_miracl_en.py --mode pooled-rerank
uv run python scripts/benchmark.py --config configs/baseline.yaml
```

Or: `make stage0`

## CLI

```bash
uv run groundedvn ingest path/to/file.md
uv run groundedvn search "câu hỏi"
uv run groundedvn evaluate --config configs/baseline.yaml
uv run groundedvn verify-data --suite groundedvn-bilingual-v1-pilot
```

## Data notes

- Pilot pack: 12 fictional documents, 36 draft cases (`review_status=pending`).
- Pending/rejected rows are **excluded from scoring**. Human bilingual review is
  required before any case is marked `approved`.
- MIRACL-en pooled-rerank is optional and non-blocking. The default Stage 0 path
  records `diagnostic_unavailable` without downloading the full corpus.
- Test-split access is denied by default.

## License

Apache-2.0 for project code. Project-authored evaluation text is CC BY 4.0.
