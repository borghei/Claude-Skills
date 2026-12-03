"""Shared helpers for the sales-engineer tools (library module, not a command)."""

import csv
import json
import os
import sys


class InputError(Exception):
    """Raised for unusable input; the tool prints one line and exits 2."""


def load_records(path, list_keys=()):
    """Return a list of dict records from a .csv or .json file."""
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    if ext == ".json":
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise InputError(f"{path} is not valid JSON ({exc})")
        if isinstance(data, dict):
            for key in list_keys:
                if isinstance(data.get(key), list):
                    data = data[key]
                    break
            else:
                data = [data]
        if not isinstance(data, list):
            raise InputError(f"{path}: expected a JSON object or list of objects")
        records = data
    elif ext == ".csv":
        try:
            records = list(csv.DictReader(text.splitlines()))
        except csv.Error as exc:
            raise InputError(f"{path} is not valid CSV ({exc})")
    else:
        raise InputError(f"unsupported file type '{ext}'; use .csv or .json")
    if not records:
        raise InputError(f"{path} has no records")
    for i, rec in enumerate(records, 1):
        if not isinstance(rec, dict):
            raise InputError(f"{path}: record {i} is not an object")
    return records


def pick(rec, *keys):
    """First non-empty value among keys (case-insensitive), else None."""
    lower = {str(k).strip().lower(): v for k, v in rec.items() if k is not None}
    for key in keys:
        val = lower.get(key)
        if val is not None and str(val).strip() != "":
            return val
    return None


def norm(value):
    return str(value).strip().lower().replace("-", "_").replace(" ", "_").replace("/", "")


COVERAGE_SYNONYMS = {
    "full": {"full", "fully_met", "met", "yes", "true", "supported", "available", "compliant", "fully_supported"},
    "partial": {"partial", "partially_met", "partially", "partially_supported"},
    "roadmap": {"roadmap", "on_roadmap", "planned"},
    "partner": {"partner", "via_partner"},
    "na": {"na", "not_applicable"},
    "gap": {"gap", "no", "false", "not_supported", "unsupported", "not_met", "not_available", "none"},
}


def coverage_key(value):
    """Exact-match a coverage answer. Returns key or None when unrecognised."""
    v = norm(value)
    for key, words in COVERAGE_SYNONYMS.items():
        if v in words:
            return key
    return None


def die(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)
