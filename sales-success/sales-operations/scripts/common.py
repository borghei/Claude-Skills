"""Shared helpers for the sales-operations tools: input loading, number parsing, exit codes.

Not a command. Exit contract used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

import csv
import json
import os
import sys


class InputError(Exception):
    """Input is missing, unreadable, empty or the wrong shape (exit 2)."""


def load_rows(path):
    """Return a list of dict rows from a .csv or .json file, or raise InputError."""
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            if ext == ".json":
                data = json.load(fh)
                if isinstance(data, dict):
                    for key in ("records", "rows", "data", "accounts", "reps", "items"):
                        if isinstance(data.get(key), list):
                            data = data[key]
                            break
                    else:
                        data = [data] if data else []
            elif ext == ".csv":
                data = list(csv.DictReader(fh))
            else:
                raise InputError(f"unsupported file type '{ext}' (use .csv or .json): {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {path}: {exc}")
    rows = [r for r in data if isinstance(r, dict) and any(str(v).strip() for v in r.values() if v is not None)]
    if not rows:
        raise InputError(f"no data rows found in {path}")
    return rows


def pick(row, names):
    """First non-empty value among alias column names (case-insensitive), else None."""
    lowered = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
    for n in names:
        v = lowered.get(n)
        if v is not None and str(v).strip() != "":
            return v
    return None


def has_column(rows, names):
    keys = {str(k).strip().lower() for r in rows for k in r if k is not None}
    return any(n in keys for n in names)


def num(value):
    """Parse a number ("$1,200", "35%") or return None. Never defaults to zero."""
    if value is None:
        return None
    s = str(value).replace("$", "").replace(",", "").replace("%", "").strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v == v and abs(v) != float("inf") else None


def money(v):
    return f"${v:,.0f}"


def blocked(message):
    print(f"BLOCKED: {message}", file=sys.stderr)
    return 2
