# Neon provisioning — Retail Intelligence

## Dedicated database

- Provider: Neon PostgreSQL, free organization.
- Project: `mokooli-retail-intelligence`
- Project ID: `holy-hill-99725782`
- Region: `aws-eu-central-1` (Frankfurt)
- PostgreSQL: 17
- Default branch: `main` (`br-withered-firefly-bgxz6at6`)
- Database: `retail_intelligence`

This database is isolated from the user's other Neon projects. No customer data was copied into it.

## Roles

- `retail_owner`: Neon-managed database owner/migration principal; BYPASSRLS. Never use as the application credential.
- `retail_app`: login role scoped to the `retail_intelligence` database and `public` schema with read/write table grants; does not have BYPASSRLS, cannot truncate audit events, and receives only the explicitly granted security-function EXECUTE permissions.
- `invitation_accept_fn`: NOLOGIN, BYPASSRLS security-definer owner. It owns the three RLS/security functions and has narrowly scoped column/table/sequence privileges. It is not granted to the runtime role.

## Applied schema

Migrations 001–004 were applied to the dedicated `main` branch:
1. SaaS workspace/store tenancy, forced RLS, and tenant policies.
2. Workspace invitations and last-active-owner protection.
3. Append-only audit-event hardening.
4. Atomic invitation acceptance with trusted transaction-local identity context.

The invitation function uses explicit column selection and qualified table aliases so its privileges remain column-scoped and its output parameter names cannot collide with SQL columns. The owner-guard trigger skips only nested FK cascade deletes; direct removal/demotion of the last active owner remains rejected.

## Runtime connection

- Render service: `mokooli-retail-intelligence-pilot`
- Service ID: `srv-dc9huhavcj2c73a13mlg`
- Environment key: `DATABASE_URL` (set using the `retail_app` role connection string; secret value is intentionally not documented)
- Connection strings and passwords must never be committed, logged, exposed to the browser, or placed in PR descriptions.

## Verification

- All seven tenancy/invitation/audit tables exist and have both RLS enabled and FORCE RLS enabled.
- All three security-definer functions are owned by `invitation_accept_fn`.
- Runtime role reports `rolbypassrls = false`; membership helper and invitation acceptance EXECUTE are granted; audit TRUNCATE is denied.
- A database smoke test created and accepted a synthetic invitation as `retail_app`, verified workspace-scoped reads and one audit event, and confirmed replay rejection.
- A separate cascade test verified workspace deletion removes its dependent rows without bypassing the normal last-owner guard.
- All synthetic smoke-test workspaces were removed after verification.

## Remaining activation gates

- Render `DATABASE_URL` is configured and an environment-triggered deploy is live. The latest governance health-check UI is being deployed; it checks the database from the Streamlit runtime and reports the restricted database/role and forced-RLS table count.
- Implement authenticated OIDC session validation before exposing workspace operations.
- Implement first-workspace bootstrap, transactional invitation outbox/email delivery, and tenant-scoped repositories.
- Add live PostgreSQL integration tests for concurrent acceptance, wrong/unverified email, expiry, revoked tokens, rollback, and cross-tenant isolation.
- Do not expose invitations or member-management controls in the UI until those gates pass.
