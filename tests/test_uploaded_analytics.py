import pandas as pd

from mokooli.uploaded_analytics import build_rfm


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
    try:
        build_rfm(pd.DataFrame({"order_id": ["1"]}))
    except ValueError as exc:
        assert "Missing columns" in str(exc)
    else:
        raise AssertionError("Expected a validation error")
