"""Deterministic customer action plans derived from RFM segments.

Actions are operational suggestions, not churn predictions or causal claims.
"""
from __future__ import annotations

import pandas as pd


_ACTIONS = {
    "At risk": (
        "high",
        "Run a targeted win-back test",
        "Customer has not ordered recently and has at least two observed orders.",
    ),
    "Hibernating": (
        "high",
        "Validate contact eligibility, then test a low-cost reactivation message",
        "Customer has been inactive for more than 90 days in the observed dataset.",
    ),
    "Champions": (
        "medium",
        "Offer an optional referral or early-access experience",
        "Recent repeat purchasing and above-median historical spend meet the champion rule.",
    ),
    "Loyal customers": (
        "medium",
        "Test a loyalty benefit or replenishment reminder",
        "Customer has multiple orders and recent activity in the observed dataset.",
    ),
    "New / developing": (
        "low",
        "Improve post-purchase onboarding and product discovery",
        "Customer does not yet meet the rule-based repeat-purchase segments.",
    ),
}


def build_customer_action_plan(rfm: pd.DataFrame) -> pd.DataFrame:
    """Return one explainable next-best-action row per customer."""
    required = {
        "customer_id", "segment", "recency_days", "frequency",
        "monetary", "avg_order_value", "rfm_score",
    }
    missing = required - set(rfm.columns)
    if missing:
        raise ValueError(f"Missing columns for customer action plan: {', '.join(sorted(missing))}")
    columns = [
        "customer_id", "segment", "priority", "recency_days", "frequency",
        "monetary", "avg_order_value", "rfm_score",
        "recommended_action", "reason",
    ]
    if rfm.empty:
        return pd.DataFrame(columns=columns)

    plan = rfm.copy()
    plan["segment"] = plan["segment"].astype("string")
    unknown = sorted(set(plan["segment"].dropna()) - set(_ACTIONS))
    if unknown:
        raise ValueError(f"Unsupported RFM segments: {', '.join(unknown)}")
    if plan["segment"].isna().any():
        raise ValueError("Customer action plan requires a segment for every customer.")

    plan["priority"] = plan["segment"].map(lambda value: _ACTIONS[value][0])
    plan["recommended_action"] = plan["segment"].map(lambda value: _ACTIONS[value][1])
    plan["reason"] = plan["segment"].map(lambda value: _ACTIONS[value][2])
    priority_order = {"high": 0, "medium": 1, "low": 2}
    plan["_priority_order"] = plan["priority"].map(priority_order)
    plan = plan.sort_values(
        ["_priority_order", "monetary", "recency_days"],
        ascending=[True, False, False],
        kind="stable",
    )
    return plan[columns].reset_index(drop=True)
