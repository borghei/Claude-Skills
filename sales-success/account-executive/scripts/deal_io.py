"""Shared input helpers for the account-executive tools (library module, not a command)."""

import csv
import json
import os
import re
from datetime import datetime


class InputError(Exception):
    """Unusable input: the tool prints the message and exits 2."""


def load_rows(path):
    """Read a .csv or .json file into a list of dict rows, or raise InputError."""
    if not path:
        raise InputError("no input file given (pass a .csv or .json path)")
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    if ext not in (".csv", ".json"):
        raise InputError(f"unsupported file type '{ext or path}': use .csv or .json")
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            if ext == ".json":
                data = json.load(f)
            else:
                data = list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, csv.Error) as exc:
        raise InputError(f"cannot read {path}: {str(exc)[:100]}")
    if isinstance(data, dict):
        for key in ("deals", "opportunities", "rows", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list) or not data:
        raise InputError(f"{path} has no rows")
    rows = [r for r in data if isinstance(r, dict)]
    if len(rows) != len(data):
        raise InputError(f"{path}: every row must be an object/record")
    # normalise header names: lower case, underscores
    return [{re.sub(r"[\s\-]+", "_", str(k).strip().lower()): v for k, v in r.items() if k is not None}
            for r in rows]


def first(row, *names):
    """First non-empty value among the given field names, else None."""
    for n in names:
        v = row.get(n)
        if v is not None and str(v).strip() != "":
            return v
    return None


def parse_amount(value):
    """Money as float, or None when missing/unparseable/negative."""
    if value is None or str(value).strip() == "":
        return None
    try:
        v = float(str(value).replace("$", "").replace(",", "").strip())
    except ValueError:
        return None
    return v if v >= 0 else None


def parse_date(value):
    """Date from ISO or month-first US format, else None. (13/05/2026 style is accepted as day-first.)"""
    if value is None or str(value).strip() == "":
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%m/%d/%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None
