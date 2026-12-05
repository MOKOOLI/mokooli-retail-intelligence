# Productization Audit — December 2026

## Executive assessment

The repository is a strong reproducible analytics and ML demonstration. It is not yet a multi-tenant SaaS product. Its strongest commercial starting point is a retail decision-support workspace for independent and mid-market e-commerce operators.

**Recommended first customer:** a small e-commerce operator with recurring orders and CSV exports, who needs weekly visibility into revenue, repeat purchasing, churn risk, and unusual orders without hiring a data team.

**Proposed first offer:** upload a standard orders/customers/products CSV bundle and receive a private KPI dashboard plus a short evidence-linked action plan. Start with batch uploads; do not promise real-time integrations in the first release.

## What already exists

- Deterministic synthetic data generation at substantial scale.
- DuckDB SQL transformations and partitioned Parquet outputs.
- Data-quality gates in the ETL path.
- Customer churn modeling with a logistic baseline and gradient boosting.
- RFM segmentation, revenue forecasting, and anomaly scoring.
- Metrics export and a standalone Plotly dashboard.
- A small CI test suite covering reproducibility, ETL integrity, leakage, and model signal.
- A new deterministic business-insights module that translates measured metrics into prioritized actions.

## Product gaps and risks

| Area | Current state | Required before paid customer data |
|---|---|---|
| Data source | Synthetic generator | Validated CSV import contract and sample templates |
| User experience | CLI + generated HTML | Authenticated web application and guided onboarding |
| Tenancy | Single local pipeline | Tenant isolation and per-tenant storage boundaries |
| Persistence | Local files / Parquet | Managed storage, retention policy, backup and deletion |
| Security | Portfolio-grade | Access control, encryption, secrets handling, audit events |
| Privacy | Synthetic-only statement | GDPR roles, DPA, lawful basis, minimization, export/deletion |
| ML operations | Batch training and evaluation | Drift checks, model/version metadata, monitoring, retraining policy |
| Commercial | No billing or plans | Usage limits, subscription billing, support and terms |
| Reliability | CI unit/integration tests | Upload limits, job queue, retries, observability and recovery |

## Product roadmap

### Milestone 1 — Trustworthy data intake
1. Define canonical schemas for orders, order items, customers, and products.
2. Add CSV template downloads and a column-mapping/preview step.
3. Validate dates, currencies, duplicate identifiers, negative quantities, missing values, and referential integrity.
4. Reject or quarantine invalid rows with downloadable error reports.
5. Keep synthetic demo mode clearly separated from customer workspaces.

### Milestone 2 — Decision workspace
1. Add an executive summary with revenue, orders, average order value, repeat rate, and cohort retention.
2. Display churn segments and explain the evidence behind each score.
3. Show forecast quality against the naive baseline before presenting a forecast as actionable.
4. Show anomaly scores as a human-review queue, never as automatic fraud verdicts.
5. Surface the new business insights as prioritized actions with evidence and measurable outcomes.

### Milestone 3 — Secure pilot
1. Add authentication and tenant-scoped authorization.
2. Store uploaded files outside the application filesystem with encryption and retention controls.
3. Run analyses as isolated background jobs with quotas and timeouts.
4. Add deletion/export workflows and audit logs.
5. Pilot with synthetic data first, then opt-in test data under an appropriate agreement.

### Milestone 4 — Monetization
- **Starter:** one store, monthly CSV upload, core KPIs and customer segments.
- **Growth:** churn prioritization, forecasts, anomaly review, scheduled reports.
- **Business:** multiple stores, team access, exports, API and priority support.

Pricing should be tested with pilot customers; do not publish prices until support cost, data volume, and willingness to pay are understood.

## Evaluation guardrails

- Never describe synthetic-data metrics as customer or industry benchmarks.
- Every model result must include a baseline, holdout definition, and date window.
- Forecasts must remain visibly compared with the seasonal-naive baseline.
- Churn probabilities need calibration and out-of-time validation before customer-level activation.
- Anomaly detection is a triage aid, not a fraud determination.
- Do not ingest payment card data or unnecessary personal identifiers.
- Do not connect a live store until tenant isolation, access controls, retention, and deletion are verified.

## Next engineering priorities

1. Complete tests for the deterministic insights engine and ensure the CI workflow passes.
2. Add the action plan to the exported dashboard and JSON report.
3. Build a schema-first CSV import path with row-level validation.
4. Create a small web MVP around upload → validate → run → dashboard → export.
5. Conduct a security and GDPR readiness review before accepting real customer data.

## Current release decision

**Portfolio/demo: suitable. Paid production SaaS: not ready.**

The next release should be a controlled pilot using synthetic or explicitly authorized test data, not a public promise of production-grade fraud detection or real-time analytics.
