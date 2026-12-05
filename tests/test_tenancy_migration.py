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
