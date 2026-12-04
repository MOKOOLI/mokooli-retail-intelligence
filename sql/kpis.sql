-- name: monthly_kpis
SELECT DATE_TRUNC('month', order_date) AS month,
       COUNT(*)                       AS orders,
       COUNT(DISTINCT customer_id)    AS active_customers,
       ROUND(SUM(order_value), 2)     AS revenue,
       ROUND(AVG(order_value), 2)     AS aov,
       ROUND(AVG(is_returned::INT)*100, 2) AS return_rate_pct
FROM fact_orders WHERE NOT is_injected_anomaly
GROUP BY 1 ORDER BY 1;

-- name: category_revenue
SELECT category, ROUND(SUM(line_total), 2) AS revenue, SUM(quantity) AS units
FROM fact_items GROUP BY 1 ORDER BY revenue DESC;

-- name: country_revenue
SELECT country, ROUND(SUM(order_value), 2) AS revenue, COUNT(DISTINCT customer_id) AS customers,
       ROUND(SUM(order_value) / COUNT(DISTINCT customer_id), 2) AS revenue_per_customer
FROM fact_orders WHERE NOT is_injected_anomaly GROUP BY 1 ORDER BY revenue DESC;

-- name: channel_mix
SELECT channel, COUNT(*) AS orders, ROUND(AVG(order_value), 2) AS aov
FROM fact_orders GROUP BY 1 ORDER BY orders DESC;

-- name: cohort_retention
WITH first AS (
    SELECT customer_id, DATE_TRUNC('month', MIN(order_date)) AS cohort FROM fact_orders
    WHERE NOT is_injected_anomaly GROUP BY 1
), act AS (
    SELECT DISTINCT o.customer_id, f.cohort,
           DATE_DIFF('month', f.cohort, DATE_TRUNC('month', o.order_date)) AS period
    FROM fact_orders o JOIN first f USING(customer_id) WHERE NOT o.is_injected_anomaly
)
SELECT cohort, period, COUNT(*) AS customers FROM act GROUP BY 1, 2 ORDER BY 1, 2;
