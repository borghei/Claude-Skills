# Invoice API

## Project Purpose

REST service that issues and reconciles invoices for the billing team.

## Architecture

- `src/api/`: FastAPI routers, one file per resource.
- `src/ledger/`: double-entry ledger; the only module allowed to write to the `entries` table.
- Data flow: router -> service -> ledger -> Postgres.

## Development Environment

- Install: `uv sync`
- Run: `uv run fastapi dev src/api/main.py`
- Test: `uv run pytest -q` (needs Postgres on :5433, `docker compose up db`)

## Key Principles

- Money is integer cents; never use floats.
- New endpoints mirror `src/api/customers.py`.
- Migrations are forward-only; add a new file in `migrations/`, never edit an old one.

## Anti-Patterns

- Do not call the payment provider from a router; go through `src/ledger/charge.py`.
- Do not catch bare `Exception` in services; the global handler maps `LedgerError` to 409.
