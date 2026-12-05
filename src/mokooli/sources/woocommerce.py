"""Read-only WooCommerce importer with privacy-preserving customer identifiers."""
from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import logging
import os
import shutil
import tempfile
import time
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

import pandas as pd

from ..config import Config
from ..data_generator import write_raw

log = logging.getLogger(__name__)
PAGE_SIZE = 100
MAX_RETRIES = 5


def _decimal(value, default: Decimal = Decimal("0")) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, "") else default))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("WooCommerce returned a non-numeric financial value") from exc


def _utc_timestamp(value: str, assume_utc: bool = False) -> str:
    if not value:
        raise ValueError("WooCommerce order is missing its creation timestamp")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        if not assume_utc:
            raise ValueError("WooCommerce local timestamp must include a timezone offset")
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def _customer_key(kind: str, raw_id: str, salt: str) -> int:
    digest = hmac.new(salt.encode("utf-8"), f"{kind}:{raw_id}".encode("utf-8"), hashlib.sha256).hexdigest()
    return int(digest[:15], 16)


def _request_page(base_url: str, resource: str, page: int, key: str, secret: str):
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("WooCommerce URL must use HTTPS")
    token = base64.b64encode(f"{key}:{secret}".encode("utf-8")).decode("ascii")
    params = {"per_page": PAGE_SIZE, "page": page}
    if resource == "orders":
        params["status"] = "any"
    url = f"{base_url.rstrip('/')}/wp-json/wc/v3/{resource}?{urlencode(params)}"
    request = Request(url, headers={
        "Authorization": f"Basic {token}",
        "Accept": "application/json",
        "User-Agent": "MOKOOLI-Retail-Intelligence/1.0",
    })
    for attempt in range(MAX_RETRIES):
        try:
            with urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
                headers = dict(response.headers.items())
                if not isinstance(payload, list):
                    raise ValueError(f"WooCommerce {resource} endpoint returned an unexpected response")
                return payload, headers
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == MAX_RETRIES - 1:
                raise RuntimeError(
                    f"WooCommerce API request failed for {resource} (HTTP {exc.code}); "
                    "verify read permissions and credentials"
                ) from None
            retry_after = exc.headers.get("Retry-After")
            delay = min(float(retry_after), 30.0) if retry_after and retry_after.isdigit() else min(2 ** attempt, 16)
            time.sleep(delay)
        except URLError:
            if attempt == MAX_RETRIES - 1:
                raise RuntimeError(f"WooCommerce API connection failed for {resource}") from None
            time.sleep(min(2 ** attempt, 16))
    raise RuntimeError(f"WooCommerce API request exhausted retries for {resource}")


def _fetch_all(fetch_page, resource: str) -> list[dict]:
    rows: list[dict] = []
    for page in range(1, 100_001):
        batch, headers = fetch_page(resource, page)
        rows.extend(batch)
        try:
            total_pages = int(headers.get("X-WP-TotalPages", headers.get("x-wp-totalpages", "1")))
        except (TypeError, ValueError):
            total_pages = 1
        if not batch or page >= total_pages or len(batch) < PAGE_SIZE:
            break
    else:
        raise RuntimeError(f"WooCommerce {resource} pagination exceeded the safety limit")
    return rows


def _meta_value(product: dict, key: str | None):
    if not key:
        return None
    for item in product.get("meta_data", []):
        if item.get("key") == key:
            return item.get("value")
    return None


def _customer_row(customer_id: int, country: str | None, created: str | None = None) -> dict:
    return {
        "customer_id": customer_id,
        "signup_date": (created or "1970-01-01")[:10],
        "country": country or "Unknown",
        "age": None,
        "acquisition_channel": "unknown",
        "newsletter": False,
    }


def _product_row(product: dict, cost_meta_key: str | None) -> dict:
    categories = product.get("categories") or []
    category = categories[0].get("name") if categories else "Uncategorized"
    price = _decimal(product.get("price") or product.get("regular_price"))
    cost_raw = _meta_value(product, cost_meta_key)
    stock = product.get("stock_quantity") if product.get("manage_stock") else None
    reorder = product.get("low_stock_amount")
    return {
        "product_id": int(product["id"]),
        "category": category or "Uncategorized",
        "unit_price": float(price),
        "unit_cost": float(_decimal(cost_raw)) if cost_raw not in (None, "") else None,
        "stock_on_hand": int(stock) if stock is not None else None,
        "reorder_point": int(reorder) if reorder not in (None, "") else None,
    }


def import_woocommerce(
    cfg: Config,
    base_url: str,
    consumer_key: str,
    consumer_secret: str,
    customer_id_salt: str,
    currency: str,
    cost_meta_key: str | None = None,
    page_fetcher=None,
) -> dict:
    """Fetch WooCommerce entities and atomically publish a canonical raw CSV bundle."""
    if len(customer_id_salt) < 32:
        raise ValueError("Customer ID salt must contain at least 32 characters")
    if not currency:
        raise ValueError("Explicitly confirm the WooCommerce store currency before import")
    if currency.upper() != "EUR":
        raise ValueError("This release only accepts EUR stores; convert currency before import")
    parsed = urlparse(base_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("WooCommerce URL must use HTTPS")
    fetch_page = page_fetcher or (
        lambda resource, page: _request_page(base_url, resource, page, consumer_key, consumer_secret)
    )

    backup = cfg.raw_dir.with_name(f".{cfg.raw_dir.name}.woocommerce-backup")
    if backup.exists() and not cfg.raw_dir.exists():
        backup.rename(cfg.raw_dir)
    elif backup.exists():
        shutil.rmtree(backup)

    raw_customers = _fetch_all(fetch_page, "customers")
    raw_products = _fetch_all(fetch_page, "products")
    raw_orders = _fetch_all(fetch_page, "orders")
    if not raw_orders:
        raise ValueError("WooCommerce returned no orders; refusing to replace the current raw data bundle")

    customers: dict[int, dict] = {}
    email_to_customer: dict[str, int] = {}
    for customer in raw_customers:
        billing = customer.get("billing") or {}
        email = (billing.get("email") or "").strip().lower()
        key = (
            _customer_key("email", email, customer_id_salt)
            if email else _customer_key("customer", str(customer["id"]), customer_id_salt)
        )
        if email:
            email_to_customer[email] = key
        customers[key] = _customer_row(key, billing.get("country"), customer.get("date_created"))

    products: dict[int, dict] = {}
    for product in raw_products:
        row = _product_row(product, cost_meta_key)
        products[row["product_id"]] = row

    orders, order_items = [], []
    for order in raw_orders:
        order_id = int(order["id"])
        source_customer_id = int(order.get("customer_id") or 0)
        billing = order.get("billing") or {}
        email = (billing.get("email") or "").strip().lower()
        if email:
            customer_id = email_to_customer.get(email) or _customer_key("email", email, customer_id_salt)
        elif source_customer_id:
            customer_id = _customer_key("customer", str(source_customer_id), customer_id_salt)
        else:
            raise ValueError(f"Guest order {order_id} has no customer ID or billing email to pseudonymize")
        customers.setdefault(
            customer_id,
            _customer_row(customer_id, billing.get("country"), order.get("date_created")),
        )

        line_items = order.get("line_items") or []
        if not line_items:
            raise ValueError(f"WooCommerce order {order_id} contains no line items")
        order_total = _decimal(order.get("total"))
        refunded_total = sum(
            (abs(_decimal(refund.get("total"))) for refund in order.get("refunds", [])),
            Decimal("0"),
        )
        status = (order.get("status") or "").lower()
        fully_refunded = status == "refunded" or (
            order_total > 0 and refunded_total >= order_total - Decimal("0.01")
        )
        subtotal = _decimal(order.get("subtotal") or order.get("total"))
        discount = _decimal(order.get("discount_total"))
        discount_pct = float(min(Decimal("100"), max(Decimal("0"), discount * 100 / subtotal))) if subtotal else 0.0
        timestamp = order.get("date_created_gmt")
        orders.append({
            "order_id": order_id,
            "customer_id": customer_id,
            "order_ts": _utc_timestamp(timestamp, assume_utc=True) if timestamp else _utc_timestamp(order.get("date_created")),
            "channel": "woocommerce",
            "n_items": len(line_items),
            "discount_pct": discount_pct,
            "is_returned": bool(fully_refunded),
            "is_cancelled": status == "cancelled",
            "is_injected_anomaly": False,
        })

        for index, line in enumerate(line_items, start=1):
            quantity = int(line.get("quantity") or 0)
            if quantity <= 0:
                raise ValueError(f"WooCommerce order {order_id} has a line with non-positive quantity")
            product_id = int(line.get("product_id") or 0)
            line_total = _decimal(line.get("total"))
            unit_price = line_total / quantity
            if product_id <= 0:
                product_id = -(order_id * 1000 + index)
            if product_id not in products:
                products[product_id] = {
                    "product_id": product_id,
                    "category": "Unmapped",
                    "unit_price": float(unit_price),
                    "unit_cost": None,
                    "stock_on_hand": None,
                    "reorder_point": None,
                }
            order_items.append({
                "order_id": order_id,
                "product_id": product_id,
                "quantity": quantity,
                "unit_price": float(unit_price),
                "line_total": float(line_total),
            })

    if not customers or not products or not order_items:
        raise ValueError("WooCommerce export is incomplete; refusing to publish an empty canonical data bundle")
    tables = {
        "customers": pd.DataFrame(customers.values()),
        "products": pd.DataFrame(products.values()),
        "orders": pd.DataFrame(orders),
        "order_items": pd.DataFrame(order_items),
    }
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    staging_root = Path(tempfile.mkdtemp(prefix=".woocommerce-import-", dir=cfg.data_dir))
    staged_raw = staging_root / "raw"
    staged_cfg = replace(cfg, raw_dir=staged_raw)
    backup = cfg.raw_dir.with_name(f".{cfg.raw_dir.name}.woocommerce-backup")
    try:
        write_raw(staged_cfg, tables)
        manifest = {
            "source": "woocommerce",
            "store_host": parsed.netloc,
            "imported_at_utc": datetime.now(timezone.utc).isoformat(),
            "currency": currency.upper(),
            "customer_id_strategy": "HMAC-SHA256 pseudonymization; raw email and names are not persisted",
            "cost_meta_key_configured": bool(cost_meta_key),
            "counts": {
                "customers": len(customers),
                "products": len(products),
                "orders": len(orders),
                "order_items": len(order_items),
            },
        }
        (staged_raw / "source_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        if backup.exists():
            shutil.rmtree(backup)
        if cfg.raw_dir.exists():
            cfg.raw_dir.rename(backup)
        try:
            staged_raw.rename(cfg.raw_dir)
        except Exception:
            if backup.exists() and not cfg.raw_dir.exists():
                backup.rename(cfg.raw_dir)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        shutil.rmtree(staging_root, ignore_errors=True)

    log.info("WooCommerce import published: %s", manifest["counts"])
    return manifest


def main():
    parser = argparse.ArgumentParser(description="Import WooCommerce data into the MOKOOLI canonical raw bundle")
    parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    required = {
        "WOOCOMMERCE_URL": os.getenv("WOOCOMMERCE_URL"),
        "WOOCOMMERCE_CONSUMER_KEY": os.getenv("WOOCOMMERCE_CONSUMER_KEY"),
        "WOOCOMMERCE_CONSUMER_SECRET": os.getenv("WOOCOMMERCE_CONSUMER_SECRET"),
        "WOOCOMMERCE_CUSTOMER_ID_SALT": os.getenv("WOOCOMMERCE_CUSTOMER_ID_SALT"),
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        parser.error("Missing environment variables: " + ", ".join(missing))
    manifest = import_woocommerce(
        Config(),
        base_url=required["WOOCOMMERCE_URL"],
        consumer_key=required["WOOCOMMERCE_CONSUMER_KEY"],
        consumer_secret=required["WOOCOMMERCE_CONSUMER_SECRET"],
        customer_id_salt=required["WOOCOMMERCE_CUSTOMER_ID_SALT"],
        currency=os.getenv("WOOCOMMERCE_CURRENCY", ""),
        cost_meta_key=os.getenv("WOOCOMMERCE_COST_META_KEY"),
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
