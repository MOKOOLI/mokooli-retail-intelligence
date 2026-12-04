import pandas as pd
import pytest

from mokooli.retention import build_opportunities


def _customers():
    return pd.DataFrame({
        "customer_id": [101, 102, 103, 104],
        "avg_order_value": [300.0, 50.0, 200.0, 25.0],
        "orders_per_month": [2.0, 4.0, 1.0, 1.0],
        "churn_score": [0.9, 0.5, 0.2, 0.1],
    })


def test_prioritizes_revenue_at_risk_not_probability_alone():
    result = build_opportunities(_customers(), horizon_days=90, top_n=None)
    assert result.iloc[0]["customer_id"] == 101
    assert result.iloc[0]["risk_band"] == "High"
    assert result.iloc[0]["value_band"] == "High"
    assert result.iloc[0]["recommended_action"] == "Personal retention review"
    assert result["priority_rank"].tolist() == [1, 2, 3, 4]
    assert "score_weighted_revenue_90d" in result.columns


def test_horizon_is_reflected_in_output_column_names():
    result = build_opportunities(_customers(), horizon_days=60)
    assert "expected_revenue_60d" in result.columns
    assert "score_weighted_revenue_60d" in result.columns


def test_rejects_probability_outside_unit_interval():
    customers = _customers()
    customers.loc[0, "churn_score"] = 1.2
    with pytest.raises(ValueError, match="between 0 and 1"):
        build_opportunities(customers)


def test_rejects_duplicate_customer_ids():
    customers = _customers()
    customers.loc[1, "customer_id"] = customers.loc[0, "customer_id"]
    with pytest.raises(ValueError, match="unique"):
        build_opportunities(customers)


def test_empty_cohort_returns_valid_schema():
    empty = _customers().iloc[0:0]
    result = build_opportunities(empty, horizon_days=90)
    assert result.empty
    assert "score_weighted_revenue_90d" in result.columns
