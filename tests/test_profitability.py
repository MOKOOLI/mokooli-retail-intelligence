import pandas as pd
import pytest

from mokooli.profitability import build_profitability


def sample_orders():
    return pd.DataFrame(
        [
            ["O1", "C1", "P1", 2, 100.0, 60.0],
            ["O1", "C1", "P2", 1, 50.0, 20.0],
            ["O2", "C2", "P1", 1, 100.0, 70.0],
        ],
        columns=["order_id", "customer_id", "product_id", "quantity", "unit_price", "unit_cost"],
    ).assign(category=["Home", "Beauty", "Home"])
    )


def test_profitability_aggregates_gross_profit_by_product_and_customer():
    result = build_profitability(sample_orders())
    p1 = result["products"].set_index("product_id").loc["P1"]
    c1 = result["customers"].set_index("customer_id").loc["C1"]

    assert p1["revenue"] == 300.0
    assert p1["estimated_cost"] == 190.0
    assert p1["gross_profit"] == 110.0
    assert p1["gross_margin_pct"] == pytest.approx(36.6666667)
    assert c1["gross_profit"] == 110.0
    home = result["categories"].set_index("category").loc["Home"]
    assert home["gross_profit"] == 110.0


def test_profitability_requires_unit_cost():
    frame = sample_orders().drop(columns=["unit_cost"])
    with pytest.raises(ValueError, match="requires unit_cost"):
        build_profitability(frame)


def test_profitability_rejects_negative_cost():
    frame = sample_orders()
    frame.loc[0, "unit_cost"] = -1
    with pytest.raises(ValueError, match="non-negative"):
        build_profitability(frame)


def test_profitability_rejects_missing_numeric_values():
    frame = sample_orders()
    frame.loc[0, "unit_cost"] = None
    with pytest.raises(ValueError, match="valid numeric"):
        build_profitability(frame)


def test_profitability_empty_data_returns_empty_tables():
    frame = sample_orders().iloc[0:0]
    result = build_profitability(frame)

    assert result["products"].empty
    assert result["customers"].empty



def test_profitability_rejects_overflow_in_derived_values():
    frame = sample_orders()
    frame.loc[0, "quantity"] = 1e308
    frame.loc[0, "unit_price"] = 1e308
    with pytest.raises(ValueError, match="non-finite"):
        build_profitability(frame)
