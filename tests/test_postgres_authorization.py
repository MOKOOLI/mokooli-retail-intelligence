from contextlib import contextmanager
from uuid import uuid4

import pytest

from mokooli.access_control import AccessDenied, WorkspacePermission, WorkspaceRole
from mokooli.identity import IdentityPrincipal
from mokooli.postgres import (
    DatabaseConfigurationError,
    authorized_workspace_transaction,
)


class FakeResult:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, row):
        self.row = row
        self.calls = []
        self.transaction_entered = False
        self.transaction_exited = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    @contextmanager
    def transaction(self):
        self.transaction_entered = True
        try:
            yield
        except Exception:
            self.transaction_exited = True
            raise
        self.transaction_exited = True

    def execute(self, query, params):
        self.calls.append((query, params))
        if "FROM workspace_memberships" in query:
            return FakeResult(self.row)
        return FakeResult(None)


def principal():
    return IdentityPrincipal(
        subject="oidc|user-123",
        issuer="https://identity.example",
        email="user@example.com",
    )


def test_authorized_workspace_sets_transaction_local_context_before_membership_lookup():
    workspace_id = str(uuid4())
    connection = FakeConnection(("oidc|user-123", "analyst", "active"))

    with authorized_workspace_transaction(
        principal(),
        workspace_id,
        WorkspacePermission.UPLOAD_DATA,
        dsn="postgresql://test",
        connect=lambda dsn: connection,
    ) as authorized:
        assert authorized.membership.role == WorkspaceRole.ANALYST
        assert authorized.connection is connection

    assert connection.transaction_entered and connection.transaction_exited
    assert connection.calls[0][1] == ("oidc|user-123",)
    assert connection.calls[1][1] == (workspace_id,)
    assert "FROM workspace_memberships" in connection.calls[2][0]


def test_viewer_is_denied_upload_before_application_work():
    workspace_id = str(uuid4())
    connection = FakeConnection(("oidc|user-123", "viewer", "active"))

    with pytest.raises(AccessDenied):
        with authorized_workspace_transaction(
            principal(),
            workspace_id,
            WorkspacePermission.UPLOAD_DATA,
            dsn="postgresql://test",
            connect=lambda dsn: connection,
        ):
            pytest.fail("Unauthorized code must never execute")

    assert connection.transaction_exited


def test_missing_membership_fails_closed():
    connection = FakeConnection(None)
    with pytest.raises(AccessDenied, match="No active membership"):
        with authorized_workspace_transaction(
            principal(),
            str(uuid4()),
            WorkspacePermission.VIEW_DASHBOARD,
            dsn="postgresql://test",
            connect=lambda dsn: connection,
        ):
            pytest.fail("Code must not run without membership")


def test_suspended_membership_fails_closed():
    connection = FakeConnection(("oidc|user-123", "owner", "suspended"))
    with pytest.raises(AccessDenied, match="not active"):
        with authorized_workspace_transaction(
            principal(),
            str(uuid4()),
            WorkspacePermission.VIEW_DASHBOARD,
            dsn="postgresql://test",
            connect=lambda dsn: connection,
        ):
            pytest.fail("Code must not run for suspended membership")


def test_invalid_workspace_identifier_is_rejected_before_connecting():
    called = False

    def connect(_dsn):
        nonlocal called
        called = True
        raise AssertionError("Database must not be contacted")

    with pytest.raises(AccessDenied, match="valid workspace"):
        with authorized_workspace_transaction(
            principal(),
            "not-a-uuid",
            WorkspacePermission.VIEW_DASHBOARD,
            dsn="postgresql://test",
            connect=connect,
        ):
            pass
    assert not called


def test_missing_database_url_is_a_configuration_error(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(DatabaseConfigurationError):
        with authorized_workspace_transaction(
            principal(),
            str(uuid4()),
            WorkspacePermission.VIEW_DASHBOARD,
        ):
            pass
