from pathlib import Path


def test_tenancy_migration_enables_rls_for_every_tenant_table():
    sql = (Path(__file__).parents[1] / "sql" / "001_saas_tenancy.sql").read_text()
    tables = [
        "workspaces",
        "workspace_memberships",
        "stores",
        "connector_credentials",
        "sync_runs",
        "audit_events",
    ]
    for table in tables:
        assert f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in sql
        assert f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in sql


def test_connector_schema_stores_secret_reference_not_raw_token():
    sql = (Path(__file__).parents[1] / "sql" / "001_saas_tenancy.sql").read_text().lower()
    assert "secret_reference text not null" in sql
    assert "access_token text" not in sql
    assert "refresh_token text" not in sql


def test_workspace_context_is_transaction_local_in_documentation():
    docs = (Path(__file__).parents[1] / "docs" / "POSTGRES_TENANCY.md").read_text()
    assert "set_config('app.user_id'" in docs
    assert "set_config('app.workspace_id'" in docs
    assert "transaction-local" in docs
    assert "not authentication" in docs


def test_workspace_invitation_migration_hashes_tokens_and_guards_last_owner():
    sql = (Path(__file__).parents[1] / "sql" / "002_workspace_invitations.sql").read_text().lower()
    assert "token_hash char(64) not null unique" in sql
    assert "where status = 'pending'" in sql
    assert "alter table workspace_invitations force row level security" in sql
    assert "prevent_last_active_workspace_owner" in sql
    assert "a workspace must retain at least one active owner" in sql
    assert "revoke all on function prevent_last_active_workspace_owner() from public" in sql
