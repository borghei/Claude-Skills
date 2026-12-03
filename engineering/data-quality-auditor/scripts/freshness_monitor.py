#!/usr/bin/env python3
"""
freshness_monitor.py — Monitor freshness SLA on a dataset's timestamp column.

Reads a CSV/JSON data file and reports whether the max timestamp in the freshness
column is within the SLA. Designed to be wrapped by an orchestrator (Airflow,
Dagster, cron) and have its exit code drive pipeline blocking.

Exit codes:
  0 — within SLA (pass)
  1 — SLA breach (fail)
  2 — error (couldn't determine)

Stdlib only. Human-readable or JSON output.

Usage:
    python3 freshness_monitor.py --data events.csv --column event_time --max-age-min 60
    python3 freshness_monitor.py --data events.json --column updated_at --max-age-min 15 --format json
    python3 freshness_monitor.py --data events.csv --column event_time --max-age-min 60 --now '2026-05-27T12:00:00Z'
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def load_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with open(path, newline="") as f:
            return list(csv.DictReader(f))
    elif suffix == ".json":
        data = json.loads(path.read_text())
        if isinstance(data, dict) and "data" in data:
            data = data["data"]
        elif isinstance(data, dict):
            data = [data]
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise ValueError("JSON must be a list of row objects (or {\"data\": [...]})")
        return data
    raise ValueError(f"Unsupported format: {suffix}")


def parse_ts(value: Any) -> datetime | None:
    if value in (None, "", "null"):
        return None
    try:
        if isinstance(value, (int, float)):
            ts = float(value)
            # Heuristic: > 10^11 is ms, otherwise seconds
            ts = ts / 1000 if ts > 10**11 else ts
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)  # naive = UTC
    except (ValueError, OSError, OverflowError):
        return None


def find_max_ts(rows: list[dict[str, Any]], col: str) -> datetime | None:
    max_ts: datetime | None = None
    for r in rows:
        ts = parse_ts(r.get(col))
        if ts and (max_ts is None or ts > max_ts):
            max_ts = ts
    return max_ts


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Monitor freshness SLA on a dataset",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--data", required=True, help="Path to data file (CSV or JSON)")
    p.add_argument("--column", required=True, help="Timestamp column name")
    p.add_argument("--max-age-min", type=float, required=True, help="Maximum allowed age in minutes")
    p.add_argument("--now", help="Override current time (ISO 8601); default: actual now")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Output file path")
    p.add_argument("--table-name", default="<table>", help="Table name for output (default: <table>)")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    if args.json:
        args.format = "json"
    if args.max_age_min <= 0:
        print("error: --max-age-min must be greater than 0", file=sys.stderr)
        return 2
    try:
        rows = load_rows(Path(args.data))
    except (OSError, ValueError, UnicodeDecodeError, csv.Error) as e:
        print(f"error loading data: {e}", file=sys.stderr)
        return 2
    if not rows:
        print(f"error: no rows read from {args.data}", file=sys.stderr)
        return 2
    if not any(args.column in r for r in rows):
        cols = ", ".join(sorted({k for r in rows for k in r})[:8])
        print(f"error: column '{args.column}' not found (columns seen: {cols})", file=sys.stderr)
        return 2

    if args.now:
        try:
            now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
        except ValueError:
            print(f"error: invalid --now: {args.now}", file=sys.stderr)
            return 2
    else:
        now = datetime.now(timezone.utc)

    max_ts = find_max_ts(rows, args.column)
    newest_raw = next((r.get(args.column) for r in rows if parse_ts(r.get(args.column)) == max_ts), None)
    if max_ts is None:
        result = {
            "table": args.table_name,
            "column": args.column,
            "status": "error",
            "max_age_min_threshold": args.max_age_min,
            "rows_examined": len(rows),
            "message": "No valid timestamps found in column",
        }
        print(f"error: no valid timestamps in column '{args.column}' ({len(rows)} rows read)", file=sys.stderr)
        return 2

    age_min = (now - max_ts).total_seconds() / 60
    status = "pass" if age_min <= args.max_age_min else "fail"
    sla_budget_remaining_min = args.max_age_min - age_min

    result = {
        "table": args.table_name,
        "column": args.column,
        "status": status,
        "max_age_min_threshold": args.max_age_min,
        "current_age_min": round(age_min, 2),
        "sla_budget_remaining_min": round(sla_budget_remaining_min, 2),
        "max_timestamp": max_ts.isoformat(),
        "now": now.isoformat(),
        "rows_examined": len(rows),
        "newest_value": newest_raw,
        "message": "Within SLA" if status == "pass" else f"SLA breach: data is {age_min:.1f}min old, threshold is {args.max_age_min}min",
        "verdict": "PASS" if status == "pass" else f"FIX 1 issue: {args.table_name} is {age_min - args.max_age_min:.1f} min past its SLA",
        "fix": None if status == "pass" else (
            f"Rerun or unblock the pipeline that loads {args.table_name} (newest {args.column} is {newest_raw!r}), "
            f"or raise --max-age-min above {age_min:.0f} if the SLA is wrong."),
    }

    if args.format == "json":
        out = json.dumps(result, indent=2)
    else:
        out = (
            f"FRESHNESS {status.upper()}\n"
            f"  Table:     {args.table_name}\n"
            f"  Column:    {args.column}\n"
            f"  Max ts:    {max_ts.isoformat()}\n"
            f"  Now:       {now.isoformat()}\n"
            f"  Age:       {age_min:.1f} min\n"
            f"  Threshold: {args.max_age_min} min\n"
            f"  Budget:    {sla_budget_remaining_min:.1f} min remaining\n"
            f"  Rows:      {len(rows)}\n"
            f"  Newest:    {newest_raw!r}\n"
            f"\n  {result['message']}"
            + (f"\n  Fix: {result['fix']}" if result["fix"] else "")
            + f"\n\n{result['verdict']}"
        )

    if args.output:
        Path(args.output).write_text(out)
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)

    return 0 if status == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
