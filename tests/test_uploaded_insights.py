import pandas as pd
import pytest

from mokooli.uploaded_insights import _cohort_repeat_summary, build_uploaded_insights


def sample_orders():
    return pd.DataFrame(
        [
            ["O1", "2026-01-01", "A", "Home", 30.0],
            ["O1", "2026-01-01", "A", "Beauty", 10.0],
            ["O2", "2026-02-01", "A", "Home", 40.0],
            ["O3", "2026-01-15", "B", "Home", 20.0],
            ["O4", "2025-10-01", "C", "Home", 10.0],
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


def test_cohort_summary_uses_first_purchase_month_and_distinct_orders():
    rows = []
    # January cohort: 2 of 5 customers repeat.
    for index in range(5):
        rows.append([f"J{index}", f"2026-01-{index + 1:02d}", f"JA{index}"])
    rows.extend([["JX1", "2026-02-01", "JA0"], ["JX2", "2026-02-02", "JA1"]])
    # February cohort: 4 of 5 customers repeat.
    for index in range(5):
        rows.append([f"F{index}", f"2026-02-{index + 1:02d}", f"FB{index}"])
    rows.extend([[f"FX{index}", "2026-03-01", f"FB{index}"] for index in range(4)])
    frame = pd.DataFrame(rows, columns=["order_id", "order_date", "customer_id"])

    result = _cohort_repeat_summary(frame)

    assert result is not None
    assert result["cohort_month"] == "2026-01"
    assert result["customers"] == 5
    assert result["repeat_customers"] == 2
    assert result["repeat_rate"] == pytest.approx(0.4)
    assert result["eligible_cohorts"] == 2


def test_cohort_summary_suppresses_small_or_single_cohort_samples():
    frame = pd.DataFrame(
        [["O1", "2026-01-01", "A"], ["O2", "2026-02-01", "A"]],
        columns=["order_id", "order_date", "customer_id"],
    )
    assert _cohort_repeat_summary(frame) is None


def test_cohort_minimum_size_must_be_positive():
    with pytest.raises(ValueError, match="at least one"):
        _cohort_repeat_summary(sample_orders(), min_cohort_size=0)
