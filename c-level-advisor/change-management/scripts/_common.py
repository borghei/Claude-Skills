"""Shared helpers for the change-management tools (stdlib only)."""
import json
import sys


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_json(path):
    if not path:
        raise InputError("no input: pass --input FILE.json (use '-' for stdin)")
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not valid UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON ({e.msg}, line {e.lineno})")
    if not isinstance(data, dict):
        raise InputError(f"{path} must contain a JSON object, got {type(data).__name__}")
    return data


def number(value, field, lo=0, hi=100):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{field} must be a number, got {value!r}")
    if not lo <= value <= hi:
        raise InputError(f"{field} must be between {lo} and {hi}, got {value}")
    return value


def run(main_fn):
    try:
        code = main_fn()
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        code = 2
    sys.exit(code)
