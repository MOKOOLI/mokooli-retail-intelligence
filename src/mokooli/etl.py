"""ETL layer: raw CSV landing zone -> validated, partitioned Parquet data lake (DuckDB)."""
from __future__ import annotations

import logging
import shutil

import duckdb

from .config import Config

log = logging.getLogger(__name__)


def connect(cfg: Config) -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("PRAGMA threads=4")
    lake = cfg.lake_dir.as_posix()
    con.execute(f"CREATE OR REPLACE VIEW customers AS SELECT * FROM read_parquet('{lake}/customers.parquet')")
    con.execute(f"CREATE OR REPLACE VIEW products  AS SELECT * FROM read_parquet('{lake}/products.parquet')")
    con.execute(f"CREATE OR REPLACE VIEW fact_orders AS SELECT * FROM read_parquet('{lake}/fact_orders/*/*/*.parquet', hive_partitioning=true)")
    con.execute(f"CREATE OR REPLACE VIEW fact_items  AS SELECT * FROM read_parquet('{lake}/fact_items/*/*.parquet', hive_partitioning=true)")
    return con


def run(cfg: Config) -> dict:
    raw, lake = cfg.raw_dir.as_posix(), cfg.lake_dir
    if lake.exists():
        shutil.rmtree(lake)
    lake.mkdir(parents=True)
    con = duckdb.connect()
    con.execute("PRAGMA threads=4")

    con.execute(f"CREATE TABLE customers AS SELECT * FROM read_csv_auto('{raw}/customers.csv')")
    con.execute(f"CREATE TABLE products  AS SELECT * FROM read_csv_auto('{raw}/products.csv')")
    con.execute(f"CREATE TABLE orders    AS SELECT * FROM read_csv_auto('{raw}/orders.csv')")
    con.execute(f"CREATE TABLE items     AS SELECT * FROM read_csv_auto('{raw}/order_items_part*.csv')")

    # ---- data-quality gates ----
    checks = {
        "duplicate_order_ids": "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders",
        "orphan_items": "SELECT COUNT(*) FROM items i ANTI JOIN orders o USING(order_id)",
        "orphan_orders": "SELECT COUNT(*) FROM orders o ANTI JOIN customers c USING(customer_id)",
        "negative_prices": "SELECT COUNT(*) FROM items WHERE unit_price < 0 OR quantity <= 0",
        "null_timestamps": "SELECT COUNT(*) FROM orders WHERE order_ts IS NULL",
    }
    dq = {k: con.execute(q).fetchone()[0] for k, q in checks.items()}
    failed = {k: v for k, v in dq.items() if v}
    if failed:
        raise ValueError(f"Data-quality checks failed: {failed}")

    # ---- enriched fact table ----
    con.execute("""
        CREATE TABLE fact_orders AS
        SELECT o.order_id, o.customer_id, o.order_ts, CAST(o.order_ts AS DATE) AS order_date,
               o.channel, o.discount_pct, o.is_returned, o.is_injected_anomaly,
               c.country,
               SUM(i.line_total)            AS order_value,
               SUM(i.quantity)              AS units,
               COUNT(*)                     AS n_lines,
               COUNT(DISTINCT p.category)   AS n_categories,
               YEAR(o.order_ts)  AS year, MONTH(o.order_ts) AS month
        FROM orders o
        JOIN items i USING(order_id)
        JOIN products p USING(product_id)
        JOIN customers c USING(customer_id)
        GROUP BY ALL
    """)
    con.execute("""CREATE TABLE fact_items AS
        SELECT i.*, p.category, YEAR(o.order_ts) AS year
        FROM items i JOIN products p USING(product_id) JOIN orders o USING(order_id)""")

    con.execute(f"COPY customers TO '{lake / 'customers.parquet'}' (FORMAT PARQUET, COMPRESSION ZSTD)")
    con.execute(f"COPY products  TO '{lake / 'products.parquet'}'  (FORMAT PARQUET, COMPRESSION ZSTD)")
    con.execute(f"COPY fact_orders TO '{lake / 'fact_orders'}' (FORMAT PARQUET, PARTITION_BY (year, month), COMPRESSION ZSTD)")
    con.execute(f"COPY fact_items  TO '{lake / 'fact_items'}'  (FORMAT PARQUET, PARTITION_BY (year), COMPRESSION ZSTD)")

    stats = {
        "rows_customers": con.execute("SELECT COUNT(*) FROM customers").fetchone()[0],
        "rows_orders": con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0],
        "rows_items": con.execute("SELECT COUNT(*) FROM fact_items").fetchone()[0],
        "data_quality": dq,
    }
    raw_mb = sum(p.stat().st_size for p in cfg.raw_dir.glob("*.csv")) / 1e6
    lake_mb = sum(p.stat().st_size for p in lake.rglob("*.parquet")) / 1e6
    stats.update(raw_csv_mb=round(raw_mb, 1), lake_parquet_mb=round(lake_mb, 1),
                 compression_ratio=round(raw_mb / lake_mb, 1))
    log.info("ETL done: %s", stats)
    return stats
