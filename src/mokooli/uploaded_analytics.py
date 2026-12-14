"""Customer-level RFM and monthly cohort retention analytics.

Retention is descriptive: each cohort is defined by first observed purchase
month and activity is measured by distinct-order presence in each later month.
"""
from __future__ import annotations

import pandas as pd


def _validated_orders(order_lines: pd.DataFrame) -> pd.DataFrame:
    required = {"order_id", "order_date", "customer_id", "revenue"}
    missing = required - set(order_lines.columns)
    if missing:
        raise ValueError(f"Missing columns for customer analytics: {', '.join(sorted(missing))}")
    df = order_lines[["order_id", "order_date", "customer_id", "revenue"]].copy()
    if df.empty:
        return df
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce", utc=True)
    if df["order_date"].isna().any():
        raise ValueError("Customer analytics requires valid order_date values.")
    if df[["order_id", "customer_id"]].isna().any().any():
        raise ValueError("Customer analytics requires non-empty order and customer identifiers.")
    df["order_id"] = df["order_id"].astype("string").str.strip()
    df["customer_id"] = df["customer_id"].astype("string").str.strip()
    if df[["order_id", "customer_id"]].eq("").any().any():
        raise ValueError("Customer analytics requires non-empty order and customer identifiers.")
    return df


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

    df = _validated_orders(order_lines)
    df["revenue"] = pd.to_numeric(order_lines["revenue"], errors="raise")
    if df["revenue"].isna().any():
        raise ValueError("RFM analysis requires non-empty revenue values.")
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


def build_cohort_retention(order_lines: pd.DataFrame) -> pd.DataFrame:
    """Return a cohort-by-age-month retention matrix (0..1).

    A customer is retained in an age month when at least one distinct order
    exists in that calendar month. Month zero is 100% by definition.
    Future/unobserved cohort ages are NaN, not zero. Cohorts are not
    seasonality-adjusted and this is not a causal or predictive measure.
    """
    df = _validated_orders(order_lines)
    if df.empty:
        return pd.DataFrame()

    df["order_month"] = df["order_date"].dt.tz_convert(None).dt.to_period("M")
    first_month = df.groupby("customer_id")["order_month"].min().rename("cohort_month")
    activity = df[["customer_id", "order_id", "order_month"]].drop_duplicates()
    activity = activity.join(first_month, on="customer_id")
    activity["cohort_age"] = (
        (activity["order_month"].dt.year - activity["cohort_month"].dt.year) * 12
        + activity["order_month"].dt.month - activity["cohort_month"].dt.month
    )
    active = activity.groupby(["cohort_month", "cohort_age"])["customer_id"].nunique()
    cohort_sizes = first_month.groupby(first_month).size()
    retention = active.unstack("cohort_age").div(cohort_sizes, axis=0)
    max_age = int(activity["cohort_age"].max())
    retention = retention.reindex(columns=range(max_age + 1))
    retention.index = retention.index.astype(str)
    retention.columns = [f"Month {int(age)}" for age in retention.columns]
    return retention.sort_index()


