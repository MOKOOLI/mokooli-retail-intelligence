# MOKOOLI Retail Intelligence

[![CI](https://github.com/MOKOOLI/mokooli-retail-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/MOKOOLI/mokooli-retail-intelligence/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A production-oriented retail analytics and machine-learning reference platform.**

> **Business question:** How can an e-commerce team find growth, predict customer churn, understand customer segments, forecast revenue, and catch suspicious orders from a large event dataset?

MOKOOLI answers it with a reproducible Python pipeline that generates **120,000 customers, ~1.33M orders and ~4.0M order lines**, lands raw data into a simulated data lake, validates and transforms it with **DuckDB SQL + partitioned Parquet**, trains ML models with leakage-safe time cutoffs, produces stakeholder-ready reports, and exports an interactive dashboard.

## Portfolio capabilities

| Workstream | Capability | Business output |
|---|---|---|
| Customer churn | Logistic regression baseline + gradient boosting, training-only threshold selection | Holdout risk scores and retention-priority worklist |
| Segmentation | Log-RFM, standardized K-Means, silhouette comparison | Customer segment assignments and profiles |
| Revenue forecasting | Seven-day information horizon, detrended features, time-ordered holdout | Forecast vs seasonal-naive evaluation |
| Anomaly detection | Isolation Forest trained on an earlier time period | Suspicious-order ranking on an unseen later period |
| Data engineering | DuckDB, partitioned Parquet, ZSTD, data-quality gates, WooCommerce read-only import | Queryable analytical lake with rollback-safe staged publication and pseudonymous customer keys |
| Basket intelligence | Category co-occurrence, support, confidence and lift | Cross-sell hypotheses for merchandising teams |
| Commercial intelligence | Optional unit cost, COGS, gross profit, margin coverage and stock thresholds | Category profitability and replenishment worklists |
| Executive reporting | SQL KPI layer + interactive Streamlit dashboard | Revenue, customer, product, channel and risk views |

All model metrics are recomputed by the pipeline and written to `reports/metrics.json`. Historical headline scores are intentionally not hard-coded as current performance claims: the validation design has been strengthened, and synthetic-data results must be interpreted as engineering demonstrations rather than evidence of real-world business or model performance.

![MOKOOLI analytics board](reports/figures/01_monthly_revenue.png)

## Why this is credible

- **Leakage controls:** churn features stop at a declared cutoff; the churn decision threshold is selected from training-only out-of-fold predictions. Forecasting uses a 7-day information horizon and time-ordered holdout. Anomaly detection is trained on an earlier period and evaluated on a later unseen period.
- **Baseline-first evaluation:** churn is compared with logistic regression; forecasting is compared with a seasonal naive model.
- **Merchandising signals:** category co-occurrence reports support, directional confidence and lift. These are association signals, not causal uplift claims.
- **Imperfect data is intentional:** injected suspicious transactions make anomaly detection measurable; labels are reserved for holdout evaluation and are not used to fit the detector.
- **Data-quality gates:** duplicate IDs, orphan facts, invalid prices/quantities, invalid discounts and null timestamps fail the ETL. ETL output is staged and only swapped into place after all gates and Parquet writes succeed; failed runs preserve the last good lake, and a subsequent run can recover a backup left by an interrupted directory swap.
- **Reproducible:** deterministic seed, one-command run, small CI test suite, machine-readable `reports/metrics.json`.
- **Communicable:** SQL KPIs, PNG figures, segment profiles, a holdout-only retention opportunity CSV and a standalone Plotly dashboard are exported.
- **Decision support:** customers in the untouched churn holdout are ranked by score-weighted revenue exposure, not probability alone. The worklist is explicitly an offline evaluation artifact and now includes segment-aware lifecycle playbooks.

## Architecture

```mermaid
flowchart LR
    A[Seeded synthetic generator] --> B[Raw CSV landing zone]
    B --> C[DuckDB ETL + data-quality gates]
    C --> D[(Partitioned Parquet data lake)]
    D --> E[SQL KPI layer]
    D --> F[Point-in-time features]
    F --> G[Churn model]
    F --> H[RFM segmentation]
    D --> I[Revenue forecast]
    D --> J[Isolation Forest]
    E --> K[Reports + Plotly dashboard]
    G --> K
    H --> K
    I --> K
    J --> K
```

## Results

### Customer churn
The population is restricted to customers active within 180 days of the cutoff, avoiding the trivial and misleading task of classifying long-dead customers. Gradient boosting improves on the linear baseline and identifies recency as the strongest signal, which is operationally useful: a CRM team can prioritize customers whose recent activity has dropped.

![Churn ROC and PR](reports/figures/04_churn_roc_pr.png)

![Churn feature importance](reports/figures/05_churn_importance.png)

### Segmentation
RFM features are log-transformed and standardized before K-Means. Four segments are selected for actionability: Champions, Loyal, Slipping, and At Risk. This is more useful than pretending a mathematically optimal `k` automatically equals a marketing strategy.

![Segments](reports/figures/06_segments.png)

### Forecasting
The model predicts the log ratio of revenue to a 28-day rolling baseline, then reconstructs revenue. This is deliberate: tree models are poor extrapolators of raw trend. The 90-day holdout is time-ordered and never used for training.

![Forecast](reports/figures/07_forecast.png)

### Anomaly detection
The generator injects high-quantity suspicious orders at a known low rate. Isolation Forest scores orders from multiple behavioral features, then is evaluated at the same `k` as the injected population rather than with an arbitrary threshold.

![Anomalies](reports/figures/08_anomalies.png)

## Run with Docker

The demo container generates a reproducible 10,000-customer synthetic dataset on first startup and stores the lake, reports and models in persistent Docker volumes:

```bash
docker compose up --build
```

Open `http://localhost:8501`. Docker Compose binds the dashboard to localhost only by default. The data is generated only when the persistent report volume is empty. To change demo size after first startup, remove the Compose volumes with `docker compose down -v`, then start again with `CUSTOMERS=20000`. The Compose profile is demo-oriented; for a real retailer dataset, follow the [real-data import guide](docs/REAL_DATA_IMPORT.md) and configure a private persistent data volume.

**Deployment warning:** the current dashboard has no user authentication, tenant isolation or row-level authorization. Keep it local or behind a trusted private network until those controls are implemented. Do not expose it publicly with real customer data.

## Interactive workspace

After a successful pipeline run, launch the report-backed interactive dashboard:

```bash
streamlit run src/mokooli/dashboard_app.py
```

It provides reporting-period filters, net sales and channel views, category and country performance, gross profit and margin with explicit cost coverage, stock health and replenishment worklists, cohort-retention heatmaps, category basket affinity for cross-sell hypotheses, customer segments, a holdout-only retention worklist, forecast evaluation, anomaly holdout scores, and data-quality/model details. It reads exported report artifacts and does not silently retrain models when opened. Run the pipeline again to refresh the report bundle.

## Quickstart

Requires Python 3.11+.

```bash
git clone https://github.com/MOKOOLI/mokooli-retail-intelligence.git
cd mokooli-retail-intelligence
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m mokooli.pipeline
open reports/dashboard.html
streamlit run src/mokooli/dashboard_app.py
```

The default run is intentionally substantial. For a fast demo:

```bash
python -m mokooli.pipeline --customers 10000
```

Run tests:

```bash
pytest -q
```

## Project layout

```text
src/mokooli/
├── data_generator.py   # deterministic customers, products, orders, order lines
├── etl.py              # DuckDB ingestion, quality gates, Parquet partitions
├── analytics.py        # named SQL queries + retention matrix + category affinity + commercial KPIs
├── features.py         # point-in-time churn features
├── churn_model.py      # baseline, boosted model, metrics, importances
├── segmentation.py     # RFM + K-Means + silhouette selection
├── forecasting.py      # leakage-safe revenue forecast
├── anomaly.py          # Isolation Forest + precision@k
├── retention.py        # score-weighted retention prioritization (holdout only)
├── viz.py              # static figures + interactive dashboard
└── pipeline.py         # orchestration and CLI
sql/kpis.sql            # transparent analytical SQL
reports/                # metrics, CSVs, figures, dashboard, retention worklist
tests/                 # reproducibility, quality, leakage, model tests
```

## WooCommerce and real retailer imports

A read-only WooCommerce REST API importer is available through `mokooli-import-woocommerce`. It requires read-only API credentials, a private HMAC salt for customer pseudonymization, and an EUR store currency. See [the real-data import guide](docs/REAL_DATA_IMPORT.md) for setup, privacy behavior and limitations.

## Real retailer CSV imports

A canonical CSV contract is available for mapped retailer exports. It documents required customer, product, order and order-line fields, schema checks, and the current limitations around currency, timezones and privacy: [Real data import guide](docs/REAL_DATA_IMPORT.md). A read-only WooCommerce importer is available; Shopify, POS and ERP connectors remain on the roadmap.

## Data and privacy

The dataset is **synthetic**. No real customer names, emails, addresses or payment data are used. The generator is included so anyone can reproduce the exact analysis with the same seed. The code is a portfolio demonstration, not a production payment or fraud system. The retention worklist uses average order value × monthly order frequency as a revenue run-rate proxy; without product margin, campaign cost and measured uplift, it does not claim profit or campaign ROI.

## Technology choices

Python, NumPy, pandas, DuckDB, Apache Parquet, scikit-learn, matplotlib, seaborn, Plotly, Streamlit, joblib, pytest and GitHub Actions.

## Next steps

- Add dbt-style model lineage and Great Expectations / Pandera validation.
- Add MLflow experiment tracking and model registry.
- Calibrate churn probabilities and add cost-sensitive retention decisions.
- Add incremental partition ingestion and a cloud object-store adapter.
- Add SHAP explanations after deciding on a production-compatible explainability stack.

## Author

**MOKOOLI** | Data Analytics · Machine Learning · Python · Big Data


## SaaS productization roadmap

The staged product plan covers secure multi-workspace tenancy, role-based access, reliable read-only commerce connectors, commercial decision workflows, and a tenant-scoped AI assistant. It also defines explicit security gates before real retailer data can be hosted: [SaaS Product Blueprint](docs/SAAS_PRODUCT_BLUEPRINT.md).
