SELECT *
FROM analytics.orders o
JOIN analytics.customers c ON 1 = 1
WHERE LOWER(c.email) LIKE '%@example.com';

SELECT order_id FROM a
UNION
SELECT order_id FROM b;

SELECT id FROM t WHERE id NOT IN (SELECT ref_id FROM u);

SELECT COUNT(DISTINCT user_id) FROM events;

CREATE TABLE stage_orders AS SELECT order_id FROM analytics.orders ORDER BY order_id;
