"""Shared input/output helpers for the pricing-strategy tools (library, not a command)."""

import json
import sys


class InputError(Exception):
    """Raised when the input is unusable; the message is printed as one line (exit 2)."""


def load_json_object(path):
    """Read a JSON object from a file path or '-' (stdin). Raise InputError if unusable."""
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8") as fh:
                raw = fh.read()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc.msg}, line {exc.lineno})")
    if not isinstance(data, dict):
        raise InputError("top level of the input must be a JSON object")
    if not data:
        raise InputError("input is an empty object; see assets/ for the expected fields")
    return data


def is_num(v):
    """True for int/float that is not a bool and is finite."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def need_num(obj, key, where, minimum=None, exclusive=False, maximum=None):
    """Return obj[key] as a number or raise InputError naming the field."""
    if not isinstance(obj, dict) or key not in obj:
        raise InputError(f"missing required field {where}.{key}")
    v = obj[key]
    if not is_num(v):
        raise InputError(f"{where}.{key} must be a number, got {v!r}")
    if minimum is not None and (v <= minimum if exclusive else v < minimum):
        raise InputError(f"{where}.{key} must be {'>' if exclusive else '>='} {minimum}, got {v}")
    if maximum is not None and v > maximum:
        raise InputError(f"{where}.{key} must be <= {maximum}, got {v}")
    return v


def finding(rule, quote, threshold, fix, source="heuristic"):
    return {"rule": rule, "quote": quote, "threshold": threshold, "fix": fix, "source": source}


def render_findings(findings):
    out = []
    for i, f in enumerate(findings, 1):
        out.append(f"{i}. [{f['rule']}] {f['quote']}")
        out.append(f"   threshold: {f['threshold']} ({f['source']})")
        out.append(f"   fix: {f['fix']}")
    return out
