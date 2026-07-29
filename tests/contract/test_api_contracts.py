"""API contract tests for Stage 1 evidence endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from groundedvn.api.app import build_state, create_app
from groundedvn.retrieval.dense import HashingEmbedder
from groundedvn.settings import ApiSettings, BaselineConfig, DenseSettings, PathSettings


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    config = BaselineConfig(
        dense=DenseSettings(enabled=True, dimension=32),
        retrieval_mode="hybrid",
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "meta.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
        api=ApiSettings(host="127.0.0.1", cors_origins=[]),
    )
    state = build_state(
        config=config,
        encoder=HashingEmbedder(dimension=32),
        qdrant=None,
        use_hashing_embedder=True,
    )
    app = create_app(state=state)
    return TestClient(app)


def test_health_and_cors_deny_default(client: TestClient) -> None:
    live = client.get("/health/live")
    assert live.status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    pre = client.options(
        "/health/live",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in {k.lower() for k in pre.headers}


def test_upload_search_delete_roundtrip(client: TestClient) -> None:
    ws = "wsp_01JGVN0BASE000000000000001"
    content = b"# Nebula\n\nYellow key lockout for nebula arm maintenance.\n"
    resp = client.post(
        f"/v1/workspaces/{ws}/documents",
        files={"file": ("nebula.md", content, "text/markdown")},
        data={"language": "en"},
        headers={"Idempotency-Key": "test-key-1"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["manifest"]["index_version"].startswith("idx_")
    search = client.post(
        f"/v1/workspaces/{ws}/search",
        json={"query": "nebula arm yellow key", "limit": 5},
    )
    assert search.status_code == 200
    hits = search.json()["hits"]
    assert hits
    document_id = hits[0]["document_id"]
    deleted = client.delete(f"/v1/workspaces/{ws}/documents/{document_id}")
    assert deleted.status_code == 200
    assert deleted.json()["verifications"][0]["passed"] is True


def test_openapi_exposes_stage1_paths(client: TestClient) -> None:
    spec = client.get("/openapi.json").json()
    paths = spec["paths"]
    assert "/health/live" in paths
    assert "/health/ready" in paths
    assert "/v1/workspaces/{workspace_id}/documents" in paths
    assert "/v1/workspaces/{workspace_id}/async-ingestions" in paths
    assert "/v1/workspaces/{workspace_id}/async-ingestions/{job_id}" in paths
    assert "/v1/workspaces/{workspace_id}/search" in paths
    assert "/v1/workspaces/{workspace_id}/answer" in paths
    assert "/v1/workspaces/{workspace_id}/query" not in paths
