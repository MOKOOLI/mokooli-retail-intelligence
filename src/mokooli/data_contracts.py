"""Canonical raw-data contracts for retailer CSV imports."""
from __future__ import annotations

import csv
from pathlib import Path

REQUIRED_COLUMNS = {
    "customers.csv": {
        "customer_id", "country", "age", "acquisition_channel", "newsletter",
    },
    "products.csv": {"product_id", "category", "unit_price"},
    "orders.csv": {
        "order_id", "customer_id", "order_ts", "channel",
        "discount_pct", "is_returned",
    },
    "order_items": {"order_id", "product_id", "quantity", "unit_price", "line_total"},
}


def _read_header(path: Path) -> set[str]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"{path.name} is empty; a header row is required") from exc
    normalized = [column.strip() for column in header]
    if normalized != header:
        raise ValueError(f"{path.name} contains column names with surrounding whitespace")
    if not normalized or any(not column for column in normalized):
        raise ValueError(f"{path.name} contains an empty column name")
    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{path.name} contains duplicate column names")
    return set(normalized)


def validate_raw_headers(raw_dir: Path, item_parts: list[Path] | None = None) -> dict[str, list[str]]:
    """Validate canonical headers before DuckDB scans potentially large files."""
    item_parts = item_parts if item_parts is not None else sorted(raw_dir.glob("order_items_part*.csv"))
    files = [
        raw_dir / "customers.csv",
        raw_dir / "products.csv",
        raw_dir / "orders.csv",
    ]
    missing_files = [path.name for path in files if not path.is_file()]
    if not item_parts:
        missing_files.append("order_items_part*.csv")
    if missing_files:
        raise FileNotFoundError(f"Raw data bundle is incomplete: {', '.join(missing_files)}")

    problems: dict[str, list[str]] = {}
    for path in files:
        missing = sorted(REQUIRED_COLUMNS[path.name] - _read_header(path))
        if missing:
            problems[path.name] = missing

    expected_items = REQUIRED_COLUMNS["order_items"]
    for path in item_parts:
        missing = sorted(expected_items - _read_header(path))
        if missing:
            problems[path.name] = missing

    if problems:
        details = "; ".join(f"{name}: missing {', '.join(columns)}" for name, columns in problems.items())
        raise ValueError(f"Raw CSV schema contract failed: {details}")
    return {"files_checked": [path.name for path in files + item_parts]}
