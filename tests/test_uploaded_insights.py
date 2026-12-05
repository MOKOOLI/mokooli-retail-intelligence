import pandas as pd
import pytest

from mokooli.uploaded_insights import build_uploaded_insights


def sample_orders():
    return pd.DataFrame(
        [
            ["O1", "2026-01-01", "A", "Home", 30.0],
            ["O1", "2026-01-01", "A", "Beauty", 10.0],
            ["O2", "2026-02-01", "A", "Home", 40.0],
            ["O3", "2026-01-15", "B", "Home", 20.0],
            ["O4", "2026-01-20", "C", "Home", 10.0],
        ],
        columns=["order_id", "order_date", "customer_id", "category", "revenue"],
    )


def test_uploaded_insights_are_grounded_in_order_lines():
    insights = build_uploaded_insights(sample_orders())

    assert {item["area"] for item in insights} >= {"customer_retention", "customer_lifecycle", "merchandising"}
    assert all(item["evidence"] and item["action"] and item["success_metric"] for item in insights)
    assert any("33.3%" in item["evidence"] for item in insights if item["area"] == "customer_retention")


def test_empty_input_returns_no_recommendations():
    frame = pd.DataFrame(columns=["order_id", "order_date", "customer_id", "category", "revenue"])
    assert build_uploaded_insights(frame) == []


def test_missing_required_column_is_rejected():
    with pytest.raises(ValueError, match="Missing columns"):
        build_uploaded_insights(pd.DataFrame({"order_id": ["1"]}))


def test_negative_revenue_is_rejected():
    frame = sample_orders()
    frame.loc[0, "revenue"] = -1
    with pytest.raises(ValueError, match="Revenue cannot be negative"):
        build_uploaded_insights(frame)
