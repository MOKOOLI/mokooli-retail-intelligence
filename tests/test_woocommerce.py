from mokooli.config import Config
from mokooli.etl import connect, run
from mokooli.sources.woocommerce import _customer_key, import_woocommerce


def _page_factory():
    payloads = {
        "customers": [{
            "id": 10, "date_created": "2024-01-01T00:00:00",
            "billing": {"country": "DE", "email": "private@example.test"},
        }],
        "products": [{
            "id": 20, "price": "25.00", "regular_price": "25.00",
            "categories": [{"name": "Books"}], "manage_stock": True,
            "stock_quantity": 3, "low_stock_amount": 5,
            "meta_data": [{"key": "_unit_cost", "value": "9.50"}],
        }],
        "orders": [{
            "id": 30, "customer_id": 10,
            "date_created": "2024-02-01T12:00:00+01:00",
            "date_created_gmt": "2024-02-01T11:00:00",
            "status": "completed", "total": "20.00", "subtotal": "25.00",
            "discount_total": "5.00", "refunds": [],
            "billing": {"country": "DE", "email": "private@example.test"},
            "line_items": [{"product_id": 20, "quantity": 2, "total": "20.00"}],
        }],
    }

    def fetch(resource, page):
        return payloads[resource] if page == 1 else [], {"X-WP-TotalPages": "1"}

    return fetch


def test_customer_identifiers_are_stable_and_salted():
    assert _customer_key("customer", "123", "a" * 32) == _customer_key("customer", "123", "a" * 32)
    assert _customer_key("customer", "123", "a" * 32) != _customer_key("customer", "123", "b" * 32)


def test_woocommerce_import_pseudonymizes_and_runs_canonical_etl(tmp_path):
    cfg = Config(
        data_dir=tmp_path, raw_dir=tmp_path / "raw", lake_dir=tmp_path / "lake",
        reports_dir=tmp_path / "reports", figures_dir=tmp_path / "reports" / "figures",
        models_dir=tmp_path / "models",
    )
    manifest = import_woocommerce(
        cfg, "https://shop.example.test", "ck_read", "cs_secret", "s" * 40,
        currency="EUR", cost_meta_key="_unit_cost", page_fetcher=_page_factory(),
    )
    assert manifest["counts"] == {"customers": 1, "products": 1, "orders": 1, "order_items": 1}
    assert (cfg.raw_dir / "source_manifest.json").is_file()
    for csv_path in cfg.raw_dir.glob("*.csv"):
        assert "private@example.test" not in csv_path.read_text(encoding="utf-8")
    stats = run(cfg)
    assert stats["rows_orders"] == 1
    con = connect(cfg)
    try:
        order = con.execute(
            "SELECT costed_revenue, cost_of_goods_sold, gross_profit FROM fact_orders"
        ).fetchone()
        assert order == (20.0, 19.0, 1.0)
        customer = con.execute("SELECT age, acquisition_channel, newsletter FROM customers").fetchone()
        assert customer[0] is None
        assert customer[1:] == ("unknown", False)
    finally:
        con.close()


def test_woocommerce_refuses_non_eur_and_weak_salt(tmp_path):
    cfg = Config(data_dir=tmp_path, raw_dir=tmp_path / "raw")
    import pytest
    with pytest.raises(ValueError, match="only accepts EUR"):
        import_woocommerce(cfg, "https://shop.example.test", "key", "secret", "x" * 40, currency="USD")
    with pytest.raises(ValueError, match="at least 32"):
        import_woocommerce(cfg, "https://shop.example.test", "key", "secret", "short", currency="EUR")


def test_woocommerce_requires_https(tmp_path):
    cfg = Config(data_dir=tmp_path, raw_dir=tmp_path / "raw")
    import pytest
    with pytest.raises(ValueError, match="HTTPS"):
        import_woocommerce(cfg, "http://shop.example.test", "key", "secret", "x" * 40, currency="EUR")
