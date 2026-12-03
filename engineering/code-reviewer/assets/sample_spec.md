# Orders: safer lookups

- Order lookup must use bound parameters, never string concatenation.
- Add `order_total(rows)` returning the sum of row totals.
- Cover `order_total` with a unit test.
