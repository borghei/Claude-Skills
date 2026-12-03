"""Shared input handling for the vpe-advisor tools (library module, not a command).

Exit-code contract used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_object(path: str) -> dict[str, Any]:
    """Read a JSON object from a file path or '-' for stdin."""
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty; expected a JSON object (see assets/ for samples)")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError(f"{path} must contain a JSON object, got {type(data).__name__}")
    return data


def number(d: dict[str, Any], key: str, where: str, lo: float | None = None,
           hi: float | None = None) -> float | None:
    """Return a float, or None when the key is absent/null. Wrong type or range raises."""
    v = d.get(key)
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{where}{key}: expected a number, got {v!r}")
    if lo is not None and v < lo:
        raise InputError(f"{where}{key}: {v} is below the minimum {lo}")
    if hi is not None and v > hi:
        raise InputError(f"{where}{key}: {v} is above the maximum {hi}")
    return float(v)


def boolean(d: dict[str, Any], key: str, where: str) -> bool | None:
    v = d.get(key)
    if v is None:
        return None
    if not isinstance(v, bool):
        raise InputError(f"{where}{key}: expected true or false, got {v!r}")
    return v


def fmt(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def add_common_args(p: argparse.ArgumentParser, what: str) -> None:
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help=f"JSON file of {what} ('-' for stdin)")
    p.add_argument("--input", dest="input_opt", help="same as the positional INPUT")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; 'markdown' is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")


def input_path(args: argparse.Namespace) -> str:
    path = args.input_opt or args.input_pos
    if not path:
        raise InputError("no input given; pass a JSON file (see assets/ for samples)")
    return path


def emit(args: argparse.Namespace, text: str, data: dict[str, Any]) -> None:
    out = json.dumps(data, indent=2) if (args.json or args.format == "json") else text
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
