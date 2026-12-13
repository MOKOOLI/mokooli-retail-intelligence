"""Transparent, deterministic insights for uploaded retailer order-line data.

These are descriptive signals and experiment suggestions, not causal findings,
industry benchmarks, or supervised predictions.
"""
from __future__ import annotations

import pandas as pd

from .uploaded_analytics import build_rfm


def _cohort_repeat_summary(df: pd.DataFrame, *, min_cohort_size: int = 5) -> dict | None:
    """Summarize repeat-order behavior by first-purchase month.

    A customer is a repeat purchaser when they place at least two distinct
    orders anywhere in the observed dataset. This is not fixed-horizon
    retention and must not be interpreted as causal cohort performance.
    """
    if min_cohort_size < 1:
        raise ValueError("min_cohort_size must be at least one.")

    cohort_data = df[["customer_id", "order_id", "order_date"]].copy()
    cohort_data["order_date"] = pd.to_datetime(cohort_data["order_date"], errors="coerce", utc=True)
    cohort_data = cohort_data.dropna(subset=["customer_id", "order_id", "order_date"])
    if cohort_data.empty:
        return None

    customer_first = cohort_data.groupby("customer_id")["order_date"].min().rename("first_order")
    customer_orders = cohort_data.groupby("customer_id")["order_id"].nunique().rename("orders")
    customer = pd.concat([customer_first, customer_orders], axis=1).reset_index()
    customer["cohort_month"] = customer["first_order"].dt.strftime("%Y-%m")
    customer["is_repeat"] = customer["orders"] >= 2

    cohorts = (
        customer.groupby("cohort_month", as_index=False)
        .agg(customers=("customer_id", "nunique"), repeat_customers=("is_repeat", "sum"))
    )
    cohorts = cohorts[cohorts["customers"] >= min_cohort_size].copy()
    if len(cohorts) < 2:
        return None

    cohorts["repeat_rate"] = cohorts["repeat_customers"] / cohorts["customers"]
    weakest = cohorts.sort_values(["repeat_rate", "cohort_month"], ascending=[True, True]).iloc[0]
    return {
        "cohort_month": str(weakest["cohort_month"]),
        "customers": int(weakest["customers"]),
        "repeat_customers": int(weakest["repeat_customers"]),
        "repeat_rate": float(weakest["repeat_rate"]),
        "eligible_cohorts": int(len(cohorts)),
    }


def build_uploaded_insights(order_lines: pd.DataFrame) -> list[dict[str, str]]:
    """Build evidence-backed business signals from validated order-line rows."""
    required = {"order_id", "customer_id", "category", "revenue", "order_date"}
    missing = required - set(order_lines.columns)
    if missing:
        raise ValueError(f"Missing columns for business insights: {', '.join(sorted(missing))}")
    if order_lines.empty:
        return []

    df = order_lines.copy()
    df["revenue"] = pd.to_numeric(df["revenue"], errors="raise")
    if (df["revenue"] < 0).any():
        raise ValueError("Revenue cannot be negative when generating business insights.")

    orders_per_customer = df.groupby("customer_id")["order_id"].nunique()
    repeat_share = float((orders_per_customer >= 2).mean()) if len(orders_per_customer) else 0.0
    rfm = build_rfm(df)
    at_risk = int(rfm["segment"].isin(["At risk", "Hibernating"]).sum())
    at_risk_share = at_risk / len(rfm) if len(rfm) else 0.0

    category_revenue = df.groupby("category")["revenue"].sum().sort_values(ascending=False)
    total_revenue = float(category_revenue.sum())
    top_category_share = float(category_revenue.iloc[0] / total_revenue) if total_revenue > 0 else 0.0

    insights: list[dict[str, str]] = []
    insights.append({
        "priority": "medium" if repeat_share < 0.25 else "low",
        "area": "customer_retention",
        "title": "Repeat-purchase baseline",
        "evidence": f"{repeat_share:.1%} of customers placed at least two distinct orders in the uploaded period.",
        "action": "Track repeat purchase by acquisition cohort and test a post-purchase follow-up against a holdout group.",
        "success_metric": "30/60-day repeat-purchase rate and contribution margin",
    })
    if at_risk_share > 0:
        insights.append({
            "priority": "medium" if at_risk_share >= 0.25 else "low",
            "area": "customer_lifecycle",
            "title": "Review dormant and at-risk RFM segments",
            "evidence": (
                f"{at_risk:,} of {len(rfm):,} customers ({at_risk_share:.1%}) are classified as "
                "At risk or Hibernating using recency relative to the latest date in this file."
            ),
            "action": "Inspect the segment worklist and test a relevant reactivation message; do not treat this rule-based segment as a churn prediction.",
            "success_metric": "Reactivation rate and incremental contribution margin versus holdout",
        })
    if top_category_share >= 0.4 and total_revenue > 0:
        insights.append({
            "priority": "low",
            "area": "merchandising",
            "title": "Monitor category revenue concentration",
            "evidence": (
                f"The leading category, {str(category_revenue.index[0])}, contributes "
                f"{top_category_share:.1%} of uploaded revenue."
            ),
            "action": "Review stock availability and margin in the leading category while testing adjacent-category discovery.",
            "success_metric": "Category gross profit share and cross-category basket rate",
        })

    cohort = _cohort_repeat_summary(df)
    if cohort is not None:
        insights.append({
            "priority": "medium" if cohort["repeat_rate"] < repeat_share else "low",
            "area": "cohort_intelligence",
            "title": f"Investigate the {cohort['cohort_month']} acquisition cohort",
            "evidence": (
                f"{cohort['repeat_rate']:.1%} of {cohort['customers']:,} customers first acquired in "
                f"{cohort['cohort_month']} placed another distinct order in the observed dataset; "
                f"{cohort['eligible_cohorts']} cohorts met the minimum size of five customers."
            ),
            "action": "Compare acquisition source, first-order category and follow-up experience for this cohort; test one lifecycle intervention against a holdout.",
            "success_metric": "Cohort repeat-purchase rate at a fixed 30/60-day horizon, measured against a comparable control",
        })

    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(insights, key=lambda item: (rank[item["priority"]], item["area"]))
