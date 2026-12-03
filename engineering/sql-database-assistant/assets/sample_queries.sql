-- Well-formed queries: named columns, filtered, prefix LIKE only, IS NULL.
SELECT id, email, full_name
FROM users
WHERE email = 'ada@example.com';

SELECT o.id, o.total_cents, u.email
FROM orders o
JOIN users u ON u.id = o.user_id
WHERE o.created_at >= '2026-01-01' AND o.created_at < '2026-02-01'
ORDER BY o.created_at DESC
LIMIT 50;

SELECT id FROM users WHERE last_login_at IS NULL LIMIT 100;
