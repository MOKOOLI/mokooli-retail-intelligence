# MOKOOLI Retail Intelligence — SaaS Product Blueprint

**Status:** implementation plan, not a claim that the controls below already exist.
**Current baseline:** offline analytics pipeline, report-backed Streamlit workspace, canonical CSV import, and a read-only WooCommerce importer.

## Product outcome

Turn the current analytics reference project into a secure, multi-store decision workspace for independent retailers and growing commerce teams. The product should answer five recurring questions:

1. What changed in sales, orders, customers, and returns?
2. Which customers need attention, and why?
3. Which products and categories actually contribute gross profit?
4. Which SKUs need replenishment, and what evidence supports the suggestion?
5. What should the store manager do next?

The product is decision support. It must not silently execute refunds, price changes, marketing campaigns, or purchase orders.

## Product surfaces

| Surface | Primary user | First release |
|---|---|---|
| Executive overview | Owner / manager | Net sales, orders, AOV, returns, gross profit with cost coverage, data freshness |
| Product & inventory | Merchandiser | SKU/category performance, stock coverage, reorder queue with evidence |
| Customer lifecycle | CRM operator | Segments, churn-risk ranking, holdout/production score distinction, exportable worklist |
| Forecast & risk | Analyst | Forecast vs baseline, anomaly review queue, data-quality warnings |
| Data connections | Store administrator | CSV import, WooCommerce read-only connection, sync history and mapping health |
| Workspace administration | Owner | Members, roles, store membership, audit trail, retention and deletion controls |

## Release sequence and acceptance gates

### R0 — Trustworthy single-store foundation

- Keep the existing report-backed dashboard and analytics pipeline working.
- Add a clear source badge: synthetic benchmark, uploaded CSV, or connected store.
- Show last successful import, reporting timezone, currency, row counts, and rejected-row counts.
- Make every financial KPI disclose its definition and coverage. Gross margin must never imply whole-store coverage when unit cost is missing.
- Preserve the current read-only WooCommerce behavior. No write scopes or mutation endpoints.
- Add exportable import validation results without exposing raw customer identifiers.

**Acceptance:** a store owner can import a mapped dataset, see exactly what was accepted/rejected, and reconcile net sales and cost coverage to a documented definition.

### R1 — Secure workspace and tenant isolation

Implement authentication before hosting real retailer data. Recommended logical model:

- `users`: identity and account status.
- `workspaces`: tenant boundary, plan, locale, default currency and timezone.
- `workspace_memberships`: user, workspace, role, invitation and status.
- `stores`: workspace-owned store, platform, external store ID, currency and timezone.
- `connector_credentials`: encrypted secret reference, requested scopes, status and rotation metadata.
- `sync_runs`: store, start/end, cursor, status, counts and safe error summary.
- `audit_events`: actor, workspace, action, resource type/id, timestamp and request correlation ID.

Every tenant-owned row must carry `workspace_id`; store-owned records must also carry `store_id`. Enforce authorization in the server/data-access layer on every read and write, not only in the UI. Add database row-level security as defense in depth where supported. Never trust a client-supplied workspace ID without membership verification.

Initial roles:
- **Owner:** billing, members, connections, exports, deletion.
- **Admin:** manage stores, connections and members except ownership/billing transfer.
- **Analyst:** read analytics and create/export permitted reports.
- **Viewer:** read-only dashboards; no credential access or exports unless explicitly granted.

**Acceptance:** automated tests prove that users in workspace A cannot read, modify, export, or infer workspace B records through IDs, filters, background jobs, or download endpoints.

### R2 — Reliable ingestion and connector framework

Define a common adapter contract before adding vendors:

- `validate_connection()`
- `discover_capabilities()`
- `fetch_page(cursor, window)`
- `normalize(record)`
- `checkpoint(cursor)`
- `health_check()`
- `disconnect_and_revoke()`

Persist opaque cursors and sync-run state. Use idempotent upserts keyed by workspace, store, source system and external record ID. Support bounded retries with backoff, rate-limit handling, dead-letter records, and replay from a checkpoint. Store source timestamps and ingestion timestamps separately.

Connector order:
1. Canonical CSV (already supported; improve mapping UX and import history).
2. WooCommerce (read-only importer exists; harden sync checkpoints and lifecycle).
3. Shopify (read-only scopes first).
4. Generic POS/ERP adapter contract and documented CSV templates before vendor-specific integrations.

Do not store access tokens in source control, logs, analytics tables, or browser state. Encrypt credentials with a managed key service; redact secrets from all exception paths.

**Acceptance:** re-running the same sync window produces no duplicate business records; interrupted syncs resume safely; revoked credentials stop future ingestion.

### R3 — Commercial intelligence and actions

- Profitability: calculate gross profit only where unit cost is known; show coverage by revenue, units and SKU count.
- Inventory: distinguish stockout, below reorder point, stale stock feed and missing inventory data.
- Replenishment: move from the current transparent reorder-point rule to a forecast-informed suggestion only after backtesting against historical demand and lead-time data.
- Pricing: initially show scenario analysis and price/margin sensitivity; never auto-publish prices.
- Campaigns: create ranked audience exports with exclusions, consent/eligibility checks and suppression lists; no sending until a provider integration and explicit operator approval exist.

Every recommendation should expose: evidence, calculation, data window, confidence/limitations, expected business unit, and a human approval step.

### R4 — AI store assistant

The assistant should answer questions only from the active workspace's authorized, timestamped metrics and records. Use tool-level tenant scoping; do not rely on prompt instructions for access control.

Required behavior:
- Cite the metric name, date range, currency and source freshness in each answer.
- Distinguish observed facts, model estimates and suggested actions.
- Say when data is missing or stale; never fabricate margin, stock, customer consent or campaign uplift.
- Use read-only tools by default. Any future write action must show a preview and require explicit confirmation.
- Keep a durable audit record of tool actions without logging secrets or unnecessary personal data.

## Security, privacy and operational requirements

- Authentication, verified email, secure session lifecycle and optional MFA before real-data hosting.
- Tenant isolation tests are release blockers, not post-launch cleanup.
- Least-privilege connector scopes; read-only by default.
- Encryption in transit and at rest; managed secret storage and rotation.
- Data minimization and pseudonymous customer keys; do not ingest names, emails, addresses or payment data unless a documented feature and lawful basis require them.
- Workspace export and deletion workflow with retention policy and deletion verification.
- Audit events for member changes, connector lifecycle, exports, and privileged actions.
- Backups, restore drills, migration rollback, structured logs, metrics, alerting and incident runbooks.
- Separate synthetic/demo data from live tenant data at the storage and UI layers.

## Commercial packaging hypothesis

Validate willingness to pay before hard-coding prices.

| Tier | Intended customer | Candidate limits |
|---|---|---|
| Starter | Single small store | 1 store, CSV import, core KPIs, monthly refresh |
| Growth | Growing e-commerce team | Multiple users, scheduled sync, customer and product intelligence |
| Pro | Multi-store operator | Multiple stores, advanced forecasts, audit exports, AI assistant |
| Enterprise | Larger retailer | Custom connectors, SSO, contractual retention, support and deployment options |

Potential usage meters: connected stores, monthly order volume, refresh frequency and advanced AI usage. Never meter or expose personal data as a product metric.

## Delivery order

1. Reconcile and complete the current PRs and CI before extending the surface area.
2. Add import observability and metric definitions to the existing single-store workflow.
3. Choose and implement authentication plus workspace membership.
4. Add tenant-scoped persistence and isolation tests.
5. Extract connector interfaces and harden WooCommerce sync.
6. Add Shopify only after the connector contract and sync semantics are tested.
7. Ship commercial workflows and the AI assistant behind role checks and human approval.

## Explicit non-goals for the first SaaS release

- No automated payments, refunds, order edits, stock writes, price publication or campaign sending.
- No claim that anomaly scores prove fraud.
- No claim that churn scores are calibrated probabilities until calibration is evaluated.
- No store-wide gross margin claim when cost coverage is incomplete.
- No public deployment of real customer data until authentication, tenant isolation, secrets, backups and deletion controls pass their acceptance tests.
