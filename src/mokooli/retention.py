"""Translate churn scores into an explainable score-weighted exposure worklist.

This is a prioritization aid, not a profit or campaign-ROI estimate. The current
dataset has revenue proxies but no product margin, contact cost, or measured
campaign uplift; those are deliberately not fabricated here.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

REQUIRED_COLUMNS = {"customer_id", "avg_order_value", "orders_per_month", "churn_score"}


def build_opportunities(
    scored_customers: pd.DataFrame,
    horizon_days: int = 90,
    top_n: int | None = 5_000,
) -> pd.DataFrame:
    """Rank a scored customer cohort by model-score-weighted revenue exposure.

    Expected horizon revenue is a simple run-rate proxy:
    average order value × monthly order frequency × horizon months.
    It is not a calibrated expected loss, forecast of realized revenue, or gross margin estimate.
    """
    missing = REQUIRED_COLUMNS - set(scored_customers.columns)
    if missing:
        raise ValueError(f"Missing required retention columns: {sorted(missing)}")
    if horizon_days <= 0:
        raise ValueError("horizon_days must be positive")
    if top_n is not None and top_n <= 0:
        raise ValueError("top_n must be positive or None")
    expected_col = f"expected_revenue_{horizon_days}d"
    risk_col = f"score_weighted_revenue_{horizon_days}d"
    if scored_customers.empty:
        return pd.DataFrame(columns=[
            "customer_id", "churn_score", "risk_band", "value_band",
            expected_col, risk_col, "priority_rank", "recommended_action",
        ])

    result = scored_customers.copy()
    numeric = ["avg_order_value", "orders_per_month", "churn_score"]
    for column in numeric:
        result[column] = pd.to_numeric(result[column], errors="coerce")
    values = result[numeric].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Retention inputs must contain only finite numeric values")
    if (result["avg_order_value"] < 0).any() or (result["orders_per_month"] < 0).any():
        raise ValueError("Revenue and order-frequency inputs cannot be negative")
    if not result["churn_score"].between(0, 1).all():
        raise ValueError("churn_score must be between 0 and 1")
    if result["customer_id"].isna().any() or result["customer_id"].duplicated().any():
        raise ValueError("customer_id must be present and unique within the scored cohort")

    horizon_months = horizon_days / 30.4375
    result[expected_col] = (
        result["avg_order_value"] * result["orders_per_month"] * horizon_months
    )
    result[risk_col] = result[expected_col] * result["churn_score"]

    probability = result["churn_score"]
    result["risk_band"] = np.select(
        [probability >= 0.70, probability >= 0.40, probability >= 0.20],
        ["High", "Elevated", "Watch"],
        default="Low",
    )
    value_rank = result[expected_col].rank(method="average", pct=True)
    result["value_band"] = np.select(
        [value_rank >= 0.80, value_rank >= 0.40],
        ["High", "Medium"],
        default="Low",
    )
    result["recommended_action"] = np.select(
        [
            (result["risk_band"] == "High") & (result["value_band"] == "High"),
            (result["risk_band"].isin(["High", "Elevated"])) & (result["value_band"] != "Low"),
            result["risk_band"].isin(["High", "Elevated"]),
            result["risk_band"] == "Watch",
        ],
        [
            "Personal retention review",
            "Targeted win-back review",
            "Low-cost re-engagement review",
            "Lifecycle monitoring",
        ],
        default="No immediate action",
    )
    if "segment" in result.columns:
        playbooks = {
            "Champions": "VIP recognition and relationship reinforcement",
            "Loyal": "Loyalty and repeat-purchase reinforcement",
            "Slipping": "Reactivation and recent-activity follow-up",
            "Needs Attention": "Personalized re-engagement",
            "At Risk": "Win-back sequence test",
            "Hibernating": "Low-cost reactivation experiment",
            "Lost": "Low-cost reactivation test; avoid expensive outreach",
        }
        result["segment_playbook"] = (
            result["segment"].astype("string").map(playbooks).fillna("Standard lifecycle review")
        )

    result = result.sort_values(
        [risk_col, "churn_score"],
        ascending=False,
        kind="stable",
    ).reset_index(drop=True)
    result.insert(0, "priority_rank", np.arange(1, len(result) + 1))
    if top_n is not None:
        result = result.head(top_n).copy()
    return result
