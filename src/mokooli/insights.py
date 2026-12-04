"""Translate validated pipeline metrics into transparent, actionable retail decisions.

This module deliberately uses deterministic rules rather than an LLM so every
recommendation is reproducible, auditable, and safe to show in a business report.
"""
from __future__ import annotations

from typing import Any


def build_insights(metrics: dict[str, Any]) -> list[dict[str, Any]]:
    """Return prioritized recommendations supported by the supplied metrics."""
    insights: list[dict[str, Any]] = []

    churn = metrics.get("churn", {})
    churn_models = churn.get("metrics", {})
    boosted = churn_models.get("gradient_boosting", {})
    auc = boosted.get("test_roc_auc")
    lift = churn.get("top_decile_lift")
    if isinstance(lift, (int, float)) and lift >= 1.5:
        insights.append({
            "priority": "high" if lift >= 2 else "medium",
            "area": "retention",
            "title": "Prioritize the highest-risk customer cohort",
            "evidence": f"Top-decile churn lift is {lift:.2f}x versus the test-set average.",
            "action": "Create a weekly CRM audience from the highest-risk 10% and test a targeted save offer against a holdout group.",
            "success_metric": "Incremental retained-customer rate and campaign contribution margin",
        })
    if isinstance(auc, (int, float)) and auc < 0.7:
        insights.append({
            "priority": "high",
            "area": "retention",
            "title": "Improve churn signal before automating outreach",
            "evidence": f"Churn ROC-AUC is {auc:.3f}, below the 0.70 monitoring threshold.",
            "action": "Review feature freshness, label definition, and time-based validation before activating customer-level campaigns.",
            "success_metric": "Out-of-time ROC-AUC, PR-AUC, and calibration",
        })

    forecast = metrics.get("forecast", {})
    improvement = forecast.get("mae_improvement_pct")
    if isinstance(improvement, (int, float)):
        if improvement > 0:
            insights.append({
                "priority": "medium",
                "area": "planning",
                "title": "Use the forecast as a replenishment planning signal",
                "evidence": f"Forecast MAE improves {improvement:.1f}% over the seasonal-naive baseline.",
                "action": "Pilot the 7-day forecast in one product category; compare stockouts and excess inventory with a control category.",
                "success_metric": "Stockout rate, inventory days, and forecast MAE",
            })
        else:
            insights.append({
                "priority": "high",
                "area": "planning",
                "title": "Keep the baseline forecast in control",
                "evidence": f"The model MAE is {-improvement:.1f}% worse than the seasonal-naive baseline.",
                "action": "Do not operationalize the model yet; inspect holiday effects, zero-revenue days, and category-level forecast errors.",
                "success_metric": "Out-of-time MAE versus seasonal-naive baseline",
            })

    anomaly = metrics.get("anomaly", {})
    precision = anomaly.get("precision_at_k")
    if isinstance(precision, (int, float)):
        insights.append({
            "priority": "high" if precision >= 0.8 else "low",
            "area": "risk",
            "title": "Review the highest-scored unusual orders",
            "evidence": f"Anomaly precision@k is {precision:.1%} on the synthetic benchmark.",
            "action": "Treat anomaly scores as a review queue, not automatic fraud decisions; validate against confirmed outcomes before deployment.",
            "success_metric": "Analyst-confirmed alert precision and review time per case",
        })

    kpis = metrics.get("kpis", {})
    revenue, orders, aov = (kpis.get("total_revenue"), kpis.get("total_orders"), kpis.get("avg_order_value"))
    if isinstance(revenue, (int, float)) and isinstance(orders, (int, float)) and orders > 0:
        insights.append({
            "priority": "low",
            "area": "commercial",
            "title": "Track revenue and basket value together",
            "evidence": f"Reported revenue is {revenue:,.2f} across {orders:,.0f} orders"
                        + (f" (average order value {aov:,.2f})." if isinstance(aov, (int, float)) else "."),
            "action": "Review average order value alongside order volume each week so promotions that grow orders but erode basket value are visible.",
            "success_metric": "Net revenue, order count, and average order value",
        })

    rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(insights, key=lambda item: (rank[item["priority"]], item["area"]))
