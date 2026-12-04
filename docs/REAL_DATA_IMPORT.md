# Importing real retailer CSV exports

The project now accepts an external retailer dataset when it is mapped to the canonical CSV contract below. The pipeline does not yet connect directly to Shopify, WooCommerce, POS vendors, marketplaces, or ERP APIs; those require source-specific adapters and field mapping.

## Required folder layout

Place files in `data/raw/`:

```text
data/raw/
├── customers.csv
├── products.csv
├── orders.csv
├── order_items_part00.csv
├── order_items_part01.csv
└── ...
```

Every order-item part must use the same header. Split large line-item exports into multiple files named `order_items_part*.csv`.

## Canonical columns

| File | Required columns | Meaning |
|---|---|---|
| `customers.csv` | `customer_id, country, age, acquisition_channel, newsletter` | Stable pseudonymous customer key and basic customer attributes |
| `products.csv` | `product_id, category, unit_price` | Stable product key, category and unit price |
| `products.csv` optional | `unit_cost, stock_on_hand, reorder_point` | Per-unit cost, current available stock and replenishment trigger; nullable if not supplied |
| `orders.csv` | `order_id, customer_id, order_ts, channel, discount_pct, is_returned` | Transaction header and timestamp |
| `order_items_part*.csv` | `order_id, product_id, quantity, unit_price, line_total` | Transaction line items |

The optional `is_injected_anomaly` column in `orders.csv` is used only by the synthetic benchmark to evaluate anomaly detection. If it is absent, ETL adds it as `FALSE`. With real data and no trusted fraud/abuse labels, anomaly scores remain exploratory and precision/recall cannot be reported. The optional `is_cancelled` column defaults to `FALSE` when absent.

## Data requirements

- IDs must be stable across all files and unique in their respective entity/header tables.
- Every order must reference an existing customer and at least one line item.
- Every line item must reference an existing order and product.
- `order_ts` must be parseable by DuckDB as a timestamp.
- `quantity` must be positive; prices and line totals cannot be negative. The current contract expects line-level `line_total = quantity × unit_price` within a two-cent rounding tolerance; map the effective per-unit price after line discounts into `unit_price`.
- `discount_pct` must be between 0 and 100.
- Optional `unit_cost` must be nonnegative. It may exceed selling price for loss-leading or clearance items. If absent, cost and gross-profit fields remain NULL; the pipeline never invents retailer costs.
- Optional `stock_on_hand` and `reorder_point` must be nonnegative integers. Replenishment suggestions are produced only when both are present.
- `is_returned` should indicate a fully returned order; current net-sales KPIs exclude the entire order when this flag is true. Partial refunds/returns by line or amount are not modeled yet. The KPI `revenue` is net sales after excluding fully returned and cancelled orders, before tax/shipping normalization as mapped by the source.
- Optional `is_cancelled` defaults to false when absent. Cancelled orders are excluded from sales, cohort and forecasting calculations.
- Boolean columns should be exported as true/false or 0/1.
- Gross profit is calculated as net line sales minus quantity × unit cost. Gross margin is reported only on revenue with known unit cost; the dashboard exposes cost coverage so partial coverage is not mistaken for whole-store margin.
- The starter replenishment list flags SKUs at or below their supplied reorder point and suggests a simple target of twice the reorder point. It is a transparent rule, not an optimized demand forecast or purchase order.
- The current dashboard and report labels assume **EUR**. Convert all financial fields to EUR before import and do not mix currencies. Multi-currency FX normalization and historical exchange-rate storage are not implemented yet.
- Convert timestamps to one consistent timezone before import. Preserve the original source timezone and currency in your own source metadata; the current canonical fact model does not yet store multi-currency FX history.

## Run against your own CSV bundle

1. Back up the current `data/raw/` and `data/lake/` folders.
2. Map the source export into the canonical headers above.
3. Put the mapped CSVs into `data/raw/`.
4. Run the pipeline without regenerating synthetic data:

```bash
python -m mokooli.pipeline --skip-generate
```

5. Review `reports/metrics.json`, the data-quality counts, and the report outputs before using the dashboard.

The ETL validates headers and relational/data-quality rules before publishing a new lake. If a validation or write step fails, the previous published lake is preserved or recovered from its backup on the next run.

## Privacy and production cautions

- Use pseudonymous customer IDs. Do not upload names, email addresses, phone numbers, postal addresses, payment-card data, or authentication secrets.
- Apply your organization's lawful basis, retention policy, access controls, and data-processing agreements before importing real customer records.
- This project is a reference implementation, not a certified production data platform. It currently has no tenant isolation, user authentication, row-level access controls, consent enforcement, deletion workflow, or managed secret store. Direct Shopify/WooCommerce/POS/ERP API connectors are not implemented; the current supported real-data path is the canonical CSV import.
- Validate all source mappings and business definitions with the retailer's data owner. In particular, agree on returns, cancellations, tax, shipping, refunds, discounts, and revenue recognition before interpreting KPIs.
