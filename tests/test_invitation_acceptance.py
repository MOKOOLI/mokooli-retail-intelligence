from contextlib import contextmanager
from types import SimpleNamespace
from uuid import UUID

import pytest

from mokooli.access_control import WorkspaceRole
from mokooli.identity import IdentityPrincipal
from mokooli.invitations import accept_invitation


class FakeConnection:
    def __init__(self, row):
        self.row = row
        self.calls = []
        self.transaction_count = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    @contextmanager
    def transaction(self):
        self.transaction_count += 1
        yield

    def execute(self, query, params):
        self.calls.append((query, params))
        if "accept_workspace_invitation" in query:
            return SimpleNamespace(fetchone=lambda: self.row)
        return SimpleNamespace(fetchone=lambda: None)


class FakeConnector:
    def __init__(self, connection):
        self.connection = connection
        self.dsn = None

    def __call__(self, dsn):
        self.dsn = dsn
        return self.connection


def principal(email="member@example.com", verified=True):
    return IdentityPrincipal(
        subject="oidc|member-1",
        issuer="https://issuer.example",
        email=email,
        email_verified=verified,
    )


def test_accept_invitation_sets_trusted_context_and_calls_atomic_function():
    workspace_id = UUID("f33c5f3b-8c4f-4e14-bc7a-8dcb8ef3a610")
    connection = FakeConnection((workspace_id, "analyst"))
    connector = FakeConnector(connection)
    result = accept_invitation(principal(), "x" * 40, dsn="postgresql://test", connect=connector)

    assert result.workspace_id == str(workspace_id)
    assert result.user_id == "oidc|member-1"
    assert result.role is WorkspaceRole.ANALYST
    assert connection.transaction_count == 1
    assert connection.calls[0][1] == ("oidc|member-1",)
    assert connection.calls[1][1] == ("member@example.com",)
    assert connection.calls[2][1] == ("true",)
    assert "accept_workspace_invitation" in connection.calls[3][0]
    assert len(connection.calls[3][1][0]) == 64
    assert "x" * 40 not in repr(connection.calls)


@pytest.mark.parametrize(
    "identity",
    [
        IdentityPrincipal("oidc|member-1", "https://issuer.example", None, None, False),
        IdentityPrincipal("oidc|member-1", "https://issuer.example", "member@example.com", None, False),
    ],
)
def test_accept_invitation_requires_verified_email_before_connect(identity):
    called = []
    with pytest.raises(PermissionError):
        accept_invitation(identity, "x" * 40, dsn="postgresql://test", connect=lambda _: called.append(True))
    assert called == []


def test_accept_invitation_rejects_short_token_before_connect():
    called = []
    with pytest.raises(ValueError):
        accept_invitation(principal(), "short", dsn="postgresql://test", connect=lambda _: called.append(True))
    assert called == []
