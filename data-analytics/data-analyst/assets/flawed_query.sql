-- Churned EU customers with their 2025 orders (draft)
SELECT *
FROM customers c, orders o
WHERE c.customer_id = o.customer_id
  AND YEAR(o.created_at) = 2025
  AND LOWER(c.email) LIKE '%@gmail.com'
  AND (c.region = 'EU' OR c.region = 'UK' OR c.region = 'CH')
  AND c.cancelled_at = NULL
  AND c.customer_id NOT IN (SELECT customer_id FROM refunds WHERE amount > 0);

SELECT o.order_id, o.amount / o.items AS avg_item_price
FROM orders o, order_items i;

DELETE FROM sessions;
