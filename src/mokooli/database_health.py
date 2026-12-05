"""Safe runtime connectivity diagnostics for the dedicated PostgreSQL database."""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Callable


RLS_TABLES = [
    "workspaces",
    "workspace_memberships",
    "stores",
    "connector_credentials",
    "sync_runs",
    "audit_events",
    "workspace_invitations",
]


@dataclass(frozen=True)
class DatabaseHealth:
    configured: bool
    connected: bool
    database: str | None = None
    role: str | None = None
    forced_rls_tables: int = 0
    detail: str = ""


def _default_connect(dsn: str) -> Any:
    import psycopg

    return psycopg.connect(dsn, connect_timeout=5)


def check_database_health(
    *,
    dsn: str | None = None,
    connect: Callable[[str], Any] | None = None,
) -> DatabaseHealth:
    """Check connectivity and forced-RLS coverage without returning secrets."""
    connection_string = dsn or os.getenv("DATABASE_URL")
    if not connection_string:
        return DatabaseHealth(
            configured=False,
            connected=False,
            detail="DATABASE_URL is not configured on this service.",
        )

    connector = connect or _default_connect
    try:
        with connector(connection_string) as connection:
            row = connection.execute(
                """
                SELECT current_database(),
                       current_user,
                       count(*) FILTER (
                           WHERE c.relrowsecurity AND c.relforcerowsecurity
                       )::int AS forced_rls_tables
                FROM pg_class AS c
                JOIN pg_namespace AS n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relkind = 'r'
                  AND c.relname = ANY(%s)
                """,
                (RLS_TABLES,),
            ).fetchone()
        if row is None:
            raise RuntimeError("Database health query returned no result.")
        database, role, forced_rls_tables = row
        return DatabaseHealth(
            configured=True,
            connected=True,
            database=str(database),
            role=str(role),
            forced_rls_tables=int(forced_rls_tables),
            detail="Database connection verified; workspace operations remain gated by authentication and repository wiring.",
        )
    except Exception as exc:
        return DatabaseHealth(
            configured=True,
            connected=False,
            detail=f"Database connection could not be verified ({type(exc).__name__}).",
        )
