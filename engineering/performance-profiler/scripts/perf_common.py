"""Shared helpers for the performance-profiler tools (library module, not a command)."""

import json
import math
import sys


class InputError(Exception):
    """Unusable input: the tool exits 2 with a one-line message."""


def read_text(source):
    try:
        if source == "-":
            raw = sys.stdin.read()
        else:
            with open(source, "r", encoding="utf-8") as f:
                raw = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {source}: {e.__class__.__name__}")
    if not raw.strip():
        raise InputError("input is empty")
    return raw.strip()


def parse_json(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise InputError(f"not valid JSON (line {e.lineno}, column {e.colno}): {e.msg}")


def load_records(source):
    """Return (records, skipped_non_objects). Accepts a JSON array or JSON Lines."""
    raw = read_text(source)
    if raw.startswith("["):
        data = parse_json(raw)
    else:
        data = []
        for n, line in enumerate(raw.splitlines(), 1):
            line = line.strip()
            if not line:
                continue
            try:
                data.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise InputError(f"line {n} is not valid JSON: {e.msg}")
    if not isinstance(data, list):
        raise InputError("expected a JSON array (or JSON Lines) of objects")
    records = [r for r in data if isinstance(r, dict)]
    return records, len(data) - len(records)


def pick(entry, keys):
    """First key present with a non-null value, else None."""
    for k in keys:
        if entry.get(k) is not None:
            return entry[k]
    return None


def num(v):
    """Finite number or None. Booleans and strings are not numbers."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return float(v)


def percentile(values, pct):
    s = sorted(values)
    k = (len(s) - 1) * (pct / 100.0)
    f, c = math.floor(k), math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] * (c - k) + s[c] * (k - f)


def verdict_line(findings):
    n = len(findings)
    return "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def next_actions(findings, limit=3):
    """Top fixes, most severe first, deduplicated."""
    order = {"critical": 0, "warning": 1}
    out = []
    for f in sorted(findings, key=lambda f: order.get(f["severity"], 2)):
        if f["fix"] not in out:
            out.append(f["fix"])
    return out[:limit]


def fail(msg):
    print(f"BLOCKED: {msg}")
    print(f"BLOCKED: {msg}", file=sys.stderr)
    return 2
