"""S4-RBAC: workspace membership and role matrix (local reference)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from groundedvn.domain.errors import ConflictError, NotFoundError, ValidationError

WorkspaceRole = Literal["viewer", "editor", "owner", "operator"]

# Blueprint §14.5 action matrix
ROLE_ACTIONS: dict[WorkspaceRole, set[str]] = {
    "viewer": {"query", "view_docs"},
    "editor": {"query", "view_docs", "upload"},
    "owner": {
        "query",
        "view_docs",
        "upload",
        "delete",
        "activate_index",
        "manage_members",
        "view_ops",
    },
    "operator": {"activate_index", "view_ops", "view_metadata"},
}

ACTION_TO_LEGACY_SCOPE = {
    "query": "query",
    "view_docs": "read_only",
    "upload": "ingest",
    "delete": "ingest",
    "activate_index": "admin",
    "manage_members": "admin",
    "view_ops": "admin",
    "view_metadata": "read_only",
}


@dataclass
class WorkspaceRecord:
    workspace_id: str
    name: str = ""


@dataclass
class MemberRecord:
    workspace_id: str
    principal_id: str
    role: WorkspaceRole


@dataclass
class WorkspaceRegistry:
    """In-memory multi-workspace membership (tests / single-process)."""

    workspaces: dict[str, WorkspaceRecord] = field(default_factory=dict)
    members: dict[tuple[str, str], MemberRecord] = field(default_factory=dict)

    def ensure_workspace(self, workspace_id: str, *, name: str = "") -> WorkspaceRecord:
        if workspace_id not in self.workspaces:
            self.workspaces[workspace_id] = WorkspaceRecord(workspace_id=workspace_id, name=name)
        return self.workspaces[workspace_id]

    def add_member(
        self,
        *,
        workspace_id: str,
        principal_id: str,
        role: WorkspaceRole,
    ) -> MemberRecord:
        if workspace_id not in self.workspaces:
            raise NotFoundError(f"workspace not found: {workspace_id}")
        if role not in ROLE_ACTIONS:
            raise ValidationError(f"unknown role: {role}")
        key = (workspace_id, principal_id)
        if key in self.members:
            raise ConflictError("member already exists")
        rec = MemberRecord(workspace_id=workspace_id, principal_id=principal_id, role=role)
        self.members[key] = rec
        return rec

    def get_member(self, workspace_id: str, principal_id: str) -> MemberRecord | None:
        return self.members.get((workspace_id, principal_id))

    def has_action(self, workspace_id: str, principal_id: str, action: str) -> bool:
        member = self.get_member(workspace_id, principal_id)
        if member is None:
            return False
        return action in ROLE_ACTIONS[member.role]

    def list_workspaces_for(self, principal_id: str) -> list[str]:
        return sorted({m.workspace_id for m in self.members.values() if m.principal_id == principal_id})


def route_action(path: str, method: str) -> str:
    """Map HTTP route to blueprint §14.5 RBAC action."""
    if method == "DELETE":
        return "delete"
    if method == "POST":
        if "/async-deletions" in path:
            return "delete"
        if "/async-ingestions" in path or (
            "/documents" in path and "/async" not in path
        ):
            return "upload"
        if "/indexes/" in path and path.rstrip("/").endswith("/activate"):
            return "activate_index"
        if path.rstrip("/").endswith("/rollback"):
            return "activate_index"
        if "/search" in path or "/answer" in path or "/query" in path:
            return "query"
    if method == "GET":
        if "/async-ingestions" in path or "/async-deletions" in path:
            return "view_docs"
    return "query" if method in {"GET", "POST"} else "view_docs"


def assert_workspace_filter(payload_workspace_id: str, request_workspace_id: str) -> None:
    """Mandatory isolation check for retrieval payloads."""
    if payload_workspace_id != request_workspace_id:
        raise ConflictError("cross-workspace payload rejected")
