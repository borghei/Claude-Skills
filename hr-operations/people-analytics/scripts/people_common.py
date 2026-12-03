#!/usr/bin/env python3
"""Shared helpers for the people-analytics scripts (library, not a command).

Exit-code contract used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

import csv
import sys

MIN_GROUP = 5  # k-anonymity floor for any aggregate shown (common privacy practice; heuristic)


def die(msg):
    """Unusable input: one-line message on stderr, exit 2."""
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def read_csv(path, required, label="CSV"):
    """Read a CSV (path or '-' for stdin). Returns (rows, header). Exits 2 on any unusable input."""
    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8-sig") as f:
                text = f.read()
    except FileNotFoundError:
        die(f"{label} not found: {path}")
    except IsADirectoryError:
        die(f"{label} is a directory, not a file: {path}")
    except (UnicodeDecodeError, OSError) as exc:
        die(f"{label} is not readable text ({type(exc).__name__}): {path}")
    if not text.strip():
        die(f"{label} is empty: {path}")
    if "\x00" in text:
        die(f"{label} is binary, not CSV: {path}")
    try:
        reader = csv.DictReader(text.splitlines())
        header = [(h or "").strip().lower() for h in (reader.fieldnames or [])]
        reader.fieldnames = header
        rows = []
        for r in reader:
            rows.append({k: (v or "").strip() if isinstance(v, str) or v is None else "" for k, v in r.items() if k})
    except csv.Error as exc:
        die(f"{label} is not valid CSV: {exc}")
    missing = [c for c in required if c not in header]
    if missing:
        die(f"{label} missing required column(s): {', '.join(missing)} (found: {', '.join(header) or 'none'})")
    if not rows:
        die(f"{label} has a header but no data rows: {path}")
    return rows, header


def num(raw):
    """Return (value, state): state is 'ok', 'missing' or 'invalid'."""
    if raw is None or str(raw).strip() == "":
        return None, "missing"
    try:
        v = float(str(raw).strip())
    except ValueError:
        return None, "invalid"
    if v != v or v in (float("inf"), float("-inf")):
        return None, "invalid"
    return v, "ok"


def add_format(parser):
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")


def want_json(args):
    return args.json or args.format == "json"
