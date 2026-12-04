from mokooli.insights import build_insights


def test_builds_actionable_insights_from_metrics():
    metrics = {
        "churn": {"top_decile_lift": 2.4, "metrics": {"gradient_boosting": {"test_roc_auc": 0.82}}},
        "forecast": {"mae_improvement_pct": 18.5},
        "anomaly": {"precision_at_k": 0.91},
        "kpis": {"total_revenue": 125000.0, "total_orders": 2500, "avg_order_value": 50.0},
    }

    insights = build_insights(metrics)

    assert {item["area"] for item in insights} == {"retention", "planning", "risk", "commercial"}
    assert insights[0]["priority"] == "high"
    assert all(item["title"] and item["evidence"] and item["action"] for item in insights)


def test_does_not_invent_recommendations_without_evidence():
    assert build_insights({}) == []


def test_flags_forecast_that_loses_to_baseline():
    insights = build_insights({"forecast": {"mae_improvement_pct": -12.0}})

    assert len(insights) == 1
    assert insights[0]["priority"] == "high"
    assert "baseline" in insights[0]["title"].lower()
