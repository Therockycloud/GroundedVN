"""S4-RBAC integration: multi-workspace registry wiring."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from groundedvn.adapters.auth import LocalTokenStore
from groundedvn.adapters.rbac import WorkspaceRegistry
from groundedvn.api.app import build_state, create_app
from groundedvn.observability.audit import RedactedAuditLog
from groundedvn.settings import (
    ApiSettings,
    AuthSettings,
    BaselineConfig,
    PathSettings,
    RbacSettings,
)

WS_A = "wsp_01JGVN0BASE000000000000001"
WS_B = "wsp_01JGVN0BASE000000000000002"


def test_rbac_enabled_rejects_unknown_workspace_member(tmp_path: Path) -> None:
    tokens = LocalTokenStore()
    registry = WorkspaceRegistry()
    registry.ensure_workspace(WS_A, name="A")
    registry.ensure_workspace(WS_B, name="B")
    registry.add_member(workspace_id=WS_A, principal_id="alice", role="editor")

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
    )
    state = build_state(config=cfg, tokens=tokens)
    state.workspace_registry = registry  # type: ignore[attr-defined]
    client = TestClient(create_app(state=state))

    # Token scoped to WS_A cannot hit WS_B even if issued for A
    token = tokens.issue(workspace_id=WS_A, scopes=["query", "ingest"])
    resp = client.post(
        f"/v1/workspaces/{WS_B}/search",
        json={"query": "x", "limit": 3},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code in {403, 404}
