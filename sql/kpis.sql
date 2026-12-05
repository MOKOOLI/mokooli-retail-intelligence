-- name: monthly_kpis
WITH eligible AS (
    SELECT * FROM fact_orders
    WHERE NOT is_injected_anomaly AND NOT is_cancelled
)
SELECT DATE_TRUNC('month', order_date) AS month,
       COUNT(*) FILTER (WHERE NOT is_returned) AS orders,
       COUNT(*) FILTER (WHERE is_returned) AS returned_orders,
       COUNT(DISTINCT customer_id) FILTER (WHERE NOT is_returned) AS active_customers,
       ROUND(SUM(order_value) FILTER (WHERE NOT is_returned), 2) AS revenue,
       ROUND(SUM(costed_revenue) FILTER (WHERE NOT is_returned), 2) AS costed_revenue,
       ROUND(SUM(cost_of_goods_sold) FILTER (WHERE NOT is_returned), 2) AS cogs,
       ROUND(SUM(gross_profit) FILTER (WHERE NOT is_returned), 2) AS gross_profit,
       ROUND(100 * SUM(gross_profit) FILTER (WHERE NOT is_returned)
             / NULLIF(SUM(costed_revenue) FILTER (WHERE NOT is_returned), 0), 2) AS gross_margin_pct,
       ROUND(AVG(order_value) FILTER (WHERE NOT is_returned), 2) AS aov,
       ROUND(AVG(is_returned::INT) * 100, 2) AS return_rate_pct
FROM eligible
GROUP BY 1 ORDER BY 1;

-- name: category_revenue
SELECT category, ROUND(SUM(line_total), 2) AS revenue, SUM(quantity) AS units
FROM fact_items WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned GROUP BY 1 ORDER BY revenue DESC;

-- name: country_revenue
SELECT country, ROUND(SUM(order_value), 2) AS revenue, COUNT(DISTINCT customer_id) AS customers,
       ROUND(SUM(order_value) / COUNT(DISTINCT customer_id), 2) AS revenue_per_customer
FROM fact_orders WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned GROUP BY 1 ORDER BY revenue DESC;

-- name: channel_mix
SELECT channel, COUNT(*) AS orders, ROUND(AVG(order_value), 2) AS aov
FROM fact_orders WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned GROUP BY 1 ORDER BY orders DESC;

-- name: cohort_retention
WITH first AS (
    SELECT customer_id, DATE_TRUNC('month', MIN(order_date)) AS cohort FROM fact_orders
    WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned GROUP BY 1
), act AS (
    SELECT DISTINCT o.customer_id, f.cohort,
           DATE_DIFF('month', f.cohort, DATE_TRUNC('month', o.order_date)) AS period
    FROM fact_orders o JOIN first f USING(customer_id) WHERE NOT o.is_injected_anomaly AND NOT o.is_cancelled AND NOT o.is_returned
)
SELECT cohort, period, COUNT(*) AS customers FROM act GROUP BY 1, 2 ORDER BY 1, 2;

-- name: category_affinity
WITH basket AS (
    SELECT DISTINCT order_id, category
    FROM fact_items
    WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned
), category_counts AS (
    SELECT category, COUNT(*) AS category_orders
    FROM basket
    GROUP BY 1
), pairs AS (
    SELECT a.category AS category_a, b.category AS category_b,
           COUNT(*) AS pair_orders
    FROM basket a
    JOIN basket b ON a.order_id = b.order_id AND a.category < b.category
    GROUP BY 1, 2
), totals AS (
    SELECT COUNT(*) AS total_orders
    FROM fact_orders
    WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned
)
SELECT p.category_a, p.category_b, p.pair_orders,
       ca.category_orders AS category_a_orders,
       cb.category_orders AS category_b_orders,
       ROUND(p.pair_orders::DOUBLE / NULLIF(t.total_orders, 0), 6) AS support,
       ROUND(p.pair_orders::DOUBLE / NULLIF(ca.category_orders, 0), 4) AS confidence_a_to_b,
       ROUND(p.pair_orders::DOUBLE / NULLIF(cb.category_orders, 0), 4) AS confidence_b_to_a,
       ROUND((p.pair_orders * t.total_orders)::DOUBLE /
             NULLIF(ca.category_orders * cb.category_orders, 0), 4) AS lift
FROM pairs p
JOIN category_counts ca ON ca.category = p.category_a
JOIN category_counts cb ON cb.category = p.category_b
CROSS JOIN totals t
WHERE p.pair_orders >= 10
ORDER BY lift DESC, pair_orders DESC
LIMIT 100;


-- name: category_profitability
SELECT category,
       ROUND(SUM(line_total) FILTER (WHERE unit_cost IS NOT NULL), 2) AS costed_net_sales,
       ROUND(SUM(line_cost), 2) AS cogs,
       ROUND(SUM(line_gross_profit), 2) AS gross_profit,
       ROUND(100 * SUM(line_gross_profit) / NULLIF(SUM(line_total) FILTER (WHERE unit_cost IS NOT NULL), 0), 2) AS gross_margin_pct,
       COUNT(*) FILTER (WHERE unit_cost IS NOT NULL) AS costed_lines,
       COUNT(*) AS total_lines
FROM fact_items
WHERE NOT is_injected_anomaly AND NOT is_cancelled AND NOT is_returned
GROUP BY 1
ORDER BY gross_profit DESC;

-- name: inventory_health
SELECT COUNT(*) AS total_skus,
       COUNT(*) FILTER (WHERE stock_on_hand IS NOT NULL AND reorder_point IS NOT NULL) AS tracked_skus,
       COUNT(*) FILTER (WHERE stock_on_hand = 0) AS out_of_stock_skus,
       COUNT(*) FILTER (WHERE stock_on_hand > 0 AND stock_on_hand <= reorder_point) AS low_stock_skus,
       ROUND(100.0 * COUNT(*) FILTER (WHERE stock_on_hand IS NOT NULL AND reorder_point IS NOT NULL)
             / NULLIF(COUNT(*), 0), 1) AS inventory_data_coverage_pct
FROM products;

-- name: reorder_recommendations
SELECT product_id, category, stock_on_hand, reorder_point,
       GREATEST(2 * reorder_point - stock_on_hand, 0) AS suggested_reorder_units,
       CASE WHEN stock_on_hand = 0 THEN 'out_of_stock' ELSE 'below_reorder_point' END AS stock_status
FROM products
WHERE stock_on_hand IS NOT NULL AND reorder_point IS NOT NULL
  AND stock_on_hand <= reorder_point
ORDER BY (reorder_point - stock_on_hand) DESC, product_id;
