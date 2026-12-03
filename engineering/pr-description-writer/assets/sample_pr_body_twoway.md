## Summary

Search results now sort by relevance first and recency second, so the newest unrelated item no longer tops the list.

## Why

Support reported that searching "invoice" returned a draft from today above the exact match (SUP-88). Users scrolled past the right answer.

## Evidence

Before: `GET /search?q=invoice` returned the draft first.
After:

```
$ curl -s 'localhost:8000/search?q=invoice' | jq '.[0].title'
"Invoice 2026-114"
```

## How to verify

1. Run `pytest tests/search/test_handlers.py` and expect 4 passed.
2. Run `curl -s 'localhost:8000/search?q=invoice' | jq '.[0].title'` and expect "Invoice 2026-114".

## Merge risk

Two-way door: reverting this PR restores the old ordering. No data, contract or config changes. Blast radius: affects users of the search page only.
