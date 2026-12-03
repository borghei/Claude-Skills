-- Monthly revenue and month-over-month growth for paid orders in 2025
WITH monthly AS (
    SELECT date_trunc('month', o.created_at) AS month,
           COUNT(*)                      AS orders,
           COUNT(DISTINCT o.customer_id) AS customers,
           SUM(o.amount)                 AS revenue
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.created_at >= '2025-01-01'
      AND o.created_at <  '2026-01-01'
      AND o.status IN ('paid', 'shipped')
    GROUP BY 1
)
SELECT month, orders, customers, revenue,
       ROUND(100.0 * (revenue - LAG(revenue) OVER (ORDER BY month))
             / NULLIF(LAG(revenue) OVER (ORDER BY month), 0), 1) AS growth_pct
FROM monthly
ORDER BY month;
