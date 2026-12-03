#!/usr/bin/env python3
"""Shared helpers for the COO advisor tools: input loading, exit codes, output."""

import argparse
import json
import sys


class BadInput(Exception):
    """Raised for unusable input; the tool prints one line and exits 2."""


def build_parser(description, input_help):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help=input_help)
    p.add_argument("--input", dest="input_opt", help="same as the positional INPUT")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    return p


def load_json_object(args):
    path = args.input_opt or args.input_pos
    if not path:
        raise BadInput("no input file given (pass a JSON file as INPUT or --input)")
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise BadInput(f"cannot read {path}: {e}")
    if not raw.strip():
        raise BadInput(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise BadInput(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise BadInput(f"{path} must contain a JSON object, got {type(data).__name__}")
    return data


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def run(args, analyze, render):
    """Load input, analyze, print, and return the exit code."""
    try:
        data = load_json_object(args)
        result = analyze(data)
    except BadInput as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    return 1 if result["findings"] else 0
