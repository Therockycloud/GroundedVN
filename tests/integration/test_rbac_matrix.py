"""S4-RBAC integration: role matrix enforced on API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from groundedvn.adapters.auth import LocalTokenStore
from groundedvn.adapters.rbac import WorkspaceRegistry
from groundedvn.api.app import build_state, create_app
from groundedvn.settings import (
    AliasSettings,
    ApiSettings,
    AuthSettings,
    BaselineConfig,
    PathSettings,
    RbacSettings,
)

WS_A = "wsp_01JGVN0BASE000000000000001"
WS_B = "wsp_01JGVN0BASE000000000000002"


def _rbac_client(
    tmp_path: Path,
    *,
    registry: WorkspaceRegistry | None = None,
) -> tuple[TestClient, LocalTokenStore, WorkspaceRegistry]:
    tokens = LocalTokenStore()
    reg = registry or WorkspaceRegistry()
    reg.ensure_workspace(WS_A, name="A")
    reg.ensure_workspace(WS_B, name="B")
    cfg = BaselineConfig(
        paths=PathSettings(
            data_dir=tmp_path,
            sqlite_path=tmp_path / "m.sqlite3",
            source_root=tmp_path / "sources",
            index_root=tmp_path / "indexes",
        ),
        api=ApiSettings(host="127.0.0.1", auth_required=True),
        auth=AuthSettings(required=True),
        rbac=RbacSettings(enabled=True),
        aliases=AliasSettings(enabled=False),
    )
    state = build_state(config=cfg, tokens=tokens)
    state.workspace_registry = reg
    return TestClient(create_app(state=state)), tokens, reg


def test_rbac_rejects_cross_workspace_token(tmp_path: Path) -> None:
    client, tokens, reg = _rbac_client(tmp_path)
    reg.add_member(workspace_id=WS_A, principal_id="alice", role="editor")
    token = tokens.issue(
        workspace_id=WS_A,
        scopes=["query", "ingest"],
        principal_id="alice",
    )
    resp = client.post(
        f"/v1/workspaces/{WS_B}/search",
        json={"query": "x", "limit": 3},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code in {403, 404}


def test_editor_cannot_delete_document(tmp_path: Path) -> None:
    client, tokens, reg = _rbac_client(tmp_path)
    reg.add_member(workspace_id=WS_A, principal_id="alice", role="editor")
    reg.add_member(workspace_id=WS_A, principal_id="owner1", role="owner")
    owner = tokens.issue(
        workspace_id=WS_A,
        scopes=["ingest", "query", "admin"],
        principal_id="owner1",
    )
    uploaded = client.post(
        f"/v1/workspaces/{WS_A}/documents",
        files={"file": ("x.md", b"# x\n", "text/markdown")},
        headers={"Authorization": f"Bearer {owner}"},
    )
    assert uploaded.status_code == 201
    search = client.post(
        f"/v1/workspaces/{WS_A}/search",
        json={"query": "x", "limit": 1},
        headers={"Authorization": f"Bearer {owner}"},
    )
    document_id = search.json()["hits"][0]["document_id"]
    editor = tokens.issue(
        workspace_id=WS_A,
        scopes=["ingest", "query"],
        principal_id="alice",
    )
    denied = client.delete(
        f"/v1/workspaces/{WS_A}/documents/{document_id}",
        headers={"Authorization": f"Bearer {editor}"},
    )
    assert denied.status_code == 403
