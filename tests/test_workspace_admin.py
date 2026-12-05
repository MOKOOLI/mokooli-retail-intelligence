from datetime import datetime, timedelta, timezone

import pytest

from mokooli.access_control import AccessDenied, WorkspaceMembership, WorkspaceRole
from mokooli.identity import IdentityPrincipal, principal_from_oidc_claims
from mokooli.workspace_admin import (
    ensure_last_owner_preserved, hash_invitation_token, issue_invitation_secret,
    normalize_email, require_member_management, validate_invitation_acceptance,
)


def test_invitation_secret_is_random_and_only_digest_is_storage_value():
    first, second = issue_invitation_secret(), issue_invitation_secret()
    assert first.token != second.token
    assert first.token_hash == hash_invitation_token(first.token)
    assert first.token != first.token_hash
    assert len(first.token_hash) == 64


def test_invitation_token_rejects_short_values():
    with pytest.raises(ValueError):
        hash_invitation_token("short")


def test_email_normalization():
    assert normalize_email("  Person@Example.COM ") == "person@example.com"
    with pytest.raises(ValueError):
        normalize_email("not-an-email")


def test_verified_matching_email_can_accept_invitation():
    principal = principal_from_oidc_claims(
        {"sub": "issuer|subject-1", "iss": "https://issuer.example", "aud": "client-id",
         "email": "Person@example.com", "email_verified": True},
        expected_issuer="https://issuer.example", expected_audience="client-id",
    )
    membership = validate_invitation_acceptance(
        principal=principal, workspace_id="workspace-1", invitation_email="person@example.com",
        invitation_role=WorkspaceRole.ANALYST, invitation_status="pending",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
    )
    assert membership.user_id == "issuer|subject-1"
    assert membership.workspace_id == "workspace-1"
    assert membership.role == WorkspaceRole.ANALYST


def test_unverified_or_mismatched_email_cannot_accept():
    unverified = IdentityPrincipal(subject="sub", issuer="https://issuer", email="x@example.com")
    with pytest.raises(AccessDenied, match="verified email"):
        validate_invitation_acceptance(
            principal=unverified, workspace_id="workspace-1", invitation_email="x@example.com",
            invitation_role=WorkspaceRole.VIEWER, invitation_status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )
    verified = IdentityPrincipal(
        subject="sub", issuer="https://issuer", email="x@example.com", email_verified=True
    )
    with pytest.raises(AccessDenied, match="different email"):
        validate_invitation_acceptance(
            principal=verified, workspace_id="workspace-1", invitation_email="other@example.com",
            invitation_role=WorkspaceRole.VIEWER, invitation_status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )


def test_expired_or_revoked_invitation_is_rejected():
    principal = IdentityPrincipal(
        subject="sub", issuer="https://issuer", email="x@example.com", email_verified=True
    )
    with pytest.raises(AccessDenied, match="expired"):
        validate_invitation_acceptance(
            principal=principal, workspace_id="workspace-1", invitation_email="x@example.com",
            invitation_role=WorkspaceRole.VIEWER, invitation_status="pending",
            expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
        )
    with pytest.raises(AccessDenied, match="no longer pending"):
        validate_invitation_acceptance(
            principal=principal, workspace_id="workspace-1", invitation_email="x@example.com",
            invitation_role=WorkspaceRole.VIEWER, invitation_status="revoked",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )


def test_owner_cannot_be_invited():
    principal = IdentityPrincipal(
        subject="sub", issuer="https://issuer", email="x@example.com", email_verified=True
    )
    with pytest.raises(AccessDenied, match="cannot be assigned"):
        validate_invitation_acceptance(
            principal=principal, workspace_id="workspace-1", invitation_email="x@example.com",
            invitation_role=WorkspaceRole.OWNER, invitation_status="pending",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=1),
        )


def test_last_active_owner_cannot_be_demoted_or_suspended():
    owner = WorkspaceMembership("workspace", "owner-1", WorkspaceRole.OWNER)
    analyst = WorkspaceMembership("workspace", "analyst-1", WorkspaceRole.ANALYST)
    with pytest.raises(AccessDenied, match="at least one active owner"):
        ensure_last_owner_preserved(
            [owner, analyst], target_user_id="owner-1",
            new_role=WorkspaceRole.ADMIN, new_status="active",
        )
    with pytest.raises(AccessDenied, match="at least one active owner"):
        ensure_last_owner_preserved(
            [owner, analyst], target_user_id="owner-1",
            new_role=WorkspaceRole.OWNER, new_status="suspended",
        )


def test_owner_can_be_demoted_when_another_active_owner_exists():
    owner = WorkspaceMembership("workspace", "owner-1", WorkspaceRole.OWNER)
    second_owner = WorkspaceMembership("workspace", "owner-2", WorkspaceRole.OWNER)
    ensure_last_owner_preserved(
        [owner, second_owner], target_user_id="owner-1",
        new_role=WorkspaceRole.ADMIN, new_status="active",
    )


def test_only_owner_or_admin_can_manage_members():
    viewer = WorkspaceMembership("workspace", "viewer", WorkspaceRole.VIEWER)
    with pytest.raises(AccessDenied):
        require_member_management(viewer, workspace_id="workspace")
