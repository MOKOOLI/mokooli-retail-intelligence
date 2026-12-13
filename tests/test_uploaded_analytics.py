import pandas as pd
import pytest

from mokooli.uploaded_analytics import build_cohort_retention, build_rfm


def test_rfm_aggregates_multiple_lines_into_distinct_orders():
    rows = pd.DataFrame(
        [
            ["O1", "2026-01-01", "A", 10.0],
            ["O1", "2026-01-01", "A", 5.0],
            ["O2", "2026-02-01", "A", 20.0],
            ["O3", "2026-01-15", "B", 7.0],
        ],
        columns=["order_id", "order_date", "customer_id", "revenue"],
    )
    result = build_rfm(rows).set_index("customer_id")
    assert result.loc["A", "frequency"] == 2
    assert result.loc["A", "monetary"] == 35.0
    assert result.loc["A", "recency_days"] == 0
    assert result.loc["B", "recency_days"] == 17


def test_rfm_handles_empty_dataset():
    empty = pd.DataFrame(columns=["order_id", "order_date", "customer_id", "revenue"])
    assert build_rfm(empty).empty


def test_rfm_rejects_missing_required_columns():
    with pytest.raises(ValueError, match="Missing columns"):
        build_rfm(pd.DataFrame({"order_id": ["1"]}))


def test_cohort_retention_counts_distinct_active_customers_by_month_age():
    rows = [
        ["A-JAN", "2026-01-03", "A", 10.0],
        ["A-JAN-2", "2026-01-20", "A", 12.0],
        ["B-JAN", "2026-01-05", "B", 10.0],
        ["A-FEB", "2026-02-02", "A", 10.0],
        ["B-MAR", "2026-03-02", "B", 10.0],
        ["C-FEB", "2026-02-10", "C", 10.0],
        ["C-MAR", "2026-03-10", "C", 10.0],
    ]
    frame = pd.DataFrame(rows, columns=["order_id", "order_date", "customer_id", "revenue"])

    result = build_cohort_retention(frame)

    assert result.loc["2026-01", "Month 0"] == pytest.approx(1.0)
    assert result.loc["2026-01", "Month 1"] == pytest.approx(0.5)
    assert result.loc["2026-01", "Month 2"] == pytest.approx(0.5)
    assert result.loc["2026-02", "Month 0"] == pytest.approx(1.0)
    assert result.loc["2026-02", "Month 1"] == pytest.approx(0.5)
    assert pd.isna(result.loc["2026-02", "Month 2"])


def test_cohort_retention_empty_input_returns_empty_matrix():
    frame = pd.DataFrame(columns=["order_id", "order_date", "customer_id", "revenue"])
    assert build_cohort_retention(frame).empty


def test_cohort_retention_rejects_invalid_dates():
    frame = pd.DataFrame(
        [["O1", "not-a-date", "A", 10.0]],
        columns=["order_id", "order_date", "customer_id", "revenue"],
    )
    with pytest.raises(ValueError, match="valid order_date"):
        build_cohort_retention(frame)
