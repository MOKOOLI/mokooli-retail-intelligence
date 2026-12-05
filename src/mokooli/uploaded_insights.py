"""Transparent, deterministic insights for uploaded retailer order-line data.

These are descriptive signals and experiment suggestions, not causal findings,
industry benchmarks, or supervised predictions.
"""
from __future__ import annotations

import pandas as pd

from .uploaded_analytics import build_rfm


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

    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(insights, key=lambda item: (rank[item["priority"]], item["area"]))
