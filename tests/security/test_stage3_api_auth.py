"""Stage 3 API auth middleware contract tests."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from groundedvn.adapters.auth import LocalTokenStore
from groundedvn.api.app import build_state, create_app
from groundedvn.retrieval.dense import HashingEmbedder
from groundedvn.settings import AuthSettings, BaselineConfig, DenseSettings, PathSettings


WS = "wsp_01JGVN0BASE000000000000001"


def _auth_client(tmp_path: Path) -> tuple[TestClient, LocalTokenStore]:
    tokens = LocalTokenStore()
    config = BaselineConfig(
        dense=DenseSettings(enabled=False),
        retrieval_mode="lexical",
        auth=AuthSettings(required=True),
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "meta.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
    )
    config.api.auth_required = True
    state = build_state(
        config=config,
        encoder=HashingEmbedder(dimension=32),
        qdrant=None,
        use_hashing_embedder=True,
        tokens=tokens,
    )
    return TestClient(create_app(state=state)), tokens


def test_protected_route_requires_bearer(tmp_path: Path) -> None:
    client, _ = _auth_client(tmp_path)
    resp = client.post(f"/v1/workspaces/{WS}/search", json={"query": "x", "limit": 3})
    assert resp.status_code == 401


def test_health_public_without_token(tmp_path: Path) -> None:
    client, _ = _auth_client(tmp_path)
    assert client.get("/health/live").status_code == 200


def test_valid_token_allows_search(tmp_path: Path) -> None:
    client, tokens = _auth_client(tmp_path)
    token = tokens.issue(workspace_id=WS, scopes=["query", "ingest"])
    resp = client.post(
        f"/v1/workspaces/{WS}/search",
        json={"query": "x", "limit": 3},
        headers={"Authorization": f"Bearer {token}"},
    )
    # Auth must pass; empty index may return 404/400 from query layer
    assert resp.status_code not in {401, 403}, resp.text
    assert resp.status_code in {200, 404, 400}


def test_wrong_scope_denied(tmp_path: Path) -> None:
    client, tokens = _auth_client(tmp_path)
    token = tokens.issue(workspace_id=WS, scopes=["query"])
    resp = client.post(
        f"/v1/workspaces/{WS}/documents",
        files={"file": ("a.md", b"# hi\n", "text/markdown")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_revoked_token_denied(tmp_path: Path) -> None:
    client, tokens = _auth_client(tmp_path)
    token = tokens.issue(workspace_id=WS, scopes=["query"])
    tokens.revoke(token)
    resp = client.post(
        f"/v1/workspaces/{WS}/search",
        json={"query": "x", "limit": 3},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_async_ingest_requires_ingest_scope(tmp_path: Path) -> None:
    client, tokens = _auth_client(tmp_path)
    token = tokens.issue(workspace_id=WS, scopes=["query"])
    resp = client.post(
        f"/v1/workspaces/{WS}/async-ingestions",
        files={"file": ("a.md", b"# hi\n", "text/markdown")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403
