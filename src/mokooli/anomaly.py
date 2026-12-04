"""Chronological anomaly detection with a true unseen-period evaluation."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score


FEATURES = [
    "order_value", "units", "n_lines", "value_per_unit",
    "value_vs_customer_avg", "units_vs_customer_avg",
]


def detect(con, seed: int, train_fraction: float = 0.70) -> dict:
    """Fit on an earlier period and score a later period.

    Synthetic anomaly labels are used only for evaluation, never for fitting,
    feature construction, threshold selection, or customer baselines.
    """
    if not 0.5 <= train_fraction < 0.9:
        raise ValueError("train_fraction must be between 0.5 and 0.9")

    df = con.execute("""
        SELECT o.order_id, o.customer_id, o.order_ts,
               o.is_injected_anomaly::INT AS label,
               o.order_value, o.units, o.n_lines
        FROM fact_orders o
        ORDER BY o.order_ts, o.order_id
    """).df()
    if len(df) < 20:
        raise ValueError("At least 20 orders are required for chronological anomaly evaluation")

    df["order_ts"] = pd.to_datetime(df["order_ts"], errors="raise")
    split_timestamp = df["order_ts"].quantile(train_fraction)
    train = df[df["order_ts"] <= split_timestamp].copy()
    test = df[df["order_ts"] > split_timestamp].copy()
    if train.empty or test.empty:
        raise ValueError("Chronological anomaly split produced an empty partition")

    # Customer reference statistics are computed strictly from the training period.
    customer_baseline = train.groupby("customer_id").agg(
        customer_median_value=("order_value", "median"),
        customer_median_units=("units", "median"),
    )
    global_value = float(train["order_value"].median())
    global_units = float(train["units"].median())

    def build_features(part: pd.DataFrame) -> pd.DataFrame:
        out = part[["order_value", "units", "n_lines"]].copy()
        out["value_per_unit"] = out["order_value"] / out["units"].replace(0, np.nan)
        baseline = part[["customer_id"]].join(customer_baseline, on="customer_id")
        median_value = baseline["customer_median_value"].fillna(global_value).clip(lower=1e-9)
        median_units = baseline["customer_median_units"].fillna(global_units).clip(lower=1e-9)
        out["value_vs_customer_avg"] = part["order_value"].to_numpy() / median_value.to_numpy()
        out["units_vs_customer_avg"] = part["units"].to_numpy() / median_units.to_numpy()
        return np.log1p(out.replace([np.inf, -np.inf], np.nan).clip(lower=0))

    X_train = build_features(train)
    X_test = build_features(test)
    medians = X_train.median().fillna(0)
    X_train = X_train.fillna(medians)
    X_test = X_test.fillna(medians)

    model = IsolationForest(
        n_estimators=300, contamination="auto", random_state=seed, n_jobs=-1
    ).fit(X_train)
    test["anomaly_score"] = -model.score_samples(X_test)

    k = int(test["label"].sum())
    if k:
        top = test.nlargest(k, "anomaly_score")
        precision_at_k = float(top["label"].mean())
        pr_auc = float(average_precision_score(test["label"], test["anomaly_score"]))
    else:
        precision_at_k = None
        pr_auc = None

    metrics = {
        "n_orders_train": int(len(train)),
        "n_orders_scored": int(len(test)),
        "n_injected": k,
        "train_end": str(train["order_ts"].max()),
        "test_start": str(test["order_ts"].min()),
        "precision_at_k": round(precision_at_k, 4) if precision_at_k is not None else None,
        "pr_auc": round(pr_auc, 4) if pr_auc is not None else None,
        "evaluation": "chronological holdout; labels used for evaluation only",
    }
    return {"metrics": metrics, "scores": test.reset_index(drop=True)}
