"""Read-only workspace governance view models for the Streamlit pilot.

The UI must not imply that members, invitations, audit events or connectors are
live until authenticated database-backed adapters are configured.
"""
from __future__ import annotations

from mokooli.access_control import ROLE_PERMISSIONS, WorkspacePermission, WorkspaceRole

PERMISSION_LABELS = {
    WorkspacePermission.VIEW_DASHBOARD: "View dashboards",
    WorkspacePermission.EXPORT_DATA: "Export data",
    WorkspacePermission.UPLOAD_DATA: "Upload data",
    WorkspacePermission.MANAGE_STORES: "Manage stores",
    WorkspacePermission.MANAGE_CONNECTORS: "Manage connectors",
    WorkspacePermission.MANAGE_MEMBERS: "Manage members",
    WorkspacePermission.MANAGE_BILLING: "Manage billing",
    WorkspacePermission.DELETE_WORKSPACE: "Delete workspace",
}


def build_role_matrix() -> list[dict[str, str]]:
    """Return a display-ready matrix derived from the canonical access policy."""
    rows: list[dict[str, str]] = []
    for role in WorkspaceRole:
        permissions = ROLE_PERMISSIONS[role]
        row = {"Role": role.value.title()}
        row.update({
            label: ("Allowed" if permission in permissions else "—")
            for permission, label in PERMISSION_LABELS.items()
        })
        rows.append(row)
    return rows


def workspace_capability_status(*, database_connected: bool = False) -> list[dict[str, str]]:
    """Describe the pilot's known integration state without inferring readiness."""
    return [
        {"Capability": "Identity provider / sign-in", "Status": "Not connected", "Detail": "OIDC validation primitives exist; no provider or live login is configured."},
        {"Capability": "Workspace membership database", "Status": ("Connected" if database_connected else "Not connected"), "Detail": ("Dedicated PostgreSQL is reachable with the restricted runtime role; workspace APIs are not yet wired into this UI." if database_connected else "PostgreSQL schema exists; live connectivity has not been verified from this service.")},
        {"Capability": "Member invitations / email", "Status": "Not connected", "Detail": "Secure token and acceptance rules exist; transactional repository and email delivery are not implemented."},
        {"Capability": "Audit event timeline", "Status": "Not connected", "Detail": "Audit schema foundation exists; no live event writer or viewer is connected."},
        {"Capability": "Data connectors", "Status": "Not connected", "Detail": "Connector credential references are modelled; no provider integration is active."},
    ]
