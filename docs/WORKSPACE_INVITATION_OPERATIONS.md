# Workspace invitation operations

## Create and revoke

Call `create_invitation` and `revoke_invitation` only inside
`authorized_workspace_transaction(principal, workspace_id, MANAGE_MEMBERS)`.
Both operations derive workspace and actor identity from the authorized
membership. The database transaction must include the audit insert so an
audit failure rolls back the invitation mutation.

Creation normalizes the recipient email, allows only Admin/Analyst/Viewer,
stores only a SHA-256 token digest, and returns the raw token once to the
trusted server caller. The caller may enqueue an email only after the
transaction commits. Never put the raw token in logs, audit metadata, or
database columns.

Revocation updates only a pending invitation whose workspace matches the
authorized membership. A missing, already accepted, expired, or cross-workspace
invitation returns `False` without disclosing which condition occurred.

## Explicitly not implemented

- Email delivery provider or transactional outbox.
- Invitation acceptance endpoint / atomic membership creation.
- PostgreSQL integration and concurrency tests.
- Expiry status sweeper.

Do not expose these functions as live UI actions until migrations 001–003
are applied to a dedicated database and integration tests verify RLS,
transaction rollback, duplicate pending invitations, and concurrent revocation.
