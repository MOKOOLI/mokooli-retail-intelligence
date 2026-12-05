from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import UUID

import pytest

from mokooli.access_control import AccessDenied, WorkspaceMembership, WorkspaceRole
from mokooli.invitations import create_invitation, revoke_invitation


INVITATION_ID = "9a7f2e36-54c5-4e31-9b9e-6f7a8a6e4a10"


class Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class Connection:
    def __init__(self, invitation_row=None):
        self.calls = []
        self.invitation_row = invitation_row or (UUID(INVITATION_ID),)

    def execute(self, query, params):
        self.calls.append((query, params))
        if "INSERT INTO workspace_invitations" in query:
            return Result(self.invitation_row)
        if "UPDATE workspace_invitations" in query:
            return Result(self.invitation_row)
        if "INSERT INTO audit_events" in query:
            return Result((42, datetime(2026, 12, 5, tzinfo=timezone.utc)))
        raise AssertionError("Unexpected SQL statement")


def context(role=WorkspaceRole.ADMIN, invitation_row=None):
    connection = Connection(invitation_row=invitation_row)
    membership = WorkspaceMembership(
        workspace_id="workspace-123",
        user_id="oidc|admin-1",
        role=role,
        status="active",
    )
    return SimpleNamespace(connection=connection, membership=membership), connection


def test_create_invitation_persists_only_token_hash_and_audits():
    authorized, connection = context()
    created = create_invitation(
        authorized, email=" Retail.Team@Example.com ", role=WorkspaceRole.ANALYST
    )
    insert_sql, insert_params = connection.calls[0]
    assert "INSERT INTO workspace_invitations" in insert_sql
    assert insert_params[1] == "retail.team@example.com"
    assert insert_params[2] == "analyst"
    assert insert_params[3] != created.token
    assert len(insert_params[3]) == 64
    assert created.token not in repr(connection.calls)
    assert connection.calls[1][0].strip().startswith("INSERT INTO audit_events")
    assert created.invitation_id == INVITATION_ID


def test_create_invitation_rejects_owner_role_before_database_write():
    authorized, connection = context()
    with pytest.raises(ValueError):
        create_invitation(authorized, email="owner@example.com", role=WorkspaceRole.OWNER)
    assert connection.calls == []


@pytest.mark.parametrize("role", [WorkspaceRole.ANALYST, WorkspaceRole.VIEWER])
def test_non_admin_cannot_create_or_revoke_invitations(role):
    authorized, connection = context(role=role)
    with pytest.raises(AccessDenied):
        create_invitation(authorized, email="person@example.com", role=WorkspaceRole.VIEWER)
    with pytest.raises(AccessDenied):
        revoke_invitation(authorized, invitation_id=INVITATION_ID)
    assert connection.calls == []


def test_revoke_updates_only_pending_invitation_and_audits():
    authorized, connection = context()
    assert revoke_invitation(authorized, invitation_id=INVITATION_ID) is True
    sql, params = connection.calls[0]
    assert "status = 'pending'" in sql
    assert params == (INVITATION_ID, "workspace-123")
    assert connection.calls[1][0].strip().startswith("INSERT INTO audit_events")


def test_revoke_returns_false_without_audit_when_not_pending_or_not_found():
    authorized, connection = context(invitation_row=None)
    connection.invitation_row = None
    assert revoke_invitation(authorized, invitation_id=INVITATION_ID) is False
    assert len(connection.calls) == 1


def test_revoke_rejects_malformed_identifier_before_database_write():
    authorized, connection = context()
    with pytest.raises(ValueError):
        revoke_invitation(authorized, invitation_id="not-a-uuid")
    assert connection.calls == []


def test_create_invitation_normalizes_string_role_input():
    authorized, connection = context()
    created = create_invitation(
        authorized, email="person@example.com", role="analyst"
    )
    assert created.role is WorkspaceRole.ANALYST
    assert connection.calls[0][1][2] == "analyst"


def test_create_invitation_rejects_unknown_role_without_database_write():
    authorized, connection = context()
    with pytest.raises(ValueError):
        create_invitation(
            authorized, email="person@example.com", role="superuser"
        )
    assert connection.calls == []
