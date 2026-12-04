"""Daily revenue forecasting (7-day lead time) vs a seasonal-naive baseline.

Trick that matters: the target is *detrended* - we predict a smoothed log ratio of net daily sales to the 28-day rolling mean,
so tree models don't have to extrapolate the growth trend they can't represent.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error

HORIZON = 7


def daily_series(con) -> pd.Series:
    s = con.execute("""SELECT order_date AS d, SUM(order_value) AS revenue FROM fact_orders
                       WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned GROUP BY 1 ORDER BY 1""").df()
    return s.set_index(pd.to_datetime(s["d"]))["revenue"].asfreq("D", fill_value=0)


def make_features(s: pd.Series, horizon: int = HORIZON) -> pd.DataFrame:
    """Direct multi-step setup: every feature is known `horizon` days in advance (no leakage)."""
    df = pd.DataFrame({"y": s})
    shifted = s.shift(horizon)
    for lag in (0, 7, 14, 21):
        df[f"lag_{lag + horizon}"] = shifted.shift(lag)
    for w in (7, 28, 91):
        df[f"roll_mean_{w}"] = shifted.rolling(w).mean()
    idx = df.index
    df["dow"], df["month"], df["day_of_month"] = idx.dayofweek, idx.month, idx.day
    df["black_friday_week"] = ((idx.month == 11) & (idx.day >= 24) & (idx.day <= 30)).astype(int)
    df["pre_christmas"] = ((idx.month == 12) & (idx.day <= 24)).astype(int)
    df = df.dropna()
    base = df["roll_mean_28"]
    for c in [c for c in df.columns if c.startswith(("lag_", "roll_mean"))]:
        df[f"rel_{c}"] = np.log((df[c] + 1.0) / (base + 1.0))
    return df


def forecast(con, test_days: int, seed: int) -> dict:
    if test_days <= 0:
        raise ValueError("test_days must be positive")
    s = daily_series(con)
    df = make_features(s)
    if len(df) <= test_days + 30:
        raise ValueError(
            f"Not enough usable daily history ({len(df)} rows) for a {test_days}-day holdout"
        )
    X_cols = [c for c in df.columns if c != "y"]
    # +1 keeps zero-sales days finite without pretending they were positive sales.
    target = np.log((df["y"] + 1.0) / (df["roll_mean_28"] + 1.0))
    tr, te = slice(None, -test_days), slice(-test_days, None)
    model = HistGradientBoostingRegressor(max_iter=600, learning_rate=0.03, min_samples_leaf=10, random_state=seed)
    model.fit(df[X_cols].iloc[tr], target.iloc[tr])
    test = df.iloc[te]
    pred = np.maximum(
        0.0,
        np.exp(model.predict(test[X_cols])) * (test["roll_mean_28"].to_numpy() + 1.0) - 1.0,
    )
    naive = test["lag_14"].to_numpy()       # seasonal naive with the same 7-day lead (t-14 = same weekday)
    actual = test["y"].to_numpy(dtype=float)
    nonzero = actual > 0
    if not nonzero.any():
        raise ValueError("Forecast holdout contains no positive-revenue days; MAPE is undefined")
    model_abs_error = np.abs(actual - pred)
    naive_abs_error = np.abs(actual - naive)
    total_revenue = float(actual.sum())
    m = {
        "horizon_days": HORIZON,
        "test_days": test_days,
        "mape_scope": "positive-revenue days only",
        "model_mape": round(float(mean_absolute_percentage_error(actual[nonzero], pred[nonzero])), 4),
        "naive_mape": round(float(mean_absolute_percentage_error(actual[nonzero], naive[nonzero])), 4),
        "model_wape": round(float(model_abs_error.sum() / total_revenue), 4) if total_revenue else None,
        "naive_wape": round(float(naive_abs_error.sum() / total_revenue), 4) if total_revenue else None,
        "model_mae": round(float(mean_absolute_error(actual, pred)), 2),
        "naive_mae": round(float(mean_absolute_error(actual, naive)), 2),
    }
    m["mae_improvement_pct"] = (
        round((1 - m["model_mae"] / m["naive_mae"]) * 100, 1)
        if m["naive_mae"] else None
    )
    return {"metrics": m, "series": s, "test_index": test.index, "pred": pred, "naive": naive}
