"""Transaction-scoped PostgreSQL workspace authorization.

No browser-supplied identity or role is trusted here. The caller must pass an
IdentityPrincipal created from the authenticated server-side OIDC session.
The requested workspace UUID is only a selector; PostgreSQL RLS and the
membership row determine whether the principal may enter it.
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Callable, Iterator
from uuid import UUID

from mokooli.access_control import (
    AccessDenied,
    WorkspaceMembership,
    WorkspacePermission,
    WorkspaceRole,
    require_workspace_permission,
)
from mokooli.identity import IdentityPrincipal


class DatabaseConfigurationError(RuntimeError):
    """Raised when the PostgreSQL connection is not configured."""


@dataclass(frozen=True)
class AuthorizedWorkspace:
    connection: Any
    membership: WorkspaceMembership


def _default_connect(dsn: str) -> Any:
    try:
        import psycopg
    except ImportError as exc:
        raise DatabaseConfigurationError(
            "PostgreSQL support is not installed. Install the project dependencies."
        ) from exc
    return psycopg.connect(dsn)


def _canonical_workspace_id(workspace_id: str) -> str:
    try:
        return str(UUID(workspace_id))
    except (ValueError, TypeError, AttributeError) as exc:
        raise AccessDenied("A valid workspace identifier is required.") from exc


@contextmanager
def authorized_workspace_transaction(
    principal: IdentityPrincipal,
    workspace_id: str,
    permission: WorkspacePermission,
    *,
    dsn: str | None = None,
    connect: Callable[[str], Any] | None = None,
) -> Iterator[AuthorizedWorkspace]:
    """Open a transaction with verified identity/workspace context and RLS.

    The workspace ID is not treated as authorization. It is installed as a
    transaction-local selector, then PostgreSQL RLS must reveal an active
    membership for the immutable OIDC subject before any caller work runs.
    """
    connection_string = dsn or os.getenv("DATABASE_URL")
    if not connection_string:
        raise DatabaseConfigurationError("DATABASE_URL is not configured.")

    canonical_id = _canonical_workspace_id(workspace_id)
    connector = connect or _default_connect

    with connector(connection_string) as connection:
        with connection.transaction():
            # set_config(..., true) is local to this transaction and is reset
            # automatically on commit/rollback before a pooled connection is reused.
            connection.execute(
                "SELECT set_config('app.user_id', %s, true)",
                (principal.subject,),
            )
            connection.execute(
                "SELECT set_config('app.workspace_id', %s, true)",
                (canonical_id,),
            )
            row = connection.execute(
                """
                SELECT user_id, role, status
                FROM workspace_memberships
                WHERE workspace_id = %s AND user_id = %s
                """,
                (canonical_id, principal.subject),
            ).fetchone()

            if row is None:
                raise AccessDenied("No active membership exists for this workspace.")
            try:
                membership = WorkspaceMembership(
                    workspace_id=canonical_id,
                    user_id=str(row[0]),
                    role=WorkspaceRole(str(row[1])),
                    status=str(row[2]),
                )
            except (ValueError, TypeError, IndexError) as exc:
                raise AccessDenied("Workspace membership data is invalid.") from exc

            require_workspace_permission(
                membership,
                expected_workspace_id=canonical_id,
                permission=permission,
            )
            yield AuthorizedWorkspace(connection=connection, membership=membership)
