"""Workspace member administration primitives.

Invitation tokens are returned once to the caller and only their SHA-256
digest is intended for database storage. Email delivery and persistence remain
adapter responsibilities; never log or persist the raw token.
"""
from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

from mokooli.access_control import (
    AccessDenied, WorkspaceMembership, WorkspacePermission, WorkspaceRole,
    require_workspace_permission,
)
from mokooli.identity import IdentityPrincipal

INVITABLE_ROLES = frozenset({WorkspaceRole.ADMIN, WorkspaceRole.ANALYST, WorkspaceRole.VIEWER})


@dataclass(frozen=True)
class InvitationSecret:
    token: str
    token_hash: str
    expires_at: datetime


def normalize_email(email: str) -> str:
    normalized = email.strip().lower()
    if not normalized or "@" not in normalized or normalized.startswith("@") or normalized.endswith("@"):
        raise ValueError("A valid invitation email address is required.")
    return normalized


def issue_invitation_secret(*, ttl: timedelta = timedelta(days=7)) -> InvitationSecret:
    if ttl <= timedelta(0) or ttl > timedelta(days=30):
        raise ValueError("Invitation lifetime must be between 1 second and 30 days.")
    token = secrets.token_urlsafe(32)
    return InvitationSecret(
        token=token,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        expires_at=datetime.now(timezone.utc) + ttl,
    )


def hash_invitation_token(token: str) -> str:
    if not isinstance(token, str) or len(token) < 32:
        raise ValueError("Invitation token is invalid.")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def validate_invitation_acceptance(
    *,
    principal: IdentityPrincipal,
    workspace_id: str,
    invitation_email: str,
    invitation_role: WorkspaceRole,
    invitation_status: str,
    expires_at: datetime,
    now: datetime | None = None,
) -> WorkspaceMembership:
    """Validate verified-email binding and expiry before a DB transaction accepts."""
    if not workspace_id.strip():
        raise ValueError("A trusted workspace identifier is required.")
    if not principal.email or not principal.email_verified:
        raise AccessDenied("A verified email address is required to accept an invitation.")
    if normalize_email(principal.email) != normalize_email(invitation_email):
        raise AccessDenied("This invitation belongs to a different email address.")
    if invitation_status != "pending":
        raise AccessDenied("This invitation is no longer pending.")
    current_time = now or datetime.now(timezone.utc)
    if expires_at.tzinfo is None or expires_at <= current_time:
        raise AccessDenied("This invitation has expired.")
    if invitation_role not in INVITABLE_ROLES:
        raise AccessDenied("This role cannot be assigned through an invitation.")
    return WorkspaceMembership(
        workspace_id=workspace_id,
        user_id=principal.subject,
        role=invitation_role,
        status="active",
    )


def require_member_management(
    actor: WorkspaceMembership | None, *, workspace_id: str
) -> WorkspaceMembership:
    return require_workspace_permission(
        actor,
        expected_workspace_id=workspace_id,
        permission=WorkspacePermission.MANAGE_MEMBERS,
    )


def ensure_last_owner_preserved(
    memberships: Iterable[WorkspaceMembership],
    *,
    target_user_id: str,
    new_role: WorkspaceRole,
    new_status: str,
) -> None:
    """Reject a change that would leave a workspace without an active owner."""
    rows = list(memberships)
    target = next((row for row in rows if row.user_id == target_user_id), None)
    if target is None:
        raise AccessDenied("The target workspace member does not exist.")
    active_owners_after = sum(
        1 for row in rows
        if row.user_id != target_user_id
        and row.status == "active"
        and row.role == WorkspaceRole.OWNER
    )
    if new_status == "active" and new_role == WorkspaceRole.OWNER:
        active_owners_after += 1
    if active_owners_after < 1:
        raise AccessDenied("A workspace must retain at least one active owner.")
