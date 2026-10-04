"""Unsupervised detection of suspicious orders with Isolation Forest."""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score


def detect(con, seed: int) -> dict:
    df = con.execute("""
        SELECT o.order_id, o.is_injected_anomaly::INT AS label, o.order_value, o.units, o.n_lines,
               o.discount_pct, o.order_value / NULLIF(o.units, 0) AS value_per_unit,
               o.order_value / c.avg_value AS value_vs_customer_avg,
               o.units / c.avg_units AS units_vs_customer_avg
        FROM fact_orders o
        JOIN (SELECT customer_id, MEDIAN(order_value) AS avg_value, MEDIAN(units) AS avg_units
              FROM fact_orders GROUP BY 1) c USING(customer_id)
    """).df()
    feats = ["order_value", "units", "n_lines", "value_per_unit", "value_vs_customer_avg", "units_vs_customer_avg"]
    X = np.log1p(df[feats].fillna(0).clip(lower=0))
    iso = IsolationForest(n_estimators=300, contamination="auto", random_state=seed, n_jobs=-1).fit(X)
    df["anomaly_score"] = -iso.score_samples(X)
    k = int(df["label"].sum())
    top = df.nlargest(k, "anomaly_score")
    return {"metrics": {"n_orders_scored": int(len(df)), "n_injected": k,
                        "precision_at_k": round(float(top["label"].mean()), 4),
                        "pr_auc": round(float(average_precision_score(df["label"], df["anomaly_score"])), 4)},
            "scores": df}
