# PostgreSQL application access boundary

The `mokooli.postgres.authorized_workspace_transaction` context manager is the first application-side bridge to the tenancy migration.

## Contract

- Input principal must come from the server-side authenticated OIDC session and pass through `principal_from_oidc_claims`.
- The workspace UUID is a selector only. It is never proof of access.
- The module sets `app.user_id` and `app.workspace_id` with parameterized `set_config(..., true)` calls inside one transaction.
- It then reads the matching membership row. PostgreSQL RLS must independently permit that row based on the verified subject and active membership.
- It validates the role and requested permission before yielding the connection to application code.
- The transaction commits or rolls back before the connection is closed/reused, so transaction-local context cannot leak to a subsequent request.

## Example

```python
from mokooli.access_control import WorkspacePermission
from mokooli.identity import principal_from_oidc_claims
from mokooli.postgres import authorized_workspace_transaction

principal = principal_from_oidc_claims(
    st.user.to_dict(),
    expected_issuer=OIDC_ISSUER,
    expected_audience=OIDC_CLIENT_ID,
)

with authorized_workspace_transaction(
    principal,
    selected_workspace_id,
    WorkspacePermission.VIEW_DASHBOARD,
) as authorized:
    rows = authorized.connection.execute(
        "SELECT id, name FROM stores ORDER BY name"
    ).fetchall()
```

The example is an integration pattern, not a wired production UI. Do not pass an unverified claims dictionary, role, subject, or workspace ID from a browser control as authorization evidence.

## Operational prerequisites

1. Configure `DATABASE_URL` only in the server's secret manager. Never expose it to the browser or commit it.
2. Install the project's pinned/locked psycopg 3 runtime dependency.
3. Apply the tenancy migration using a migration owner, then grant the runtime role only the required table privileges and function execution.
4. Configure the SECURITY DEFINER membership-check function owner and its narrowly scoped privileges as documented in `POSTGRES_TENANCY.md`. The runtime role must not be superuser or BYPASSRLS.
5. The membership SELECT RLS policy calls the membership-check function. Verify the function owner can perform that lookup under the target PostgreSQL provider's FORCE ROW LEVEL SECURITY behavior.
6. Run real PostgreSQL integration tests with two workspaces and the actual runtime role. Unit tests with a fake connection do not prove RLS works.
7. Do not wire this into the public Streamlit dashboard until OIDC is configured, first-owner provisioning is implemented, and cross-tenant integration tests pass.
