"""OpenTelemetry traces + Prometheus metrics + redacted structured logging.

Redaction rules (Stage 3 hard constraint):
- query text, document text, answer text → redacted before log/trace/metric
- auth headers (Authorization, X-API-Key) → never logged
- any field matching _REDACT_KEYS → replaced with "<redacted>"
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter
from prometheus_client import Counter, Histogram, start_http_server

# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------

_REDACT_KEYS: frozenset[str] = frozenset(
    {
        "query",
        "query_text",
        "document_text",
        "answer",
        "answer_text",
        "text",
        "content",
        "authorization",
        "x-api-key",
        "token",
        "password",
        "secret",
    }
)

_REDACT_SENTINEL = "<redacted>"


def redact(data: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow-copy of *data* with sensitive fields replaced."""
    out: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in _REDACT_KEYS:
            out[key] = _REDACT_SENTINEL
        elif isinstance(value, dict):
            out[key] = redact(value)
        else:
            out[key] = value
    return out


def redact_text(text: str) -> str:
    """Return a fixed placeholder; text content is never logged."""
    return _REDACT_SENTINEL


# ---------------------------------------------------------------------------
# Structured logger (JSON-like, redacted)
# ---------------------------------------------------------------------------

_log = logging.getLogger("groundedvn")


class RedactingFilter(logging.Filter):
    """Remove sensitive header/body fields from log records."""

    _pat = re.compile(r"(authorization|x-api-key|bearer)\s*[=:]\s*\S+", re.IGNORECASE)

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._pat.sub(r"\1=<redacted>", record.msg)
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.addFilter(RedactingFilter())
    logging.basicConfig(
        level=level,
        format='{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":%(message)r}',
        handlers=[handler],
        force=True,
    )


# ---------------------------------------------------------------------------
# OpenTelemetry
# ---------------------------------------------------------------------------

_tracer: trace.Tracer | None = None


def configure_tracing(service_name: str = "groundedvn") -> None:
    global _tracer
    resource = Resource.create({"service.name": service_name})
    provider = TracerProvider(resource=resource)
    # Console exporter for local dev; swap for OTLP in CI/staging
    provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    _tracer = trace.get_tracer(service_name)


def get_tracer() -> trace.Tracer:
    if _tracer is None:
        configure_tracing()
    assert _tracer is not None
    return _tracer


# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------

_REQUEST_COUNT = Counter(
    "groundedvn_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status_code"],
)

_REQUEST_LATENCY = Histogram(
    "groundedvn_request_latency_seconds",
    "HTTP request latency",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

_INGEST_COUNT = Counter(
    "groundedvn_ingestions_total",
    "Total ingestion requests",
    ["status"],
)

_RETRIEVAL_LATENCY = Histogram(
    "groundedvn_retrieval_latency_seconds",
    "Retrieval latency",
    ["mode"],
    buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0),
)


def record_request(method: str, endpoint: str, status_code: int, latency: float) -> None:
    _REQUEST_COUNT.labels(method=method, endpoint=endpoint, status_code=str(status_code)).inc()
    _REQUEST_LATENCY.labels(method=method, endpoint=endpoint).observe(latency)


def record_ingestion(status: str) -> None:
    _INGEST_COUNT.labels(status=status).inc()


def record_retrieval(mode: str, latency: float) -> None:
    _RETRIEVAL_LATENCY.labels(mode=mode).observe(latency)


def start_metrics_server(port: int = 9090) -> None:
    """Start Prometheus HTTP metrics endpoint on loopback."""
    start_http_server(port, addr="127.0.0.1")
