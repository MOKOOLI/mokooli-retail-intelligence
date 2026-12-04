import numpy as np
import pandas as pd
import pytest

from mokooli.forecasting import forecast


class _Result:
    def __init__(self, frame):
        self.frame = frame

    def df(self):
        return self.frame.copy()


class _Connection:
    def __init__(self, frame):
        self.frame = frame

    def execute(self, query):
        return _Result(self.frame)


def test_forecast_reports_wape_and_handles_zero_revenue_days():
    dates = pd.date_range("2023-01-01", periods=260, freq="D")
    revenue = 900 + 120 * np.sin(np.arange(len(dates)) * 2 * np.pi / 7)
    revenue = revenue.astype(float)
    revenue[[190, 197, 203]] = 0.0
    frame = pd.DataFrame({"d": dates, "revenue": revenue})

    result = forecast(_Connection(frame), test_days=30, seed=42)
    metrics = result["metrics"]

    assert metrics["mape_scope"] == "positive-revenue days only"
    assert 0 <= metrics["model_wape"]
    assert 0 <= metrics["naive_wape"]
    assert len(result["pred"]) == 30


def test_forecast_rejects_non_positive_holdout_length():
    frame = pd.DataFrame({
        "d": pd.date_range("2024-01-01", periods=180, freq="D"),
        "revenue": np.full(180, 100.0),
    })
    with pytest.raises(ValueError, match="positive"):
        forecast(_Connection(frame), test_days=0, seed=42)
