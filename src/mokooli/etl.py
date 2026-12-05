"""Safe ETL: validated raw CSVs -> staged, rollback-safe partitioned Parquet lake.

A failed ETL run never deletes or partially overwrites the last successful lake.
"""
from __future__ import annotations

import logging
import os
import shutil
import tempfile
import uuid
from pathlib import Path

import duckdb

from .config import Config
from .data_contracts import validate_raw_headers

log = logging.getLogger(__name__)


def _sql_path(path: Path) -> str:
    """Quote a filesystem path as a DuckDB SQL string literal."""
    return "'" + path.as_posix().replace("'", "''") + "'"


def _required_raw_files(raw: Path) -> list[Path]:
    required = [raw / "customers.csv", raw / "products.csv", raw / "orders.csv"]
    missing = [path.name for path in required if not path.is_file()]
    item_parts = sorted(raw.glob("order_items_part*.csv"))
    if not item_parts:
        missing.append("order_items_part*.csv")
    if missing:
        raise FileNotFoundError(f"Raw data is incomplete in {raw}: missing {', '.join(missing)}")
    validate_raw_headers(raw, item_parts)
    return required + item_parts


def _recover_previous_lake(lake: Path) -> None:
    """Recover the last complete lake if a process stopped during directory swap."""
    backups = sorted(
        lake.parent.glob(f".{lake.name}.backup-*"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not lake.exists() and backups:
        os.replace(backups.pop(0), lake)
        log.warning("Recovered previous Parquet lake from backup")
    # Once a valid lake is present, older backup generations are safe to remove.
    if lake.exists():
        for backup_path in backups:
            shutil.rmtree(backup_path, ignore_errors=True)


def connect(cfg: Config) -> duckdb.DuckDBPyConnection:
    """Open read-only analytical views over the last successfully published lake."""
    lake = cfg.lake_dir
    expected = [
        lake / "customers.parquet",
        lake / "products.parquet",
        lake / "fact_orders",
        lake / "fact_items",
    ]
    missing = [str(path) for path in expected if not path.exists()]
    if missing:
        raise FileNotFoundError(
            "The Parquet lake is not ready. Run the ETL first; missing: " + ", ".join(missing)
        )

    con = duckdb.connect()
    con.execute("PRAGMA threads=4")
    con.execute(f"CREATE OR REPLACE VIEW customers AS SELECT * FROM read_parquet({_sql_path(lake / 'customers.parquet')})")
    con.execute(f"CREATE OR REPLACE VIEW products AS SELECT * FROM read_parquet({_sql_path(lake / 'products.parquet')})")
    con.execute(
        f"CREATE OR REPLACE VIEW fact_orders AS SELECT * FROM "
        f"read_parquet({_sql_path(lake / 'fact_orders' / '*' / '*' / '*.parquet')}, hive_partitioning=true)"
    )
    con.execute(
        f"CREATE OR REPLACE VIEW fact_items AS SELECT * FROM "
        f"read_parquet({_sql_path(lake / 'fact_items' / '*' / '*.parquet')}, hive_partitioning=true)"
    )
    return con


def run(cfg: Config) -> dict:
    """Build the lake in staging; publish only after all quality gates and writes succeed."""
    raw, lake = cfg.raw_dir, cfg.lake_dir
    lake.parent.mkdir(parents=True, exist_ok=True)
    _recover_previous_lake(lake)
    _required_raw_files(raw)
    staging = Path(tempfile.mkdtemp(prefix=f".{lake.name}.staging-", dir=lake.parent))
    backup = lake.parent / f".{lake.name}.backup-{uuid.uuid4().hex}"
    con = None
    try:
        con = duckdb.connect()
        con.execute("PRAGMA threads=4")
        con.execute(f"CREATE TABLE customers AS SELECT * FROM read_csv_auto({_sql_path(raw / 'customers.csv')})")
        customer_columns = {row[1] for row in con.execute("PRAGMA table_info('customers')").fetchall()}
        for column, sql_type, default_sql in (
            ("age", "DOUBLE", "NULL"),
            ("acquisition_channel", "VARCHAR", "'unknown'"),
            ("newsletter", "BOOLEAN", "FALSE"),
        ):
            if column not in customer_columns:
                con.execute(f"ALTER TABLE customers ADD COLUMN {column} {sql_type} DEFAULT {default_sql}")
        con.execute("ALTER TABLE customers ALTER COLUMN age TYPE DOUBLE USING TRY_CAST(age AS DOUBLE)")
        con.execute("ALTER TABLE customers ALTER COLUMN newsletter TYPE BOOLEAN USING TRY_CAST(newsletter AS BOOLEAN)")
        con.execute(f"CREATE TABLE products AS SELECT * FROM read_csv_auto({_sql_path(raw / 'products.csv')})")
        product_columns = {row[1] for row in con.execute("PRAGMA table_info('products')").fetchall()}
        # Cost and inventory are optional for external feeds. Missing values stay NULL:
        # never fabricate margins or stock positions for a real retailer.
        for column, sql_type in (("unit_cost", "DOUBLE"), ("stock_on_hand", "BIGINT"),
                                 ("reorder_point", "BIGINT")):
            if column not in product_columns:
                con.execute(f"ALTER TABLE products ADD COLUMN {column} {sql_type}")
        con.execute("ALTER TABLE products ALTER COLUMN unit_cost TYPE DOUBLE USING TRY_CAST(unit_cost AS DOUBLE)")
        con.execute("ALTER TABLE products ALTER COLUMN stock_on_hand TYPE BIGINT USING TRY_CAST(stock_on_hand AS BIGINT)")
        con.execute("ALTER TABLE products ALTER COLUMN reorder_point TYPE BIGINT USING TRY_CAST(reorder_point AS BIGINT)")
        con.execute(f"CREATE TABLE orders AS SELECT * FROM read_csv_auto({_sql_path(raw / 'orders.csv')})")
        order_columns = {row[1] for row in con.execute("PRAGMA table_info('orders')").fetchall()}
        if "is_injected_anomaly" not in order_columns:
            # External retailer exports have no synthetic benchmark label.
            con.execute("ALTER TABLE orders ADD COLUMN is_injected_anomaly BOOLEAN DEFAULT FALSE")
        if "is_cancelled" not in order_columns:
            con.execute("ALTER TABLE orders ADD COLUMN is_cancelled BOOLEAN DEFAULT FALSE")
        con.execute(
            f"CREATE TABLE items AS SELECT * FROM read_csv_auto({_sql_path(raw / 'order_items_part*.csv')})"
        )

        # Data-quality gates run before any published data is touched.
        checks = {
            "empty_customers": "SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END FROM customers",
            "empty_products": "SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END FROM products",
            "empty_orders": "SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END FROM orders",
            "empty_items": "SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END FROM items",
            "null_customer_ids": "SELECT COUNT(*) FROM customers WHERE customer_id IS NULL",
            "null_product_ids": "SELECT COUNT(*) FROM products WHERE product_id IS NULL",
            "null_product_categories": "SELECT COUNT(*) FROM products WHERE category IS NULL",
            "invalid_product_prices": "SELECT COUNT(*) FROM products WHERE unit_price IS NULL OR unit_price < 0",
            "invalid_unit_costs": "SELECT COUNT(*) FROM products WHERE unit_cost IS NOT NULL AND unit_cost < 0",
            "invalid_inventory_values": "SELECT COUNT(*) FROM products WHERE (stock_on_hand IS NOT NULL AND stock_on_hand < 0) OR (reorder_point IS NOT NULL AND reorder_point < 0)",
            "null_customer_attributes": "SELECT COUNT(*) FROM customers WHERE country IS NULL",
            "null_order_ids": "SELECT COUNT(*) FROM orders WHERE order_id IS NULL",
            "null_order_customer_ids": "SELECT COUNT(*) FROM orders WHERE customer_id IS NULL",
            "null_item_keys": "SELECT COUNT(*) FROM items WHERE order_id IS NULL OR product_id IS NULL",
            "null_item_amounts": "SELECT COUNT(*) FROM items WHERE quantity IS NULL OR unit_price IS NULL OR line_total IS NULL",
            "null_discount_pct": "SELECT COUNT(*) FROM orders WHERE discount_pct IS NULL",
            "null_order_channels": "SELECT COUNT(*) FROM orders WHERE channel IS NULL",
            "null_order_flags": "SELECT COUNT(*) FROM orders WHERE is_returned IS NULL OR is_injected_anomaly IS NULL OR is_cancelled IS NULL",
            "duplicate_customer_ids": "SELECT COUNT(*) - COUNT(DISTINCT customer_id) FROM customers",
            "duplicate_product_ids": "SELECT COUNT(*) - COUNT(DISTINCT product_id) FROM products",
            "duplicate_order_ids": "SELECT COUNT(*) - COUNT(DISTINCT order_id) FROM orders",
            "orphan_items": "SELECT COUNT(*) FROM items i ANTI JOIN orders o USING(order_id)",
            "orphan_orders": "SELECT COUNT(*) FROM orders o ANTI JOIN customers c USING(customer_id)",
            "orders_without_items": "SELECT COUNT(*) FROM orders o ANTI JOIN items i USING(order_id)",
            "orphan_products": "SELECT COUNT(*) FROM items i ANTI JOIN products p USING(product_id)",
            "invalid_item_values": "SELECT COUNT(*) FROM items WHERE unit_price IS NULL OR quantity IS NULL OR line_total IS NULL OR unit_price < 0 OR quantity <= 0 OR line_total < 0",
            "inconsistent_line_totals": "SELECT COUNT(*) FROM items WHERE ABS(line_total - quantity * unit_price) > 0.02",
            "invalid_discounts": "SELECT COUNT(*) FROM orders WHERE discount_pct < 0 OR discount_pct > 100",
            "null_timestamps": "SELECT COUNT(*) FROM orders WHERE order_ts IS NULL",
        }
        dq = {name: int(con.execute(query).fetchone()[0]) for name, query in checks.items()}
        failed = {name: value for name, value in dq.items() if value}
        if failed:
            raise ValueError(f"Data-quality checks failed; previous lake preserved: {failed}")

        con.execute("""
            CREATE TABLE fact_orders AS
            SELECT o.order_id, o.customer_id, o.order_ts, CAST(o.order_ts AS DATE) AS order_date,
                   o.channel, o.discount_pct, o.is_returned, o.is_injected_anomaly, o.is_cancelled,
                   c.country,
                   SUM(i.line_total) AS order_value,
                   SUM(i.line_total) FILTER (WHERE p.unit_cost IS NOT NULL) AS costed_revenue,
                   SUM(i.quantity * p.unit_cost) AS cost_of_goods_sold,
                   SUM(i.quantity * (i.unit_price - p.unit_cost)) AS gross_profit,
                   SUM(i.quantity) AS units,
                   COUNT(*) AS n_lines,
                   COUNT(DISTINCT p.category) AS n_categories,
                   YEAR(o.order_ts) AS year, MONTH(o.order_ts) AS month
            FROM orders o
            JOIN items i USING(order_id)
            JOIN products p USING(product_id)
            JOIN customers c USING(customer_id)
            GROUP BY ALL
        """)
        con.execute("""
            CREATE TABLE fact_items AS
            SELECT i.*, p.category, p.unit_cost,
                   i.quantity * p.unit_cost AS line_cost,
                   i.line_total - (i.quantity * p.unit_cost) AS line_gross_profit,
                   o.is_injected_anomaly, o.is_cancelled, o.is_returned, YEAR(o.order_ts) AS year
            FROM items i
            JOIN products p USING(product_id)
            JOIN orders o USING(order_id)
        """)

        con.execute(
            f"COPY customers TO {_sql_path(staging / 'customers.parquet')} "
            "(FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        con.execute(
            f"COPY products TO {_sql_path(staging / 'products.parquet')} "
            "(FORMAT PARQUET, COMPRESSION ZSTD)"
        )
        con.execute(
            f"COPY fact_orders TO {_sql_path(staging / 'fact_orders')} "
            "(FORMAT PARQUET, PARTITION_BY (year, month), COMPRESSION ZSTD)"
        )
        con.execute(
            f"COPY fact_items TO {_sql_path(staging / 'fact_items')} "
            "(FORMAT PARQUET, PARTITION_BY (year), COMPRESSION ZSTD)"
        )

        stats = {
            "rows_customers": int(con.execute("SELECT COUNT(*) FROM customers").fetchone()[0]),
            "rows_orders": int(con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]),
            "rows_items": int(con.execute("SELECT COUNT(*) FROM fact_items").fetchone()[0]),
            "data_quality": dq,
        }
        raw_mb = sum(path.stat().st_size for path in raw.glob("*.csv")) / 1e6
        lake_mb = sum(path.stat().st_size for path in staging.rglob("*.parquet")) / 1e6
        stats.update(
            raw_csv_mb=round(raw_mb, 1),
            lake_parquet_mb=round(lake_mb, 1),
            compression_ratio=round(raw_mb / lake_mb, 1) if lake_mb else None,
        )

        con.close()
        con = None

        # Swap only after every read, gate, transform and Parquet write succeeded.
        if lake.exists():
            os.replace(lake, backup)
        try:
            os.replace(staging, lake)
        except Exception:
            if backup.exists() and not lake.exists():
                os.replace(backup, lake)
            raise
        if backup.exists():
            shutil.rmtree(backup, ignore_errors=True)
        log.info("ETL published successfully: %s", stats)
        return stats
    finally:
        if con is not None:
            con.close()
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        # A backup is retained only if rollback itself could not restore the lake.
        if backup.exists() and lake.exists():
            shutil.rmtree(backup, ignore_errors=True)
