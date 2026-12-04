# MOKOOLI Retail Intelligence

[![CI](https://github.com/MOKOOLI/mokooli-retail-intelligence/actions/workflows/ci.yml/badge.svg)](https://github.com/MOKOOLI/mokooli-retail-intelligence/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

**A production-style, end-to-end big-data analytics and machine-learning portfolio project.**

> **Business question:** How can an e-commerce team find growth, predict customer churn, understand customer segments, forecast revenue, and catch suspicious orders from a large event dataset?

MOKOOLI answers it with a reproducible Python pipeline that generates **120,000 customers, ~1.33M orders and ~4.0M order lines**, lands raw data into a simulated data lake, validates and transforms it with **DuckDB SQL + partitioned Parquet**, trains ML models with leakage-safe time cutoffs, produces stakeholder-ready reports, and exports an interactive dashboard.

## Portfolio snapshot

| Workstream | Method | Headline result |
|---|---|---:|
| Churn prediction | Logistic regression baseline vs histogram gradient boosting | **ROC-AUC 0.841**, PR-AUC 0.753, top-decile lift 2.7x |
| Segmentation | Log-RFM + StandardScaler + K-Means + silhouette selection | 4 actionable segments |
| Revenue forecast | 7-day lead, detrended lag features + gradient boosting | **MAPE 10.1%**, 37.1% MAE improvement vs seasonal naive |
| Anomaly detection | Isolation Forest on transaction behavior | **91.4% precision@k**, PR-AUC 0.949 |
| Retention prioritization | Holdout churn-model score × revenue run-rate proxy | Ranked score-weighted revenue exposure worklist |
| Data engineering | DuckDB SQL, Parquet partitioning, ZSTD compression | **184.9 MB CSV → 55.0 MB Parquet (3.4x)** |

![MOKOOLI analytics board](reports/figures/01_monthly_revenue.png)

## Why this is credible

- **No leakage by design:** churn features stop at a declared cutoff; the label is future behavior only. Forecasting uses a 7-day information horizon and time-ordered holdout.
- **Baseline-first evaluation:** churn is compared with logistic regression; forecasting is compared with a seasonal naive model.
- **Imperfect data is intentional:** injected suspicious transactions make anomaly detection measurable instead of a decorative chart.
- **Data-quality gates:** duplicate IDs, orphan facts, invalid prices/quantities, invalid discounts and null timestamps fail the ETL. ETL output is staged and only swapped into place after all gates and Parquet writes succeed; a failed run preserves the last good lake.
- **Reproducible:** deterministic seed, one-command run, small CI test suite, machine-readable `reports/metrics.json`.
- **Communicable:** SQL KPIs, PNG figures, segment profiles, a holdout-only retention opportunity CSV and a standalone Plotly dashboard are exported.
- **Decision support:** customers in the untouched churn holdout are ranked by score-weighted revenue exposure, not probability alone. The worklist is explicitly an offline evaluation artifact.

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

## Interactive workspace

After a successful pipeline run, launch the report-backed interactive dashboard:

```bash
streamlit run src/mokooli/dashboard_app.py
```

It provides reporting-period filters, revenue and channel views, category and country performance, customer segments, a holdout-only retention worklist, forecast evaluation, anomaly holdout scores, and data-quality/model details. It reads exported report artifacts and does not silently retrain models when opened. Run the pipeline again to refresh the report bundle.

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
├── analytics.py        # named SQL queries + retention matrix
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

## Data and privacy

The dataset is **synthetic**. No real customer names, emails, addresses or payment data are used. The generator is included so anyone can reproduce the exact analysis with the same seed. The code is a portfolio demonstration, not a production payment or fraud system. The retention worklist uses average order value × monthly order frequency as a revenue run-rate proxy; without product margin, campaign cost and measured uplift, it does not claim profit or campaign ROI.

## Technology choices

Python, NumPy, pandas, DuckDB, Apache Parquet, scikit-learn, matplotlib, seaborn, Plotly, joblib, unittest/GitHub Actions.

## Next steps

- Add dbt-style model lineage and Great Expectations / Pandera validation.
- Add MLflow experiment tracking and model registry.
- Calibrate churn probabilities and add cost-sensitive retention decisions.
- Add incremental partition ingestion and a cloud object-store adapter.
- Add SHAP explanations after deciding on a production-compatible explainability stack.

## Author

**MOKOOLI** | Data Analytics · Machine Learning · Python · Big Data
