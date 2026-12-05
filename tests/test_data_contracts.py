from pathlib import Path

import pandas as pd
import pytest

from mokooli.data_contracts import validate_raw_headers


def _write_bundle(raw: Path):
    raw.mkdir(parents=True)
    pd.DataFrame(columns=[
        "customer_id", "country", "age", "acquisition_channel", "newsletter"
    ]).to_csv(raw / "customers.csv", index=False)
    pd.DataFrame(columns=["product_id", "category", "unit_price"]).to_csv(
        raw / "products.csv", index=False
    )
    # Real merchant orders need no synthetic anomaly label.
    pd.DataFrame(columns=[
        "order_id", "customer_id", "order_ts", "channel", "discount_pct", "is_returned"
    ]).to_csv(raw / "orders.csv", index=False)
    pd.DataFrame(columns=[
        "order_id", "product_id", "quantity", "unit_price", "line_total"
    ]).to_csv(raw / "order_items_part00.csv", index=False)


def test_accepts_canonical_real_retail_csv_headers(tmp_path):
    raw = tmp_path / "raw"
    _write_bundle(raw)
    result = validate_raw_headers(raw)
    assert "orders.csv" in result["files_checked"]


def test_rejects_missing_required_columns(tmp_path):
    raw = tmp_path / "raw"
    _write_bundle(raw)
    pd.DataFrame(columns=["order_id", "customer_id"]).to_csv(raw / "orders.csv", index=False)
    with pytest.raises(ValueError, match="schema contract failed"):
        validate_raw_headers(raw)


def test_rejects_duplicate_column_names(tmp_path):
    raw = tmp_path / "raw"
    _write_bundle(raw)
    (raw / "products.csv").write_text("product_id,category,category,unit_price\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate column names"):
        validate_raw_headers(raw)
