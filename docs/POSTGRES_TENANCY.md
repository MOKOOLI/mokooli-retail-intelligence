# PostgreSQL tenancy foundation (migration 001)

This migration is a database foundation, **not an enabled login system**. The Streamlit application remains a single-user pilot and must not be exposed to real retailer data or presented as multi-tenant until an authentication provider, trusted server-side identity mapping, transaction-scoped context, and isolation tests are implemented.

## Objects created

- `workspaces`: tenant boundary, locale defaults.
- `workspace_memberships`: external identity subject, role and membership state.
- `stores`: stores owned by a workspace.
- `connector_credentials`: only a vault/KMS secret reference and granted scopes; never a raw OAuth token.
- `sync_runs`: per-store ingestion history and safe error summaries.
- `audit_events`: append-only audit records at the policy level.

The migration adds PostgreSQL row-level security (RLS) to all six tables and role checks for owner/admin operations.

## Required deployment model

1. Use a dedicated PostgreSQL database and a migration/owner role. Back up the database before applying the migration.
2. Create a separate runtime role with no superuser or `BYPASSRLS` privilege. Do not use the migration owner as the web application's connection role.
3. The `workspace_user_has_role` SECURITY DEFINER function must be owned by a narrowly scoped database role that can read `workspace_memberships` without recursive RLS evaluation. In a managed deployment, use a dedicated non-login role with only the required membership-table read privilege and the platform-approved RLS bypass arrangement; never grant BYPASSRLS to the web runtime role.
4. Grant the runtime role only the required table privileges and execute permission on the membership-check function, for example after substituting the actual role name:
   ```sql
   GRANT EXECUTE ON FUNCTION workspace_user_has_role(UUID, TEXT, TEXT[]) TO app_runtime;
   GRANT SELECT, INSERT, UPDATE, DELETE ON workspaces, workspace_memberships, stores,
     connector_credentials, sync_runs, audit_events TO app_runtime;
   GRANT USAGE, SELECT ON SEQUENCE audit_events_id_seq TO app_runtime;
   ```
   Do not grant the runtime role direct access to the migration role or secrets.
5. Authenticate with an external identity provider. Map its immutable subject to `workspace_memberships.user_id`; never accept a user ID, role, or workspace ID supplied by the browser as proof of authorization.
6. For every request, verify active membership server-side, then set context inside the same database transaction using parameterized statements:
   ```sql
   SELECT set_config('app.user_id', :verified_subject, true);
   SELECT set_config('app.workspace_id', :authorized_workspace_uuid, true);
   ```
   The final `true` makes each setting transaction-local. Always use a transaction and connection-pool reset/rollback discipline. The custom settings are not authentication: any process with direct SQL access as the runtime role can set them. Therefore database credentials must remain server-side and all access must pass through trusted application authorization.
7. Bootstrap the first workspace and owner membership through a privileged, audited provisioning operation. The normal runtime role intentionally has no workspace-creation policy in this initial migration.
8. Add an owner-transfer/last-owner invariant before enabling member-management UI. The initial schema does not yet prevent an administrator from removing the last owner.
9. Test cross-tenant SELECT, INSERT, UPDATE, DELETE, export, background-job, and guessed-ID paths using two separate workspaces before any production data is loaded.

## Important scope limitations

- No authentication provider or login UI is wired into the current Streamlit app.
- No application database connection or migration runner is configured.
- The migration does not create order/customer/product fact tables; those need a separate workspace/store-scoped data model and retention design.
- Connector credentials are references only; a managed secret vault and rotation/revocation worker are still required.
- Audit rows are append-only under the supplied RLS policies, but database owners/superusers can still alter them. For tamper-evident audit requirements, export events to a separately controlled log sink.
- The migration must be reviewed against the target PostgreSQL provider and its role/RLS capabilities before execution.
