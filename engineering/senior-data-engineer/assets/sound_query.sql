SELECT o.order_id, o.amount, c.email
FROM orders o
JOIN customers c ON o.customer_id = c.id
WHERE o.status = 'paid'
LIMIT 100;
