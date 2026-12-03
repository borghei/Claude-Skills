"""Shared input validation and exit handling for the capacity-planner tools.

Exit contract used by every command: 0 clean, 1 findings, 2 unusable input.
"""

import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


class InputError(Exception):
    """Raised when the input file cannot be used; reported on one line, exit 2."""


def load_json_object(path: str) -> Dict[str, Any]:
    """Read a JSON file that must contain an object."""
    p = Path(path)
    if not p.is_file():
        raise InputError(f"input file not found: {path}")
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc})")
    if not isinstance(data, dict):
        raise InputError(f"{path} must hold a JSON object, found {type(data).__name__}")
    return data


def number(value: Any, label: str, low: Optional[float] = None, high: Optional[float] = None,
           low_open: bool = False) -> float:
    """Return value as a finite float within bounds or raise InputError naming the field."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a number, found {json.dumps(value)}")
    v = float(value)
    if not math.isfinite(v):
        raise InputError(f"{label} must be a finite number")
    if low is not None and (v <= low if low_open else v < low):
        raise InputError(f"{label} must be {'>' if low_open else '>='} {low:g}, found {v:g}")
    if high is not None and v > high:
        raise InputError(f"{label} must be <= {high:g}, found {v:g}")
    return v


def need(obj: Dict[str, Any], key: str, where: str) -> Any:
    """Return obj[key] or raise InputError saying exactly which field is missing."""
    if key not in obj or obj[key] is None:
        raise InputError(f"{where}: required field '{key}' is missing")
    return obj[key]


def need_list(data: Dict[str, Any], key: str) -> List[Dict[str, Any]]:
    """Return a non-empty list of objects stored under key."""
    items = need(data, key, "input")
    if not isinstance(items, list) or not items:
        raise InputError(f"'{key}' must be a non-empty array")
    for i, item in enumerate(items):
        if not isinstance(item, dict):
            raise InputError(f"{key}[{i}] must be an object, found {json.dumps(item)[:40]}")
    return items


def verdict(count: int) -> str:
    """Return the one-line verdict for a finding count."""
    if count == 0:
        return "PASS: no findings"
    return f"FIX {count} finding{'s' if count != 1 else ''}"


def run(main_fn) -> None:
    """Run main_fn (returns an exit code); InputError becomes one line on stderr and exit 2."""
    try:
        code = main_fn()
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        code = 2
    sys.exit(code)
