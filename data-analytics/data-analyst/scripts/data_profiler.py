#!/usr/bin/env python3
"""Profile a CSV or JSON export and say what must be fixed before analysis.

Each column is typed first (empty, constant, binary, numeric, date, id,
categorical, text) and only the checks that fit the type run: a 0/1 flag is
never tested for outliers, an ID gets a uniqueness check instead of a mean,
and outliers are only looked for in continuous measures. Every finding names
the column, quotes the offending values with their line or record number, and
gives the fix.

Usage:
    python3 data_profiler.py orders.csv
    python3 data_profiler.py --file orders.json --format json
    python3 data_profiler.py orders.csv --top 5

Exit codes: 0 no issue to act on (notes may remain), 1 issues to fix,
2 unusable input (missing, empty, not a table).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profile_core import InputError, analyse, load_table  # noqa: E402


def build_report(path: str, top: int) -> dict:
    table = load_table(path)
    result = analyse(table)
    actionable = [f for f in result["findings"] if f["severity"] != "note"]
    notes = [f for f in result["findings"] if f["severity"] == "note"]
    high = sum(1 for f in actionable if f["severity"] == "high")
    if actionable:
        verdict = (f"FIX {len(actionable)} issue(s) ({high} high, {len(actionable) - high} medium)"
                   + (f" + {len(notes)} note(s)" if notes else ""))
    else:
        verdict = "PASS: no data-quality issue blocks analysis" + (f" ({len(notes)} note(s))" if notes else "")
    for col in result["columns"]:
        if col["type"] == "categorical":
            col["stats"]["top"] = col["stats"]["top"][:top]
    next_actions = []
    for f in actionable:
        line = f"{f['column']}: {f['fix']}"
        if line not in next_actions:
            next_actions.append(line)
        if len(next_actions) == 3:
            break
    return {"verdict": verdict, "source": path, "read": result["read"], "columns": result["columns"],
            "findings": actionable, "notes": notes, "next_actions": next_actions,
            "profile_table_markdown": profile_table(result["columns"], result["findings"]),
            "exit_code": 1 if actionable else 0}


def profile_table(columns: list, findings: list) -> str:
    per_col = {}
    for f in findings:
        per_col.setdefault(f["column"], []).append(f["rule"])
    lines = ["| Column | Type | Missing | Distinct | Summary | Issues |", "|---|---|---|---|---|---|"]
    for c in columns:
        kind = c["type"] + (f" ({c['role'].replace('_', ' ')})" if c.get("role") else "")
        lines.append(f"| {c['column']} | {kind} | {c['nulls']} ({c['null_pct']}%) | {c['distinct']} | "
                     f"{c['summary']} | {', '.join(per_col.get(c['column'], [])) or '-'} |")
    return "\n".join(lines)


def print_text(rep: dict) -> None:
    read = rep["read"]
    print(rep["verdict"])
    delim = f", delimiter '{read['delimiter']}'" if read.get("delimiter") else ""
    print(f"Read {read['rows']} rows x {read['columns']} columns from {rep['source']} ({read['format']}{delim}). "
          f"Rows are cited by {read['row_reference']}.")
    print()
    print(rep["profile_table_markdown"])
    for title, items in (("Findings", rep["findings"]), ("Notes (no action required)", rep["notes"])):
        if not items:
            continue
        print(f"\n## {title}")
        for i, f in enumerate(items, 1):
            ev = f["evidence"]
            print(f"\n{i}. [{f['severity']}] {f['column']}: {f['rule']}")
            print(f"   Problem:  {f['problem']}")
            ex = "; ".join(f"'{e['value']}' at {e['at']}" for e in ev["examples"])
            print(f"   Evidence: {ev['count']} row(s), {ev['pct']}%" + (f"; e.g. {ex}" if ex else ""))
            print(f"   Rule:     {f['threshold']}")
            print(f"   Fix:      {f['fix']}")
    if rep["next_actions"]:
        print("\n## Next actions")
        for i, a in enumerate(rep["next_actions"], 1):
            print(f"{i}. {a}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Profile a CSV/JSON export: type each column, find data-quality problems, give the fix.",
        epilog="Exit codes: 0 nothing to fix, 1 issues to fix, 2 unusable input.")
    parser.add_argument("input", nargs="?", help="CSV, TSV, JSON or JSONL file")
    parser.add_argument("--file", help="same as the positional input (kept for older commands)")
    parser.add_argument("--top", type=int, default=5, help="top values to keep for categorical columns (default 5)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    path = args.input or args.file
    if not path:
        print("BLOCKED: give a CSV or JSON file, e.g. data_profiler.py orders.csv", file=sys.stderr)
        return 2
    try:
        rep = build_report(path, max(1, args.top))
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(rep, indent=2))
    else:
        print_text(rep)
    return rep["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
