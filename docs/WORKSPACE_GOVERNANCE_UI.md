# Workspace governance interface

The Streamlit workspace includes a read-only **Workspace & governance** area. It is intentionally transparent about the current pilot boundary.

## What is shown

- The role/permission matrix is generated from `ROLE_PERMISSIONS` in `mokooli.access_control`, so it reflects the canonical application policy rather than a separately maintained UI table.
- Capability cards disclose that identity, database membership, invitation email, audit timeline, and connectors are not connected in the current app.
- `mokooli.audit.record_audit_event` provides a tested append-only writer primitive for authorized Owner/Admin transactions. It binds the actor to the verified membership and rejects sensitive or unapproved metadata fields.
- Invitation policy cards describe the existing token hashing, expiry, verified-email binding, non-owner invitation roles, and last-owner protection primitives.

## What is not enabled

The interface does not list real members, send invitations, change roles, revoke sessions, write audit events, or connect stores. There are no fake controls for these operations. The underlying application primitives and SQL migrations are foundations only; they are not a substitute for an authenticated repository and transactional service.

## Activation order

1. Configure and validate a real OIDC provider and server-side session.
2. Connect PostgreSQL through the non-owner runtime role and verify RLS using two real workspaces.
3. Implement atomic membership and invitation repositories; configure email delivery and callback URLs.
4. Apply migrations 001–003 after provider-specific security review, including the last-owner and immutable-audit triggers.
5. Wire the audit writer into the same transaction as each member, role, invitation, connector, and workspace mutation.
6. Add integration tests for tenant isolation, concurrent invitation acceptance, owner races, audit actor binding, and authorization on every write/export path.
7. Only then enable interactive team-administration actions in the UI.

The runtime database role must not own tenant/audit tables and must not hold TRUNCATE, DDL, trigger-disable, or migration privileges. Migration 003 binds `actor_user_id` to the transaction-local authenticated subject and blocks UPDATE/DELETE. The append-only guarantee does not protect against a superuser or migration owner deliberately changing the schema.
