"""Customer-level RFM intelligence for retailer-uploaded order-line data.

This module deliberately avoids pretending that an unlabeled CSV can support a
supervised churn model. Recency is measured relative to the latest date in the
uploaded dataset, not today's date.
"""
from __future__ import annotations

import pandas as pd


def build_rfm(order_lines: pd.DataFrame) -> pd.DataFrame:
    required = {"order_id", "order_date", "customer_id", "revenue"}
    missing = required - set(order_lines.columns)
    if missing:
        raise ValueError(f"Missing columns for RFM analysis: {', '.join(sorted(missing))}")
    if order_lines.empty:
        return pd.DataFrame(columns=[
            "customer_id", "recency_days", "frequency", "monetary",
            "avg_order_value", "rfm_score", "segment",
        ])

    df = order_lines.copy()
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce", utc=True)
    if df["order_date"].isna().any():
        raise ValueError("RFM analysis requires valid order_date values.")
    if df[["order_id", "customer_id", "revenue"]].isna().any().any():
        raise ValueError("RFM analysis requires non-empty order, customer, and revenue values.")

    orders = (
        df.groupby(["customer_id", "order_id"], as_index=False)
        .agg(order_date=("order_date", "max"), order_value=("revenue", "sum"))
    )
    snapshot = orders["order_date"].max()
    rfm = orders.groupby("customer_id").agg(
        last_order=("order_date", "max"),
        frequency=("order_id", "nunique"),
        monetary=("order_value", "sum"),
        avg_order_value=("order_value", "mean"),
    )
    rfm["recency_days"] = (snapshot - rfm["last_order"]).dt.total_seconds() / 86400
    rfm["recency_days"] = rfm["recency_days"].round().astype(int)
    # Percentile ranks remain stable with small samples and tied values.
    r_score = (1 - rfm["recency_days"].rank(method="average", pct=True))
    f_score = rfm["frequency"].rank(method="average", pct=True)
    m_score = rfm["monetary"].rank(method="average", pct=True)
    rfm["rfm_score"] = ((r_score + f_score + m_score) / 3 * 100).round(1)

    conditions = [
        (rfm["recency_days"] <= 30) & (rfm["frequency"] >= 2) & (rfm["monetary"] >= rfm["monetary"].median()),
        (rfm["recency_days"] <= 60) & (rfm["frequency"] >= 2),
        (rfm["recency_days"] > 90) & (rfm["frequency"] >= 2),
        (rfm["recency_days"] > 90),
    ]
    labels = ["Champions", "Loyal customers", "At risk", "Hibernating"]
    rfm["segment"] = pd.Series("New / developing", index=rfm.index, dtype="string")
    for condition, label in zip(conditions, labels):
        rfm.loc[condition, "segment"] = label
    return rfm.reset_index()
