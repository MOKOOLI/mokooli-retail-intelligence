"""Synthetic but realistic e-commerce data generator (fully vectorised with NumPy).

Every customer gets latent traits (purchase rate, basket size, lifetime) so that the
downstream ML models have real, learnable signal - not random noise.
"""
from __future__ import annotations

import logging

import numpy as np
import pandas as pd

from .config import Config

log = logging.getLogger(__name__)

COUNTRIES = ["Germany", "France", "UK", "Netherlands", "Spain", "Italy", "Sweden", "Poland", "UAE", "Turkey"]
COUNTRY_W = [0.22, 0.15, 0.17, 0.08, 0.09, 0.09, 0.05, 0.06, 0.05, 0.04]
CATEGORIES = {
    "Electronics": 180, "Home & Kitchen": 45, "Fashion": 38, "Beauty": 22, "Sports": 55,
    "Books": 15, "Toys": 28, "Grocery": 9, "Health": 25, "Automotive": 70,
}
CHANNELS = ["web", "mobile_app", "marketplace"]


def _daily_weights(days: pd.DatetimeIndex) -> np.ndarray:
    """Seasonality: weekly pattern, Black-Friday / Christmas peaks, summer dip, growth trend."""
    w = np.ones(len(days))
    w *= np.where(days.dayofweek >= 5, 1.25, 1.0)
    w *= np.where(days.month == 11, 1.35, 1.0)
    w *= np.where(days.month == 12, 1.55, 1.0)
    w *= np.where(days.month.isin([7, 8]), 0.85, 1.0)
    bf = (days.month == 11) & (days.day >= 24) & (days.day <= 30)
    w *= np.where(bf, 2.2, 1.0)
    w *= np.linspace(1.0, 1.35, len(days))
    return w


def generate(cfg: Config) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(cfg.seed)
    days = pd.date_range(cfg.start_date, cfg.end_date, freq="D")
    n_days = len(days)

    # ---------------- products ----------------
    cats = np.array(list(CATEGORIES))
    p_cat = rng.choice(cats, cfg.n_products, p=np.full(len(cats), 1 / len(cats)))
    base = np.array([CATEGORIES[c] for c in p_cat])
    products = pd.DataFrame({
        "product_id": np.arange(1, cfg.n_products + 1),
        "category": p_cat,
        "unit_price": np.round(base * rng.lognormal(0, 0.45, cfg.n_products), 2),
        "unit_cost": np.round(base * rng.lognormal(-0.55, 0.18, cfg.n_products), 2),
        "stock_on_hand": rng.integers(0, 220, cfg.n_products),
        "reorder_point": rng.integers(20, 65, cfg.n_products),
        "popularity": rng.pareto(1.6, cfg.n_products) + 0.05,
    })

    # ---------------- customers ----------------
    n = cfg.n_customers
    signup_idx = (rng.beta(1.1, 1.6, n) * (n_days - 30)).astype(int)
    rate = rng.gamma(1.6, 0.022, n)                    # orders / day
    basket = rng.lognormal(0.0, 0.35, n)               # spend multiplier
    loyalty = rng.normal(0, 1, n)
    mean_life = 420 * np.exp(0.45 * loyalty) * (1 + 6 * rate)
    life = rng.exponential(mean_life)
    churn_idx = np.minimum(signup_idx + life.astype(int), n_days - 1)
    channel_pref = rng.choice(CHANNELS, n, p=[0.45, 0.40, 0.15])
    customers = pd.DataFrame({
        "customer_id": np.arange(1, n + 1),
        "signup_date": days[signup_idx],
        "country": rng.choice(COUNTRIES, n, p=COUNTRY_W),
        "age": np.clip(rng.normal(38, 12, n), 18, 80).astype(int),
        "gender": rng.choice(["F", "M", "X"], n, p=[0.52, 0.46, 0.02]),
        "acquisition_channel": rng.choice(["organic", "paid_search", "social", "referral", "email"], n,
                                          p=[0.32, 0.25, 0.2, 0.13, 0.1]),
        "newsletter": rng.random(n) < 0.35 + 0.1 * (loyalty > 0),
    })

    # ---------------- orders ----------------
    active_days = np.maximum(churn_idx - signup_idx, 1)
    n_orders = rng.poisson(rate * active_days) + 1
    cust = np.repeat(np.arange(n), n_orders)
    cw = np.concatenate([[0], np.cumsum(_daily_weights(days))])
    lo, hi = cw[signup_idx[cust]], cw[churn_idx[cust] + 1]
    day_idx = np.clip(np.searchsorted(cw, lo + rng.random(len(cust)) * (hi - lo)) - 1, 0, n_days - 1)
    m = len(cust)
    ch = np.where(rng.random(m) < 0.75, channel_pref[cust], rng.choice(CHANNELS, m))
    orders = pd.DataFrame({
        "customer_id": cust + 1,
        "order_ts": days[day_idx] + pd.to_timedelta(rng.integers(0, 86_400, m), unit="s"),
        "channel": ch,
        "n_items": rng.integers(1, 6, m),
        "discount_pct": np.where(rng.random(m) < 0.3, rng.choice([5, 10, 15, 20, 30], m), 0),
        "is_returned": rng.random(m) < 0.06,
        "_basket": basket[cust],
    }).sort_values("order_ts", kind="stable").reset_index(drop=True)
    orders.insert(0, "order_id", np.arange(1, m + 1))

    # ---------------- order items ----------------
    oi_order = np.repeat(orders["order_id"].to_numpy(), orders["n_items"].to_numpy())
    pop = products["popularity"].to_numpy() / products["popularity"].sum()
    prod = rng.choice(cfg.n_products, len(oi_order), p=pop)
    qty = rng.choice([1, 1, 1, 2, 2, 3], len(oi_order))
    bk = np.repeat(orders["_basket"].to_numpy(), orders["n_items"].to_numpy())
    disc = np.repeat(orders["discount_pct"].to_numpy(), orders["n_items"].to_numpy())
    price = products["unit_price"].to_numpy()[prod] * bk * (1 - disc / 100)
    items = pd.DataFrame({"order_id": oi_order, "product_id": prod + 1, "quantity": qty,
                          "unit_price": np.round(price, 2)})
    items["line_total"] = np.round(items["quantity"] * items["unit_price"], 2)

    # inject suspicious orders (for anomaly detection evaluation)
    k = max(int(m * cfg.anomaly_rate), 5)
    bad = rng.choice(orders["order_id"].to_numpy(), k, replace=False)
    mask = items["order_id"].isin(bad)
    items.loc[mask, "quantity"] *= rng.integers(15, 60, mask.sum())
    items["line_total"] = np.round(items["quantity"] * items["unit_price"], 2)
    orders["is_injected_anomaly"] = orders["order_id"].isin(bad)

    orders = orders.drop(columns="_basket")
    log.info("generated customers=%s orders=%s items=%s", f"{n:,}", f"{m:,}", f"{len(items):,}")
    return {"customers": customers, "products": products.drop(columns="popularity"),
            "orders": orders, "order_items": items}


def write_raw(cfg: Config, tables: dict[str, pd.DataFrame]) -> None:
    cfg.raw_dir.mkdir(parents=True, exist_ok=True)
    # A newly generated bundle must not inherit provenance from an older external import.
    manifest = cfg.raw_dir / "source_manifest.json"
    if manifest.exists():
        manifest.unlink()
    # Remove stale chunks from a previous, larger export before writing the new bundle.
    for stale_part in cfg.raw_dir.glob("order_items_part*.csv"):
        stale_part.unlink()
    for name, df in tables.items():
        if name == "order_items":   # largest table -> chunked CSV, mimicking raw landing files
            bounds = np.linspace(0, len(df), 9).astype(int)
            for i in range(8):
                df.iloc[bounds[i]:bounds[i + 1]].to_csv(cfg.raw_dir / f"order_items_part{i:02d}.csv", index=False)
        else:
            df.to_csv(cfg.raw_dir / f"{name}.csv", index=False)
