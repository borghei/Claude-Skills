"""Shared helpers for the CHRO advisor tools: input loading, CLI, output."""
import argparse
import json
import sys


class Unusable(Exception):
    """Input is missing, unreadable, empty or the wrong shape (exit 2)."""


def build_parser(description, input_help):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help=input_help)
    p.add_argument("--input", "-i", dest="input_opt", help="same as positional INPUT")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    return p


def load_json(args, key):
    path = args.input_opt or args.input_pos
    if not path:
        raise Unusable("no input file given (pass a JSON file; see SKILL.md for the shape)")
    try:
        with open(path, encoding="utf-8") as f:
            raw = f.read()
    except OSError as e:
        raise Unusable(f"cannot read {path}: {e.strerror}")
    except UnicodeDecodeError:
        raise Unusable(f"{path} is not UTF-8 text")
    if not raw.strip():
        raise Unusable(f"{path} is empty")
    try:
        data = json.loads(raw)
    except ValueError as e:
        raise Unusable(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise Unusable(f"{path}: expected a JSON object with a non-empty '{key}'")
    if key in data and isinstance(data[key], (list, dict)) and not data[key]:
        raise Unusable(f"{path}: '{key}' is empty; nothing to analyse")
    if not isinstance(data.get(key), (list, dict)):
        raise Unusable(f"{path}: expected a JSON object with a non-empty '{key}'")
    return data


def num(v):
    """Return a float for real numbers (not bool/str), else None."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


def run(main_fn):
    try:
        sys.exit(main_fn())
    except Unusable as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)


def emit(args, result, text):
    if args.format == "json" or args.json:
        print(json.dumps(result, indent=2))
    else:
        print(text)
    return 1 if result["findings"] else 0
