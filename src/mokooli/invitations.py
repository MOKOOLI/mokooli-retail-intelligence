"""Database-backed invitation mutations for an authorized workspace transaction.

The caller must wrap every operation in authorized_workspace_transaction.
Raw invitation tokens are returned once and are never sent to SQL or audit logs.
Email delivery is intentionally an external post-commit responsibility.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable
from uuid import UUID

from mokooli.access_control import WorkspaceMembership
from mokooli.audit import record_audit_event
from mokooli.postgres import AuthorizedWorkspace
from mokooli.workspace_admin import (
    INVITABLE_ROLES,
    InvitationSecret,
    issue_invitation_secret,
    hash_invitation_token,
    normalize_email,
    require_member_management,
)
from mokooli.access_control import WorkspaceRole


@dataclass(frozen=True)
class CreatedInvitation:
    invitation_id: str
    email: str
    role: WorkspaceRole
    token: str
    expires_at: datetime


def create_invitation(
    authorized: AuthorizedWorkspace,
    *,
    email: str,
    role: WorkspaceRole,
    ttl: timedelta = timedelta(days=7),
) -> CreatedInvitation:
    """Create a pending invitation; call inside an authorized DB transaction."""
    membership: WorkspaceMembership = authorized.membership
    require_member_management(membership, workspace_id=membership.workspace_id)
    normalized_email = normalize_email(email)
    try:
        role = WorkspaceRole(role)
    except (ValueError, TypeError) as exc:
        raise ValueError("Only Admin, Analyst, and Viewer roles can be invited.") from exc
    if role not in INVITABLE_ROLES:
        raise ValueError("Only Admin, Analyst, and Viewer roles can be invited.")

    secret: InvitationSecret = issue_invitation_secret(ttl=ttl)
    row = authorized.connection.execute(
        """
        INSERT INTO workspace_invitations (
            workspace_id, email, role, token_hash, invited_by, expires_at
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (
            membership.workspace_id,
            normalized_email,
            role.value,
            secret.token_hash,
            membership.user_id,
            secret.expires_at,
        ),
    ).fetchone()
    if row is None:
        raise RuntimeError("Invitation insert did not return an identifier.")

    invitation_id = str(row[0])
    record_audit_event(
        authorized,
        action="workspace.invitation.created",
        resource_type="invitation",
        resource_id=invitation_id,
        metadata={"invitation_id": invitation_id, "status": "pending"},
    )
    return CreatedInvitation(
        invitation_id=invitation_id,
        email=normalized_email,
        role=role,
        token=secret.token,
        expires_at=secret.expires_at,
    )


def revoke_invitation(
    authorized: AuthorizedWorkspace,
    *,
    invitation_id: str,
) -> bool:
    """Revoke a pending invitation in this workspace; return False if not pending."""
    membership: WorkspaceMembership = authorized.membership
    require_member_management(membership, workspace_id=membership.workspace_id)
    try:
        canonical_id = str(UUID(invitation_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValueError("A valid invitation identifier is required.") from exc

    row = authorized.connection.execute(
        """
        UPDATE workspace_invitations
        SET status = 'revoked', revoked_at = now()
        WHERE id = %s
          AND workspace_id = %s
          AND status = 'pending'
        RETURNING id
        """,
        (canonical_id, membership.workspace_id),
    ).fetchone()
    if row is None:
        return False

    record_audit_event(
        authorized,
        action="workspace.invitation.revoked",
        resource_type="invitation",
        resource_id=canonical_id,
        metadata={"invitation_id": canonical_id, "status": "revoked"},
    )
    return True



def accept_invitation(
    principal: IdentityPrincipal,
    token: str,
    *,
    dsn: str | None = None,
    connect: Callable[[str], Any] | None = None,
) -> WorkspaceMembership:
    """Atomically accept an invitation using a server-validated OIDC principal.

    This operation intentionally does not accept a workspace ID from the
    browser. The database function resolves the workspace from the locked
    invitation row and performs membership + invitation + audit writes in
    one transaction.
    """
    if not principal.subject.strip() or not principal.email or not principal.email_verified:
        raise PermissionError("A verified authenticated email address is required.")
    connection_string = dsn or os.getenv("DATABASE_URL")
    if not connection_string:
        raise RuntimeError("DATABASE_URL is not configured.")
    if connect is None:
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("PostgreSQL support is not installed.") from exc
        connector = psycopg.connect
    else:
        connector = connect

    token_hash = hash_invitation_token(token)
    with connector(connection_string) as connection:
        with connection.transaction():
            connection.execute(
                "SELECT set_config('app.user_id', %s, true)",
                (principal.subject,),
            )
            connection.execute(
                "SELECT set_config('app.email', %s, true)",
                (normalize_email(principal.email),),
            )
            connection.execute(
                "SELECT set_config('app.email_verified', %s, true)",
                ("true",),
            )
            row = connection.execute(
                "SELECT workspace_id, assigned_role FROM accept_workspace_invitation(%s)",
                (token_hash,),
            ).fetchone()
            if row is None:
                raise RuntimeError("Invitation acceptance returned no membership.")
            return WorkspaceMembership(
                workspace_id=str(row[0]),
                user_id=principal.subject,
                role=WorkspaceRole(str(row[1])),
                status="active",
            )
