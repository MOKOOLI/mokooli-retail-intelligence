import pytest

from mokooli.access_control import (
    AccessDenied,
    WorkspaceMembership,
    WorkspacePermission,
    WorkspaceRole,
    require_workspace_permission,
)
from mokooli.identity import IdentityError, principal_from_oidc_claims


def test_oidc_claims_create_stable_principal():
    principal = principal_from_oidc_claims(
        {
            "sub": "provider|user-123",
            "iss": "https://identity.example/",
            "aud": ["retail-app", "other-client"],
            "email": " ANALYST@EXAMPLE.COM ",
            "name": "Retail Analyst",
            "role": "owner",
        },
        expected_issuer="https://identity.example",
        expected_audience="retail-app",
    )
    assert principal.subject == "provider|user-123"
    assert principal.issuer == "https://identity.example"
    assert principal.email == "analyst@example.com"
    assert principal.display_name == "Retail Analyst"
    assert not hasattr(principal, "role")


@pytest.mark.parametrize(
    ("claims", "issuer", "audience"),
    [
        ({"iss": "https://id.example", "aud": "app"}, "https://id.example", "app"),
        ({"sub": "u", "iss": "https://wrong.example", "aud": "app"}, "https://id.example", "app"),
        ({"sub": "u", "iss": "https://id.example", "aud": "other"}, "https://id.example", "app"),
    ],
)
def test_oidc_claims_reject_missing_or_mismatched_trust_claims(claims, issuer, audience):
    with pytest.raises(IdentityError):
        principal_from_oidc_claims(claims, expected_issuer=issuer, expected_audience=audience)


def test_oidc_claims_require_configured_issuer_and_audience():
    with pytest.raises(IdentityError):
        principal_from_oidc_claims(
            {"sub": "u", "iss": "https://id.example", "aud": "app"},
            expected_issuer="",
            expected_audience="app",
        )


def test_viewer_can_read_but_cannot_upload_or_export():
    membership = WorkspaceMembership("workspace-a", "user-1", WorkspaceRole.VIEWER)
    assert require_workspace_permission(
        membership,
        expected_workspace_id="workspace-a",
        permission=WorkspacePermission.VIEW_DASHBOARD,
    ) == membership
    for permission in (WorkspacePermission.UPLOAD_DATA, WorkspacePermission.EXPORT_DATA):
        with pytest.raises(AccessDenied):
            require_workspace_permission(
                membership,
                expected_workspace_id="workspace-a",
                permission=permission,
            )


def test_analyst_can_upload_but_cannot_manage_members_or_connectors():
    membership = WorkspaceMembership("workspace-a", "user-2", WorkspaceRole.ANALYST)
    for permission in (WorkspacePermission.UPLOAD_DATA, WorkspacePermission.VIEW_DASHBOARD):
        require_workspace_permission(
            membership,
            expected_workspace_id="workspace-a",
            permission=permission,
        )
    for permission in (WorkspacePermission.MANAGE_MEMBERS, WorkspacePermission.MANAGE_CONNECTORS):
        with pytest.raises(AccessDenied):
            require_workspace_permission(
                membership,
                expected_workspace_id="workspace-a",
                permission=permission,
            )


def test_membership_is_bound_to_exact_workspace_and_active_state():
    for membership in (
        WorkspaceMembership("workspace-b", "user-1", WorkspaceRole.OWNER),
        WorkspaceMembership("workspace-a", "user-1", WorkspaceRole.OWNER, status="suspended"),
        None,
    ):
        with pytest.raises(AccessDenied):
            require_workspace_permission(
                membership,
                expected_workspace_id="workspace-a",
                permission=WorkspacePermission.VIEW_DASHBOARD,
            )


def test_only_owner_can_delete_workspace():
    admin = WorkspaceMembership("workspace-a", "admin-1", WorkspaceRole.ADMIN)
    owner = WorkspaceMembership("workspace-a", "owner-1", WorkspaceRole.OWNER)
    with pytest.raises(AccessDenied):
        require_workspace_permission(
            admin,
            expected_workspace_id="workspace-a",
            permission=WorkspacePermission.DELETE_WORKSPACE,
        )
    require_workspace_permission(
        owner,
        expected_workspace_id="workspace-a",
        permission=WorkspacePermission.DELETE_WORKSPACE,
    )
