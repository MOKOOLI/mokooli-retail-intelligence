"""Composable, deterministic filters for the Streamlit retail pilot."""
from __future__ import annotations

from datetime import date

import pandas as pd


def filter_order_lines(
    frame: pd.DataFrame,
    start_day: date,
    end_day: date,
    *,
    categories: list[str] | None = None,
    countries: list[str] | None = None,
) -> pd.DataFrame:
    """Return a copy filtered by inclusive dates and optional category/country selections."""
    if start_day > end_day:
        raise ValueError("start_day must be on or before end_day")
    required = {"order_date", "category", "country"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing filter columns: {', '.join(sorted(missing))}")

    mask = frame["order_date"].dt.date.between(start_day, end_day)
    if categories is not None:
        mask &= frame["category"].isin(categories)
    if countries is not None:
        mask &= frame["country"].isin(countries)
    return frame.loc[mask].copy()
