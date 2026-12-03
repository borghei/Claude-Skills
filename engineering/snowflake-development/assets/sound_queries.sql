-- Clean queries: named columns, bounded sort, selective filters.
SELECT order_id, customer_id, amount
FROM analytics.orders
WHERE order_date >= DATEADD(day, -7, CURRENT_DATE())
ORDER BY order_date DESC
LIMIT 100;

SELECT c.customer_id, SUM(o.amount) AS revenue
FROM analytics.orders o
JOIN analytics.customers c ON c.customer_id = o.customer_id
WHERE NOT EXISTS (SELECT 1 FROM analytics.blocked b WHERE b.customer_id = c.customer_id)
GROUP BY c.customer_id
LIMIT 50;
