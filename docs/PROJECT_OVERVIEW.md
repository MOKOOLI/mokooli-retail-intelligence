# Project overview

## The pitch

MOKOOLI Retail Intelligence is a portfolio-grade analytics system for a synthetic e-commerce business. It is designed to demonstrate the full path from raw events to decisions: reliable ingestion, scalable analytical storage, business KPIs, supervised ML, unsupervised discovery, forecasting, anomaly detection, testing, and communication.

## What a hiring manager can inspect in five minutes

1. `README.md`: the problem, architecture, measured results and design decisions.
2. `src/mokooli/pipeline.py`: readable orchestration rather than a notebook-only demo.
3. `src/mokooli/etl.py` and `sql/kpis.sql`: SQL/data-engineering evidence.
4. `src/mokooli/churn_model.py`: baseline, cross-validation, PR-AUC, calibration proxy, confusion matrix and feature importance.
5. `reports/dashboard.html`: stakeholder-facing output.
6. `.github/workflows/ci.yml` and `tests/`: engineering discipline.

## Model caveats

The dataset is synthetic and intentionally generated with learnable latent behavior. Metrics show pipeline quality and evaluation discipline, not a claim about real-world production performance. In a real deployment, the next required steps are backtesting across multiple time cutoffs, probability calibration, drift monitoring, cost-based thresholding, access controls and model governance.


## Decision-support layer

The churn model's untouched test partition is passed to `mokooli.retention`. The module combines uncalibrated churn-model score with a transparent revenue run-rate proxy (average order value × monthly order frequency × horizon) and ranks customers by score-weighted revenue exposure. The model score is not yet probability-calibrated, so this is a prioritization proxy rather than calibrated expected loss. The exported `reports/retention_opportunities_holdout.csv` is a backtest/portfolio artifact, not a live CRM audience.

The current synthetic schema does not include product cost, gross margin, contact cost, or experimentally measured campaign uplift. Therefore the project does not manufacture profit, ROI, or incremental-retention claims. Those become configurable only when real business inputs are available.

## Data lake publication safety

ETL validates raw files and relational/data-quality constraints in a staging directory. The existing Parquet lake is replaced only after the new tables have been written successfully. A failed ingestion or quality gate leaves the last known-good lake untouched.
