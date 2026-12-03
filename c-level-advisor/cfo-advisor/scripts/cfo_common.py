"""Shared input handling for the CFO advisor tools (stdlib only, library module)."""

import json
import sys


class InputError(Exception):
    """Raised for unusable input; tools turn it into exit code 2."""


def load_object(path):
    """Read a JSON object from a file path, or stdin when path is '-'."""
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc.__class__.__name__}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON (line {exc.lineno}, col {exc.colno}: {exc.msg})")
    if not isinstance(data, dict) or not data:
        raise InputError(f"{path} must be a non-empty JSON object of named values")
    return data


def num(data, key, required=False, minimum=None, maximum=None):
    """Return data[key] as float, None when absent, or raise InputError."""
    if key not in data or data[key] is None:
        if required:
            raise InputError(f"missing required field '{key}'")
        return None
    v = data[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"field '{key}' must be a number, got {v!r}")
    if v != v or v in (float("inf"), float("-inf")):
        raise InputError(f"field '{key}' is not a finite number")
    if minimum is not None and v < minimum:
        raise InputError(f"field '{key}' = {v} is below the minimum {minimum}")
    if maximum is not None and v > maximum:
        raise InputError(f"field '{key}' = {v} is above the maximum {maximum}")
    return float(v)


def money(v):
    return f"${v:,.0f}"


def run(main_fn):
    """Run main_fn; map InputError to a one-line message and exit code 2."""
    try:
        sys.exit(main_fn())
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        sys.exit(2)
