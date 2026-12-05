from pathlib import Path
import re


def test_atomic_invitation_acceptance_is_locked_scoped_and_audited():
    sql = (
        Path(__file__).parents[1] / "sql" / "004_atomic_invitation_acceptance.sql"
    ).read_text().lower()
    assert "security definer" in sql
    assert "set row_security = off" in sql
    assert "rolbypassrls" in sql
    assert "where wi.token_hash = p_token_hash" in sql
    assert "select wi.id, wi.workspace_id, wi.email, wi.role, wi.token_hash" in sql
    assert "membership.workspace_id = invitation.workspace_id" in sql
    assert "for update" in sql
    assert "invitation.status <> 'pending'" in sql
    assert "invitation.expires_at <= now()" in sql
    assert "invitation.email <> trusted_email" in sql
    assert "trusted_email_verified is distinct from 'true'" in sql
    assert "insert into public.workspace_memberships" in sql
    assert "set status = 'accepted'" in sql
    assert "insert into public.audit_events" in sql
    assert "revoke all on function accept_workspace_invitation(char(64)) from public" in sql


def test_acceptance_function_does_not_accept_browser_identity_arguments():
    sql = (
        Path(__file__).parents[1] / "sql" / "004_atomic_invitation_acceptance.sql"
    ).read_text().lower()
    match = re.search(
        r"create or replace function accept_workspace_invitation\((.*?)\)\s*returns",
        sql,
        flags=re.DOTALL,
    )
    assert match is not None
    signature = match.group(1)
    assert "p_token_hash char(64)" in signature
    assert "p_user_id" not in signature
    assert "p_email" not in signature
    assert "p_workspace_id" not in signature
