"""Shared input loading for the solutions-architect tools (stdlib only)."""
import csv
import json
import os
import math
import sys


class InputError(Exception):
    """Unusable input: reported on one line, exit code 2."""


def load_rows(path):
    """Return a list of dict rows from a .json or .csv file, or raise InputError."""
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            if ext == ".json":
                data = json.load(f)
            elif ext == ".csv":
                data = list(csv.DictReader(f))
            else:
                raise InputError(f"unsupported file type '{ext}' (use .csv or .json)")
    except InputError:
        raise
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e.msg} (line {e.lineno})")
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot read {path}: {e}")
    if isinstance(data, dict):
        for key in ("projects", "architectures", "workloads", "rows", "items"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            data = [data]
    if not isinstance(data, list):
        raise InputError("expected a JSON object or list of objects")
    rows = [r for r in data if isinstance(r, dict) and any(str(v).strip() for v in r.values()
                                                          if v is not None)]
    if not rows:
        raise InputError(f"no data rows found in {path}")
    return rows


def pick(row, *keys):
    """First non-empty value among keys, else None."""
    for k in keys:
        v = row.get(k)
        if v is not None and str(v).strip() != "":
            return v
    return None


def to_number(value):
    """float or None."""
    if value is None:
        return None
    try:
        n = float(str(value).replace(",", "").strip())
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)
