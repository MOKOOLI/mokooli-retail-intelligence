# Atomic invitation acceptance

Migration `004_atomic_invitation_acceptance.sql` adds a single database
function that locks the invitation row and atomically:
1. verifies trusted transaction-local OIDC subject, email and email_verified;
2. checks the token digest, pending status, expiry and normalized email binding;
3. refuses to overwrite an existing workspace membership;
4. inserts the active membership;
5. marks the invitation accepted; and
6. writes an acceptance audit event.

The caller must use `accept_invitation(principal, token)` only with a
server-validated `IdentityPrincipal`. The workspace is resolved by the
database function; never accept a workspace ID or email_verified flag from
browser input. The raw token is hashed in the application and never passed
to SQL.

## Privileged function ownership is a deployment gate

Because invitations and memberships use FORCE ROW LEVEL SECURITY, the
function must be owned by a dedicated, non-login BYPASSRLS role. Apply the
migration using that role, then grant EXECUTE on
`accept_workspace_invitation(CHAR(64))` only to the trusted server runtime
role. Do not grant the runtime role membership in the BYPASSRLS owner role.
The migration deliberately fails if its execution role cannot bypass RLS.
Keep this role's table privileges minimal and credentials unavailable to
application users.

The runtime's transaction-local `app.user_id`, `app.email` and
`app.email_verified` settings are trusted only because they are set by the
server after OIDC validation. Never expose a SQL console or database
credential to a browser/client. GUCs are not cryptographic proof against a
caller who already has arbitrary SQL access.

## Remaining verification gates

- Run migrations 001–004 against a dedicated PostgreSQL integration database.
- Test concurrent acceptance of the same token (exactly one succeeds),
  replay, wrong email, unverified email, expiry, revoked tokens, existing
  membership, audit rollback, and cross-workspace isolation.
- Provision the BYPASSRLS function owner and grant the narrow EXECUTE
  permission to the runtime role.
- Add a transactional email outbox/provider; send only after invitation
  creation commits.
- Keep acceptance unavailable in the UI until all database gates pass.
