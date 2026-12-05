# Workspace audit log

## Application writer

Use `mokooli.audit.record_audit_event(authorized, ...)` only inside an active `authorized_workspace_transaction`. The writer:

- derives `workspace_id` and `actor_user_id` from the authorized membership, never from browser form values;
- requires the canonical `MANAGE_MEMBERS` permission (Owner/Admin);
- validates a namespaced action and supported resource type;
- accepts only a small metadata allowlist of scalar values and rejects email, token, secret, password, credential, cookie, phone, address, and payment-card fields;
- inserts through the current transaction so the business mutation and audit record can commit or roll back together.

Do not log raw invitation tokens, access tokens, credentials, personal contact data, payment data, or uploaded row contents. Prefer opaque resource IDs and bounded reason/status codes.

## Database controls

Apply `sql/003_audit_log_hardening.sql` after migrations 001 and 002. It:

- binds `actor_user_id` to transaction-local `app.user_id` in the INSERT policy;
- installs a trigger rejecting UPDATE and DELETE to make events append-only for normal runtime operations.

The runtime role must be a dedicated non-owner role and must not have TRUNCATE, DDL, migration, trigger-disable, or ownership privileges. The table owner and superusers remain trusted infrastructure principals and can change database objects; this is not cryptographic tamper-proof storage.

## Not yet active

The writer is a tested application primitive, not a live audit subsystem. No production database is configured, no migration has been applied, and no existing member/invitation/connector operation is yet wired to call it. Before production, add real PostgreSQL integration tests for actor spoofing, cross-workspace inserts, append-only enforcement, transaction rollback, and concurrent administrative changes.
