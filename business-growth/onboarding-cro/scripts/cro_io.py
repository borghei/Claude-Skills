"""Shared input/output helpers for the onboarding-cro tools (library, not a command)."""
import json
import sys

HEURISTIC_NOTE = "Thresholds are internal heuristics, not published benchmarks."


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_json(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in {path}: {exc}")
    if not isinstance(data, dict):
        raise InputError("top level of the JSON must be an object")
    return data


def number(value, label, minimum=0):
    """Return value as a number or raise InputError (bools and strings rejected)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a number, got {json.dumps(value)}")
    if value != value or value in (float("inf"), float("-inf")):
        raise InputError(f"{label} must be finite")
    if value < minimum:
        raise InputError(f"{label} must be >= {minimum}, got {value}")
    return value
