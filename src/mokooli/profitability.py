"""Descriptive product and customer profitability analytics."""
from __future__ import annotations

import numpy as np
import pandas as pd


_REQUIRED = {"order_id", "customer_id", "product_id", "quantity", "unit_price", "unit_cost"}


def build_profitability(order_lines: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Aggregate gross profit where valid unit-cost data is supplied.

    Gross profit is revenue less supplied unit cost times quantity. It excludes
    overhead, shipping, tax, discounts, returns and other unprovided adjustments.
    """
    missing = _REQUIRED - set(order_lines.columns)
    if missing:
        raise ValueError(
            "Profitability requires unit_cost and these fields: "
            + ", ".join(sorted(missing))
        )
    df = order_lines[list(_REQUIRED)].copy()
    if "category" in order_lines.columns:
        df["category"] = order_lines["category"].fillna("Uncategorized").astype(str).str.strip()
        df["category"] = df["category"].replace("", "Uncategorized")
    if df.empty:
        empty = pd.DataFrame()
        return {"products": empty, "customers": empty.copy()}

    for column in ("quantity", "unit_price", "unit_cost"):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    if df[["quantity", "unit_price", "unit_cost"]].isna().any().any():
        raise ValueError("Profitability requires valid numeric quantity, unit_price and unit_cost.")
    if not np.isfinite(df[["quantity", "unit_price", "unit_cost"]].to_numpy(dtype=float)).all():
        raise ValueError("Profitability requires finite quantity, unit_price and unit_cost values.")
    if not (df["quantity"] > 0).all():
        raise ValueError("Profitability requires quantity greater than zero.")
    if (df[["unit_price", "unit_cost"]] < 0).any().any():
        raise ValueError("Profitability requires non-negative unit_price and unit_cost.")

    df["revenue"] = df["quantity"] * df["unit_price"]
    df["cost"] = df["quantity"] * df["unit_cost"]
    df["gross_profit"] = df["revenue"] - df["cost"]
    calculated = df[["revenue", "cost", "gross_profit"]].to_numpy(dtype=float)
    if not np.isfinite(calculated).all():
        raise ValueError("Profitability calculation produced a non-finite value.")

    def aggregate(by: str) -> pd.DataFrame:
        result = df.groupby(by, as_index=False).agg(
            revenue=("revenue", "sum"),
            estimated_cost=("cost", "sum"),
            gross_profit=("gross_profit", "sum"),
            units_sold=("quantity", "sum"),
            orders=("order_id", "nunique"),
        )
        result["gross_margin_pct"] = (
            result["gross_profit"].div(result["revenue"].where(result["revenue"] != 0)) * 100
        )
        return result.sort_values("gross_profit", ascending=False).reset_index(drop=True)

    category_profit = aggregate("category") if "category" in df.columns else pd.DataFrame()
    return {
        "products": aggregate("product_id"),
        "customers": aggregate("customer_id"),
        "categories": category_profit,
    }
