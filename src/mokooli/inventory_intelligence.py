"""Sales-history demand signals and optional stock coverage analysis."""
from __future__ import annotations

import numpy as np
import pandas as pd

_REQUIRED = {"order_date", "product_id", "quantity"}


def build_inventory_intelligence(order_lines: pd.DataFrame) -> pd.DataFrame:
    """Summarize daily product demand; calculate replenishment only with stock + lead time.

    Demand windows are anchored to the latest date in the selected data. The
    recent-vs-prior comparison uses two 14-calendar-day windows. Stock and
    lead-time inputs must be constant per product within the supplied rows.
    """
    missing = _REQUIRED - set(order_lines.columns)
    if missing:
        raise ValueError(f"Missing columns for inventory intelligence: {', '.join(sorted(missing))}")
    if order_lines.empty:
        return pd.DataFrame()

    columns = ["order_date", "product_id", "quantity"]
    has_stock = "stock_on_hand" in order_lines.columns
    has_lead = "lead_time_days" in order_lines.columns
    if has_stock:
        columns.append("stock_on_hand")
    if has_lead:
        columns.append("lead_time_days")
    df = order_lines[columns].copy()
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce", utc=True)
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce")
    if df[["order_date", "quantity", "product_id"]].isna().any().any():
        raise ValueError("Inventory intelligence requires valid dates, product IDs and quantities.")
    if (df["quantity"] <= 0).any() or not np.isfinite(df["quantity"].to_numpy(dtype=float)).all():
        raise ValueError("Inventory intelligence requires finite quantities greater than zero.")
    df["product_id"] = df["product_id"].astype("string").str.strip()
    if df["product_id"].eq("").any():
        raise ValueError("Inventory intelligence requires non-empty product IDs.")

    for field in ("stock_on_hand", "lead_time_days"):
        if field in df:
            df[field] = pd.to_numeric(df[field], errors="coerce")
            if df[field].isna().any() or not np.isfinite(df[field].to_numpy(dtype=float)).all():
                raise ValueError(f"{field} must contain finite numeric values.")
            if (df[field] < 0).any():
                raise ValueError(f"{field} cannot be negative.")
            if field == "lead_time_days" and (df[field] % 1 != 0).any():
                raise ValueError("lead_time_days must contain whole calendar days.")

    df["day"] = df["order_date"].dt.tz_convert(None).dt.floor("D")
    end_day = df["day"].max()
    recent_start = end_day - pd.Timedelta(days=13)
    prior_start = end_day - pd.Timedelta(days=27)
    full_days = pd.date_range(df["day"].min(), end_day, freq="D")
    results = []

    for product, group in df.groupby("product_id", sort=True):
        daily = group.groupby("day")["quantity"].sum().reindex(full_days, fill_value=0.0)
        avg_daily = float(daily.mean())
        recent_avg = float(daily.loc[recent_start:end_day].mean())
        prior_avg = float(daily.loc[prior_start:recent_start - pd.Timedelta(days=1)].mean())
        change = ((recent_avg / prior_avg) - 1) * 100 if prior_avg > 0 else np.nan
        cv = float(daily.std(ddof=0) / avg_daily) if avg_daily > 0 else 0.0

        if pd.notna(change) and change >= 20:
            signal = "Demand accelerating"
        elif pd.notna(change) and change <= -20:
            signal = "Demand slowing"
        elif cv >= 1.5:
            signal = "Intermittent / volatile"
        else:
            signal = "Stable / insufficient movement"

        row = {
            "product_id": str(product),
            "units_sold": float(group["quantity"].sum()),
            "active_days": int(group["day"].nunique()),
            "days_in_window": int(len(full_days)),
            "avg_daily_demand": avg_daily,
            "recent_14d_avg_daily": recent_avg,
            "prior_14d_avg_daily": prior_avg,
            "demand_change_pct": float(change) if pd.notna(change) else np.nan,
            "daily_demand_cv": cv,
            "demand_signal": signal,
            "stock_on_hand": np.nan,
            "lead_time_days": np.nan,
            "days_of_cover": np.nan,
            "reorder_point_units": np.nan,
            "replenishment_status": "Not assessed — add stock_on_hand and lead_time_days",
        }
        if has_stock and has_lead:
            for field in ("stock_on_hand", "lead_time_days"):
                values = group[field].drop_duplicates()
                if len(values) != 1:
                    raise ValueError(f"{field} must be constant for each product in the selected data.")
                row[field] = float(values.iloc[0])
            if avg_daily > 0:
                row["days_of_cover"] = row["stock_on_hand"] / avg_daily
            row["reorder_point_units"] = avg_daily * row["lead_time_days"]
            row["replenishment_status"] = (
                "Review replenishment" if row["stock_on_hand"] <= row["reorder_point_units"]
                else "Coverage above lead-time demand"
            )
        results.append(row)

    return pd.DataFrame(results).sort_values(
        ["demand_signal", "units_sold"], ascending=[True, False]
    ).reset_index(drop=True)
