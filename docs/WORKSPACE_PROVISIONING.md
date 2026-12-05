# Workspace provisioning and member lifecycle (migration 002)

This stage adds the invitation data model and reusable application validation primitives. It does not activate invitations, send email, create workspaces in production, or provision database credentials.

## Invitation lifecycle

1. An authenticated owner/admin requests an invitation. The application checks `MANAGE_MEMBERS` against the active database membership.
2. Generate a cryptographically random token with `issue_invitation_secret()`. Store only `token_hash` (SHA-256) in PostgreSQL. Deliver the raw token once through a configured email provider; never log it.
3. Persist a pending invitation with a normalized email, an allowed non-owner role, inviter subject, and expiry (default seven days; maximum 30 days).
4. On acceptance, hash the presented token and find/lock the matching invitation in a server-side transaction. Verify it is pending and unexpired. The OIDC principal must have a verified email matching the invitation.
5. Insert or activate the membership using the immutable OIDC `sub`, then mark the invitation accepted in the same transaction. A unique constraint and row lock must prevent double acceptance.
6. Revoke/expire invitations transactionally. The database partial unique index allows only one pending invite per workspace/email.

The reusable `validate_invitation_acceptance` function validates claims and state; the database adapter must still perform the atomic lookup, row lock, membership upsert, and invitation update. Do not treat the helper as a complete invitation endpoint.

## Owner safety

- Invitations cannot grant the Owner role.
- `ensure_last_owner_preserved` provides a fail-closed application check.
- Migration 002 adds a database trigger that serializes owner demotion/suspension/deletion on the workspace row and rejects removal of the final active owner. Foreign-key cascade deletes caused by deleting a workspace are explicitly allowed through the trigger; ordinary direct removal of the final active owner remains blocked.
- Workspace deletion and owner transfer must be separate, audited workflows. Provision at least one replacement owner before transfer.
- The trigger function must be owned by a controlled migration/security role. Review function ownership and FORCE RLS behavior on the target PostgreSQL provider before deployment.

## Workspace bootstrap

The initial RLS migration intentionally has no normal-runtime policy for creating a workspace and its first owner. Implement bootstrap as a separate server-only provisioning operation using a dedicated privileged connection/role, after authenticating the actor and applying abuse/rate controls. Keep the provisioning credential out of Streamlit/browser configuration and do not expose a generic SQL execution endpoint. Record a corresponding audit event. The current commit does not create that credential or invoke bootstrap.

## Remaining production gates

- Configure a real OIDC provider and verify `email_verified` behavior.
- Add a mail provider and invitation URL/redirect configuration.
- Implement repository methods that atomically create, accept, revoke and expire invitations.
- Add integration tests on real PostgreSQL with the non-owner runtime role, concurrent invitation acceptance, RLS tenant isolation, and last-owner races.
- Add a first-workspace bootstrap command with separate privileged credentials and audit coverage.
- Wire UI only after the above tests pass.
