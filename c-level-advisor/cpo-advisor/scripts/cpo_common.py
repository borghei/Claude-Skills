#!/usr/bin/env python3
"""Shared helpers for the CPO advisor tools (library module, not a command).

Exit codes used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

import json
import sys


class InputError(Exception):
    """Unusable input: reported as one line, exit 2."""


def load_json_object(path):
    try:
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
        raise InputError(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict):
        raise InputError(f"{path} must be a JSON object, got {type(data).__name__}")
    return data


def number(value, label, lo=None, hi=None):
    """Return value as float or raise InputError. Booleans and strings are rejected."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label} must be a number, got {value!r}")
    if lo is not None and value < lo:
        raise InputError(f"{label} = {value} is below the allowed minimum {lo}")
    if hi is not None and value > hi:
        raise InputError(f"{label} = {value} is above the allowed maximum {hi}")
    return value


def add_common_args(parser, what):
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help=f"path to {what} (JSON)")
    parser.add_argument("--input", dest="input_opt", help="same as the positional INPUT")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")


def resolve_input(args, parser):
    path = args.input_opt or args.input_pos
    if not path:
        parser.error("an input file is required (positional INPUT or --input)")
    return path


def run(parser, analyze, render):
    """Common main(): parse, analyze, print, exit 0/1/2."""
    args = parser.parse_args()
    path = resolve_input(args, parser)
    fmt = "json" if args.json else args.format
    try:
        data = load_json_object(path)
        result = analyze(data, args)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    sys.exit(1 if result["findings"] else 0)
