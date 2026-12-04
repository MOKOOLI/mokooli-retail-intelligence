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
