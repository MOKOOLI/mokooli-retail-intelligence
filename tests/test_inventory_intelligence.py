import pandas as pd
import pytest

from mokooli.inventory_intelligence import build_inventory_intelligence


def sample():
    dates = pd.date_range("2026-01-01", periods=30, freq="D")
    rows = []
    for day in dates:
        rows.append([day, "P1", 2 if day < dates[-14] else 4])
        rows.append([day, "P2", 1])
    return pd.DataFrame(rows, columns=["order_date", "product_id", "quantity"])


def test_detects_accelerating_demand_and_does_not_invent_stock():
    result = build_inventory_intelligence(sample()).set_index("product_id")
    assert result.loc["P1", "demand_signal"] == "Demand accelerating"
    assert pd.isna(result.loc["P1", "days_of_cover"])
    assert "Not assessed" in result.loc["P1", "replenishment_status"]


def test_calculates_cover_and_reorder_point_only_with_both_inputs():
    frame = sample().assign(stock_on_hand=10, lead_time_days=5)
    result = build_inventory_intelligence(frame).set_index("product_id")
    assert result.loc["P2", "days_of_cover"] == pytest.approx(10.0)
    assert result.loc["P2", "reorder_point_units"] == pytest.approx(5.0)
    assert result.loc["P2", "replenishment_status"] == "Coverage above lead-time demand"


def test_requires_consistent_stock_and_lead_time_per_product():
    frame = sample().assign(stock_on_hand=10, lead_time_days=5)
    frame.loc[0, "stock_on_hand"] = 11
    with pytest.raises(ValueError, match="constant for each product"):
        build_inventory_intelligence(frame)


def test_rejects_negative_stock():
    frame = sample().assign(stock_on_hand=-1, lead_time_days=5)
    with pytest.raises(ValueError, match="cannot be negative"):
        build_inventory_intelligence(frame)


def test_empty_input_returns_empty_result():
    assert build_inventory_intelligence(sample().iloc[:0]).empty
