# syntax=docker/dockerfile:1
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock README.md ./
COPY src ./src
COPY evaluation ./evaluation
COPY alembic ./alembic
COPY alembic.ini ./
COPY configs ./configs

RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"
ENV GROUNDEDVN_METADATA_BACKEND=postgres
ENV PYTHONUNBUFFERED=1

EXPOSE 8000

# Loopback-only bind inside container; compose uses host networking or 127.0.0.1 publish
CMD ["uvicorn", "groundedvn.api.app:create_app", "--factory", "--host", "127.0.0.1", "--port", "8000"]
