"""Workspace authorization rules independent of the UI and identity provider."""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class AccessDenied(PermissionError):
    """Raised when a workspace membership cannot perform an action."""


class WorkspaceRole(StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    ANALYST = "analyst"
    VIEWER = "viewer"


class WorkspacePermission(StrEnum):
    VIEW_DASHBOARD = "view_dashboard"
    EXPORT_DATA = "export_data"
    UPLOAD_DATA = "upload_data"
    MANAGE_STORES = "manage_stores"
    MANAGE_CONNECTORS = "manage_connectors"
    MANAGE_MEMBERS = "manage_members"
    MANAGE_BILLING = "manage_billing"
    DELETE_WORKSPACE = "delete_workspace"


@dataclass(frozen=True)
class WorkspaceMembership:
    workspace_id: str
    user_id: str
    role: WorkspaceRole
    status: str = "active"


ROLE_PERMISSIONS: dict[WorkspaceRole, frozenset[WorkspacePermission]] = {
    WorkspaceRole.OWNER: frozenset(WorkspacePermission),
    WorkspaceRole.ADMIN: frozenset({
        WorkspacePermission.VIEW_DASHBOARD,
        WorkspacePermission.EXPORT_DATA,
        WorkspacePermission.UPLOAD_DATA,
        WorkspacePermission.MANAGE_STORES,
        WorkspacePermission.MANAGE_CONNECTORS,
        WorkspacePermission.MANAGE_MEMBERS,
    }),
    WorkspaceRole.ANALYST: frozenset({
        WorkspacePermission.VIEW_DASHBOARD,
        WorkspacePermission.EXPORT_DATA,
        WorkspacePermission.UPLOAD_DATA,
    }),
    WorkspaceRole.VIEWER: frozenset({
        WorkspacePermission.VIEW_DASHBOARD,
    }),
}


def require_workspace_permission(
    membership: WorkspaceMembership | None,
    *,
    expected_workspace_id: str,
    permission: WorkspacePermission,
) -> WorkspaceMembership:
    """Fail closed unless an active membership grants the requested permission."""
    if membership is None:
        raise AccessDenied("An active workspace membership is required.")
    if membership.status != "active":
        raise AccessDenied("Workspace membership is not active.")
    if membership.workspace_id != expected_workspace_id:
        raise AccessDenied("Workspace membership does not match the requested workspace.")
    if permission not in ROLE_PERMISSIONS[membership.role]:
        raise AccessDenied("Workspace role does not grant this permission.")
    return membership
