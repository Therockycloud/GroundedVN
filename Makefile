.PHONY: sync lint format typecheck test verify-data miracl benchmark stage0

sync:
	uv sync --frozen

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy src evaluation

test:
	uv run pytest tests/unit tests/contract tests/evaluation -q

verify-data:
	uv run python scripts/verify_dataset.py --suite groundedvn-bilingual-v1-pilot

miracl:
	uv run python scripts/prepare_miracl_en.py --mode pooled-rerank

benchmark:
	uv run python scripts/benchmark.py --config configs/baseline.yaml

stage0: sync lint typecheck test verify-data miracl benchmark
