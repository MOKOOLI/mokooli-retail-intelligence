from pathlib import Path


def test_audit_hardening_binds_actor_and_makes_events_append_only():
    sql = (
        Path(__file__).parents[1] / "sql" / "003_audit_log_hardening.sql"
    ).read_text().lower()
    assert "actor_user_id = nullif(current_setting('app.user_id', true), '')" in sql
    assert "create trigger audit_events_immutable" in sql
    assert "before update or delete on audit_events" in sql
    assert "audit events are immutable" in sql
    assert "revoke all on function prevent_audit_event_mutation() from public" in sql
    assert "runtime role must not own table" in sql
