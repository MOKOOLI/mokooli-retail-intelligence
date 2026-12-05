# Authentication and authorization integration boundary

## Current state

The application is still a single-user Streamlit pilot. This change adds a tested identity-normalization and workspace-permission layer; it does **not** enable sign-in, create users, connect PostgreSQL, or make the Streamlit app safe for public multi-tenant use.

## OIDC integration contract

Use Streamlit's server-side OIDC sign-in (st.login / st.user / st.logout) with a provider configured in Streamlit secrets. Google is the selected OIDC provider. Configure its OAuth web client, callback URL, client ID, client secret, Google discovery URL, and cookie secret in the hosting environment. Never commit secrets.

After Streamlit reports an authenticated session:

1. Read claims only from the server-side authenticated session object.
2. Pass the validated claim mapping to principal_from_oidc_claims with the exact configured issuer and audience.
3. Use the immutable OIDC sub as the external identity key. Email is display/contact metadata only; it is not a stable account key and must not be used to merge accounts.
4. Resolve workspace membership from PostgreSQL using the verified subject. Do not accept workspace IDs, roles, or user IDs as authorization evidence from query parameters, widgets, URL state, or client submissions.
5. Apply require_workspace_permission for application actions and enforce the matching PostgreSQL RLS policies inside the same transaction.
6. On logout, clear the application session and invoke the OIDC logout flow supported by the chosen provider where available.

The identity helper checks issuer, audience and subject consistency; it does not validate signatures or tokens itself. Signature, nonce, state, expiry and token validation remain the responsibility of the OIDC client. Do not pass arbitrary decoded JWT payloads into this helper.

## Role matrix

| Capability | Owner | Admin | Analyst | Viewer |
|---|---:|---:|---:|---:|
| View dashboard | Yes | Yes | Yes | Yes |
| Export data | Yes | Yes | Yes | No |
| Upload data | Yes | Yes | Yes | No |
| Manage stores | Yes | Yes | No | No |
| Manage connectors | Yes | Yes | No | No |
| Manage members | Yes | Yes | No | No |
| Manage billing | Yes | No | No | No |
| Delete workspace | Yes | No | No | No |

This is the application policy baseline. The database policy and service layer must enforce equivalent restrictions; hiding a UI control is not authorization.

## Provisioning and rollout gates

- Configure a real OIDC provider and secrets in the deployment platform; do not use a local development secret file in production.
- Create a controlled first-owner provisioning workflow. Do not automatically grant owner to the first person who signs in.
- Add a membership repository and transaction manager that set transaction-local PostgreSQL context only after membership lookup.
- Enforce last-owner protection and audited owner transfer.
- Add integration tests against PostgreSQL using two tenants and the actual non-owner runtime role, covering read/write/export/background jobs and guessed resource IDs.
- Add rate limiting, session expiry/revocation policy, CSRF/state verification via the OIDC library, and operational monitoring before production.


## Streamlit OIDC session adapter

The app now has an optional, fail-closed adapter for Streamlit's built-in OIDC
session. When all provider settings are present, unauthenticated visitors see
only the sign-in screen; a partially configured provider blocks access rather
than silently reverting to the public pilot. Authenticated users are limited
to synthetic demo data until a database-backed workspace membership and
tenant-aware repository flow is activated.

Configure a Streamlit secrets file at `.streamlit/secrets.toml` using a Render Secret File (do not commit it). Google Cloud must have this exact Authorized redirect URI: `https://mokooli-retail-intelligence-pilot.onrender.com/oauth2callback`. Example:

```toml
[auth]
redirect_uri = "https://YOUR-RENDER-HOST/oauth2callback"
cookie_secret = "GENERATE-A-LONG-RANDOM-SECRET"
client_id = "YOUR-OIDC-CLIENT-ID"
client_secret = "YOUR-OIDC-CLIENT-SECRET"
server_metadata_url = "https://accounts.google.com/.well-known/openid-configuration"
```

In Google Cloud Console, configure the OAuth consent screen and create an OAuth Client ID of type Web application. Add the exact redirect URI shown above under Authorized redirect URIs. Store the generated Client ID and Client Secret in this file. Generate a long random `cookie_secret`. The `client_id` is also the expected OIDC audience. Streamlit's OIDC implementation owns discovery, state/nonce handling and
identity-token signature validation. The application adapter checks issuer,
audience, subject, and numeric issuance/expiration times before creating an
application principal. Streamlit documents that token issuance and expiration
are not automatically enforced by its user object, so the adapter explicitly
rejects expired or future-issued tokens. The Google discovery URL and issuer are fixed in the application; the app fails closed if any required secret is missing or the discovery URL differs.

The current service does not yet provision a first Owner or resolve workspace
memberships in the UI. Therefore, enabling OIDC does not enable customer data
access: signed-in users remain in synthetic demo mode. Do not remove this gate
until first-owner provisioning, membership lookup, RLS integration tests,
tenant-scoped data persistence and invitation delivery are complete.
