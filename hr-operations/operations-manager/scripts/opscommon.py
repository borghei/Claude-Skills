#!/usr/bin/env python3
"""Shared helpers for the operations-manager tools (CSV reading, exit codes, output)."""

import argparse
import csv
import json
import math
import os
import sys


def fail(msg):
    """Unusable input: one line on stderr, exit 2."""
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


class OneLineParser(argparse.ArgumentParser):
    """argparse that reports usage errors as one BLOCKED line (exit 2)."""

    def error(self, message):
        fail(message)


def read_csv(path, required, label="input"):
    """Read a CSV. Header names are stripped and lower-cased. Exits 2 on unusable input."""
    if not path:
        fail(f"no {label} file given")
    if not os.path.isfile(path):
        fail(f"{label} file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if not header:
                fail(f"{label} file is empty: {path}")
            header = [h.strip().lower() for h in header]
            missing = [c for c in required if c not in header]
            if missing:
                fail(f"{label} file {path} has no column(s): {', '.join(missing)} "
                     f"(found: {', '.join(h for h in header if h)[:80] or 'none'})")
            rows = []
            for lineno, rec in enumerate(reader, start=2):
                if not any(c.strip() for c in rec):
                    continue
                row = {h: (rec[i].strip() if i < len(rec) else "") for i, h in enumerate(header)}
                row["_line"] = lineno
                rows.append(row)
    except UnicodeDecodeError:
        fail(f"{label} file is not UTF-8 text: {path}")
    except csv.Error as exc:
        fail(f"{label} file is not valid CSV: {exc}")
    if not rows:
        fail(f"{label} file has a header but no data rows: {path}")
    return rows, header


def num(val):
    """Blank -> None. Non-numeric, NaN or negative -> ValueError. Else float."""
    if val is None or str(val).strip() == "":
        return None
    x = float(str(val).strip())
    if math.isnan(x) or math.isinf(x) or x < 0:
        raise ValueError(val)
    return x


def percentile(values, p):
    s = sorted(values)
    if not s:
        return None
    k = (len(s) - 1) * p / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def add_format_args(parser):
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")


def want_json(args):
    return args.json or args.format == "json"


def verdict_line(findings):
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def top_actions(findings, n=3):
    """At most n next actions, ranked by estimated impact (saves) then order."""
    ranked = sorted(enumerate(findings), key=lambda p: (-(p[1].get("impact") or 0), p[0]))
    return [f["fix"] for _, f in ranked[:n]]


def print_json(obj):
    print(json.dumps(obj, indent=2, default=str))
