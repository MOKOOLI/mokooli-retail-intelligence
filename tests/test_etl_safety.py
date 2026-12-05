from pathlib import Path

import pandas as pd
import pytest

from mokooli.config import Config
from mokooli.etl import connect, run


def _raw_fixture(
    root: Path, duplicate_order_ids: bool = False, include_synthetic_label: bool = True,
    include_commercial_fields: bool = False,
) -> Config:
    raw = root / "raw"
    raw.mkdir(parents=True)
    pd.DataFrame({
        "customer_id": [1],
        "signup_date": ["2024-01-01"],
        "country": ["Germany"],
        "age": [35],
        "gender": ["F"],
        "acquisition_channel": ["organic"],
        "newsletter": [True],
    }).to_csv(raw / "customers.csv", index=False)
    product_data = {"product_id": [1], "category": ["Books"], "unit_price": [10.0]}
    if include_commercial_fields:
        product_data.update({"unit_cost": [4.0], "stock_on_hand": [3], "reorder_point": [5]})
    pd.DataFrame(product_data).to_csv(raw / "products.csv", index=False)
    order_ids = [1, 1] if duplicate_order_ids else [1]
    order_data = {
        "order_id": order_ids,
        "customer_id": [1] * len(order_ids),
        "order_ts": ["2024-01-02 10:00:00"] * len(order_ids),
        "channel": ["web"] * len(order_ids),
        "discount_pct": [0] * len(order_ids),
        "is_returned": [False] * len(order_ids),
        "n_items": [1] * len(order_ids),
    }
    if include_synthetic_label:
        order_data["is_injected_anomaly"] = [False] * len(order_ids)
    pd.DataFrame(order_data).to_csv(raw / "orders.csv", index=False)
    pd.DataFrame({
        "order_id": [1],
        "product_id": [1],
        "quantity": [1],
        "unit_price": [10.0],
        "line_total": [10.0],
    }).to_csv(raw / "order_items_part00.csv", index=False)
    return Config(
        n_customers=1,
        n_products=1,
        data_dir=root,
        raw_dir=raw,
        lake_dir=root / "lake",
        reports_dir=root / "reports",
        figures_dir=root / "reports" / "figures",
        models_dir=root / "models",
    )


def test_missing_raw_input_does_not_touch_existing_lake(tmp_path):
    cfg = Config(
        data_dir=tmp_path,
        raw_dir=tmp_path / "raw",
        lake_dir=tmp_path / "lake",
        reports_dir=tmp_path / "reports",
        figures_dir=tmp_path / "reports" / "figures",
        models_dir=tmp_path / "models",
    )
    cfg.lake_dir.mkdir()
    marker = cfg.lake_dir / "keep-me.txt"
    marker.write_text("last good data")
    with pytest.raises(FileNotFoundError, match="Raw data is incomplete"):
        run(cfg)
    assert marker.read_text() == "last good data"


def test_data_quality_failure_preserves_previous_lake(tmp_path):
    cfg = _raw_fixture(tmp_path, duplicate_order_ids=True)
    cfg.lake_dir.mkdir()
    marker = cfg.lake_dir / "keep-me.txt"
    marker.write_text("last good data")
    with pytest.raises(ValueError, match="duplicate_order_ids"):
        run(cfg)
    assert marker.read_text() == "last good data"
    assert not list(tmp_path.glob(".lake.staging-*"))


def test_connect_fails_with_actionable_message_when_lake_missing(tmp_path):
    cfg = Config(
        data_dir=tmp_path,
        raw_dir=tmp_path / "raw",
        lake_dir=tmp_path / "lake",
        reports_dir=tmp_path / "reports",
        figures_dir=tmp_path / "reports" / "figures",
        models_dir=tmp_path / "models",
    )
    with pytest.raises(FileNotFoundError, match="Run the ETL first"):
        connect(cfg)


def test_successful_etl_publishes_queryable_partitioned_lake(tmp_path):
    cfg = _raw_fixture(tmp_path)
    stats = run(cfg)
    assert stats["rows_customers"] == 1
    assert stats["rows_orders"] == 1
    assert stats["rows_items"] == 1
    assert all(value == 0 for value in stats["data_quality"].values())

    con = connect(cfg)
    try:
        assert con.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0] == 1
        assert con.execute("SELECT SUM(order_value) FROM fact_orders").fetchone()[0] == 10.0
        assert con.execute("SELECT COUNT(*) FROM fact_items").fetchone()[0] == 1
    finally:
        con.close()


def test_etl_recovers_backup_after_interrupted_directory_swap(tmp_path):
    lake = tmp_path / "lake"
    backup = tmp_path / ".lake.backup-crash-recovery"
    backup.mkdir()
    marker = backup / "keep-me.txt"
    marker.write_text("last successful generation")
    cfg = Config(
        data_dir=tmp_path,
        raw_dir=tmp_path / "raw",
        lake_dir=lake,
        reports_dir=tmp_path / "reports",
        figures_dir=tmp_path / "reports" / "figures",
        models_dir=tmp_path / "models",
    )

    with pytest.raises(FileNotFoundError, match="Raw data is incomplete"):
        run(cfg)

    assert (lake / "keep-me.txt").read_text() == "last successful generation"
    assert not backup.exists()


def test_real_retail_import_without_synthetic_label_defaults_to_false(tmp_path):
    cfg = _raw_fixture(tmp_path, include_synthetic_label=False)
    run(cfg)
    con = connect(cfg)
    try:
        assert con.execute(
            "SELECT COUNT(*) FROM fact_orders WHERE is_injected_anomaly"
        ).fetchone()[0] == 0
    finally:
        con.close()



def test_optional_cost_and_inventory_are_not_fabricated_for_real_imports(tmp_path):
    cfg = _raw_fixture(tmp_path)
    run(cfg)
    con = connect(cfg)
    try:
        row = con.execute(
            "SELECT costed_revenue, cost_of_goods_sold, gross_profit FROM fact_orders"
        ).fetchone()
        assert row == (None, None, None)
        inventory = con.execute(
            "SELECT tracked_skus, inventory_data_coverage_pct FROM ("
            "SELECT COUNT(*) FILTER (WHERE stock_on_hand IS NOT NULL AND reorder_point IS NOT NULL) AS tracked_skus, "
            "100.0 * COUNT(*) FILTER (WHERE stock_on_hand IS NOT NULL AND reorder_point IS NOT NULL) / COUNT(*) "
            "AS inventory_data_coverage_pct FROM products)"
        ).fetchone()
        assert inventory == (0, 0.0)
    finally:
        con.close()


def test_cost_and_inventory_fields_enable_commercial_facts(tmp_path):
    cfg = _raw_fixture(tmp_path, include_commercial_fields=True)
    run(cfg)
    con = connect(cfg)
    try:
        row = con.execute(
            "SELECT costed_revenue, cost_of_goods_sold, gross_profit FROM fact_orders"
        ).fetchone()
        assert row == (10.0, 4.0, 6.0)
        product = con.execute(
            "SELECT stock_on_hand, reorder_point FROM products"
        ).fetchone()
        assert product == (3, 5)
    finally:
        con.close()
