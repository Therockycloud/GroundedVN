"""S4-RBAC role matrix and tenant isolation tests."""

from __future__ import annotations

import pytest

from groundedvn.adapters.rbac import WorkspaceRegistry, assert_workspace_filter
from groundedvn.domain.errors import ConflictError


def test_role_matrix_editor_cannot_delete() -> None:
    reg = WorkspaceRegistry()
    reg.ensure_workspace("wsp_a")
    reg.add_member(workspace_id="wsp_a", principal_id="u1", role="editor")
    assert reg.has_action("wsp_a", "u1", "upload") is True
    assert reg.has_action("wsp_a", "u1", "delete") is False
    assert reg.has_action("wsp_a", "u1", "activate_index") is False


def test_owner_can_manage_and_activate() -> None:
    reg = WorkspaceRegistry()
    reg.ensure_workspace("wsp_a")
    reg.add_member(workspace_id="wsp_a", principal_id="owner1", role="owner")
    assert reg.has_action("wsp_a", "owner1", "delete") is True
    assert reg.has_action("wsp_a", "owner1", "activate_index") is True
    assert reg.has_action("wsp_a", "owner1", "manage_members") is True


def test_operator_no_query_by_default() -> None:
    reg = WorkspaceRegistry()
    reg.ensure_workspace("wsp_a")
    reg.add_member(workspace_id="wsp_a", principal_id="ops", role="operator")
    assert reg.has_action("wsp_a", "ops", "query") is False
    assert reg.has_action("wsp_a", "ops", "activate_index") is True


def test_cross_workspace_payload_rejected() -> None:
    with pytest.raises(ConflictError, match="cross-workspace"):
        assert_workspace_filter("wsp_a", "wsp_b")


def test_no_cross_workspace_membership_leak() -> None:
    reg = WorkspaceRegistry()
    reg.ensure_workspace("wsp_a")
    reg.ensure_workspace("wsp_b")
    reg.add_member(workspace_id="wsp_a", principal_id="u1", role="viewer")
    assert reg.has_action("wsp_b", "u1", "query") is False
    assert reg.list_workspaces_for("u1") == ["wsp_a"]
