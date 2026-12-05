from pathlib import Path


def test_last_owner_guard_allows_workspace_foreign_key_cascades():
    sql = (
        Path(__file__).parents[1] / "sql" / "002_workspace_invitations.sql"
    ).read_text().lower()
    assert "tg_op = 'delete' and pg_trigger_depth() > 1" in sql
    assert "a workspace must retain at least one active owner" in sql
