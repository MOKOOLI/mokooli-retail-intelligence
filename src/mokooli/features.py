"""Point-in-time feature engineering (no data leakage: features use only data before the cutoff)."""
from __future__ import annotations

import pandas as pd


def churn_dataset(con, cutoff: str, horizon_days: int, active_window_days: int = 180) -> pd.DataFrame:
    """Population = customers who bought in the `active_window_days` before the cutoff
    (already-lost customers are trivially predictable and would inflate metrics)."""
    try:
        cutoff = pd.Timestamp(cutoff).date().isoformat()
    except (TypeError, ValueError) as exc:
        raise ValueError("cutoff must be a valid ISO date") from exc
    if not isinstance(horizon_days, int) or horizon_days <= 0:
        raise ValueError("horizon_days must be a positive integer")
    if not isinstance(active_window_days, int) or active_window_days <= 0:
        raise ValueError("active_window_days must be a positive integer")

    q = f"""
    WITH hist AS (
        SELECT * FROM fact_orders WHERE order_date < DATE '{cutoff}' AND NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned
    ), feats AS (
        SELECT customer_id,
            DATE_DIFF('day', MAX(order_date), DATE '{cutoff}')            AS recency_days,
            COUNT(*)                                                       AS frequency,
            SUM(order_value)                                               AS monetary,
            AVG(order_value)                                               AS avg_order_value,
            STDDEV_SAMP(order_value)                                       AS std_order_value,
            DATE_DIFF('day', MIN(order_date), DATE '{cutoff}')            AS tenure_days,
            AVG(is_returned::INT)                                          AS return_rate,
            AVG((discount_pct > 0)::INT)                                   AS discount_share,
            AVG(n_categories)                                              AS avg_categories,
            COUNT(*) FILTER (WHERE order_date >= DATE '{cutoff}' - INTERVAL 30 DAY)  AS orders_30d,
            COUNT(*) FILTER (WHERE order_date >= DATE '{cutoff}' - INTERVAL 90 DAY)  AS orders_90d,
            COUNT(*) FILTER (WHERE order_date >= DATE '{cutoff}' - INTERVAL 180 DAY
                               AND order_date <  DATE '{cutoff}' - INTERVAL 90 DAY)  AS orders_prev_90d,
            AVG((DAYOFWEEK(order_date) IN (0, 6))::INT)                    AS weekend_share,
            AVG((channel = 'mobile_app')::INT)                             AS mobile_share,
            AVG((channel = 'marketplace')::INT)                            AS marketplace_share
        FROM hist GROUP BY customer_id
    ), future AS (
        SELECT DISTINCT customer_id FROM fact_orders
        WHERE order_date >= DATE '{cutoff}' AND order_date < DATE '{cutoff}' + INTERVAL {horizon_days} DAY
          AND NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned
    )
    SELECT f.*, COALESCE(c.country, 'Unknown') AS country,
           COALESCE(c.age, (SELECT MEDIAN(age) FROM customers), 0) AS age,
           COALESCE(c.acquisition_channel, 'unknown') AS acquisition_channel,
           COALESCE(c.newsletter, FALSE)::INT AS newsletter,
           (fu.customer_id IS NULL)::INT AS churned
    FROM feats f JOIN customers c USING(customer_id)
    LEFT JOIN future fu USING(customer_id)
    """
    df = con.execute(q).df()
    df = df[df["recency_days"] <= active_window_days].reset_index(drop=True)
    df["std_order_value"] = df["std_order_value"].fillna(0)
    df["order_trend"] = (df["orders_90d"] + 1) / (df["orders_prev_90d"] + 1)
    df["orders_per_month"] = df["frequency"] / (df["tenure_days"] / 30 + 1)
    return df


NUMERIC = ["recency_days", "frequency", "monetary", "avg_order_value", "std_order_value", "tenure_days",
           "return_rate", "discount_share", "avg_categories", "orders_30d", "orders_90d", "orders_prev_90d",
           "weekend_share", "mobile_share", "marketplace_share", "order_trend", "orders_per_month",
           "age", "newsletter"]
CATEGORICAL = ["country", "acquisition_channel"]
