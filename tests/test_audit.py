from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from mokooli.access_control import AccessDenied, WorkspaceMembership, WorkspaceRole
from mokooli.audit import record_audit_event


class InsertResult:
    def fetchone(self):
        return (42, datetime(2026, 12, 5, tzinfo=timezone.utc))


class InsertConnection:
    def __init__(self):
        self.calls = []

    def execute(self, query, params):
        self.calls.append((query, params))
        return InsertResult()


def authorized(role=WorkspaceRole.ADMIN):
    connection = InsertConnection()
    membership = WorkspaceMembership(
        workspace_id="workspace-123",
        user_id="oidc|admin-1",
        role=role,
        status="active",
    )
    return SimpleNamespace(connection=connection, membership=membership), connection


def test_audit_event_uses_authorized_actor_and_workspace():
    context, connection = authorized()
    event = record_audit_event(
        context,
        action="workspace.member.role_changed",
        resource_type="member",
        resource_id="member-7",
        request_id="req-abc",
        metadata={"target_user_id": "oidc|user-7", "target_role": "viewer"},
    )
    assert event.event_id == 42
    query, params = connection.calls[0]
    assert "INSERT INTO audit_events" in query
    assert params[:6] == (
        "workspace-123", "oidc|admin-1", "workspace.member.role_changed",
        "member", "member-7", "req-abc",
    )
    assert '"target_role":"viewer"' in params[6]


@pytest.mark.parametrize("role", [WorkspaceRole.ANALYST, WorkspaceRole.VIEWER])
def test_non_admin_cannot_write_audit_events(role):
    context, connection = authorized(role)
    with pytest.raises(AccessDenied):
        record_audit_event(
            context, action="workspace.member.updated", resource_type="member"
        )
    assert connection.calls == []


@pytest.mark.parametrize(
    "metadata",
    [
        {"email": "person@example.com"},
        {"access_token": "do-not-store"},
        {"unknown_field": "value"},
        {"resource_label": "x" * 257},
        {"nested": {"unsafe": True}},
    ],
)
def test_audit_metadata_rejects_sensitive_or_unbounded_values(metadata):
    context, connection = authorized()
    with pytest.raises(ValueError):
        record_audit_event(
            context, action="workspace.member.updated",
            resource_type="member", metadata=metadata,
        )
    assert connection.calls == []


def test_audit_action_and_resource_type_are_validated():
    context, connection = authorized()
    with pytest.raises(ValueError):
        record_audit_event(context, action="Member Updated", resource_type="member")
    with pytest.raises(ValueError):
        record_audit_event(context, action="workspace.member.updated", resource_type="secret")
    assert connection.calls == []
