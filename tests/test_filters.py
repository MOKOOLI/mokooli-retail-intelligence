from datetime import date

import pandas as pd
import pytest

from mokooli.filters import filter_order_lines


def sample_frame():
    return pd.DataFrame(
        {
            "order_date": pd.to_datetime(["2026-01-01", "2026-01-02", "2026-01-03"], utc=True),
            "category": ["Home", "Beauty", "Home"],
            "country": ["DE", "FR", "DE"],
            "revenue": [10.0, 20.0, 30.0],
        }
    )


def test_filters_are_inclusive_and_composable():
    result = filter_order_lines(
        sample_frame(), date(2026, 1, 1), date(2026, 1, 3),
        categories=["Home"], countries=["DE"],
    )
    assert result["revenue"].tolist() == [10.0, 30.0]


def test_empty_selection_returns_empty_frame():
    result = filter_order_lines(
        sample_frame(), date(2026, 1, 1), date(2026, 1, 3),
        categories=[], countries=["DE"],
    )
    assert result.empty


def test_reversed_date_range_is_rejected():
    with pytest.raises(ValueError, match="start_day"):
        filter_order_lines(sample_frame(), date(2026, 1, 3), date(2026, 1, 1))


def test_missing_filter_columns_are_rejected():
    with pytest.raises(ValueError, match="Missing filter columns"):
        filter_order_lines(pd.DataFrame({"order_date": pd.to_datetime(["2026-01-01"], utc=True)}),
                           date(2026, 1, 1), date(2026, 1, 1))
