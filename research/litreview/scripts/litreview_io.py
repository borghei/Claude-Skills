"""Shared input/output helpers for the litreview tools (library module, not a command)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


class BadInput(Exception):
    """Unusable input: the tool prints one line and exits 2."""


def make_parser(doc: str, description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description, epilog=doc,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", nargs="?", help="JSON file (or use --input)")
    p.add_argument("--input", dest="input_opt", help="JSON file; '-' reads stdin")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default), json; markdown is an alias of text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")
    return p


def input_path(args: argparse.Namespace) -> str:
    path = args.input_opt or args.input
    if not path:
        raise BadInput("no input given; pass a JSON file (see --help for the schema)")
    return path


def read_failed(path: str, err: Exception) -> BadInput:
    return BadInput(f"cannot read {path}: {err}")


def parse_object(raw: str, path: str) -> dict[str, Any]:
    if not raw.strip():
        raise BadInput(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise BadInput(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise BadInput(f"{path} must contain a JSON object, got {type(data).__name__}")
    return data


def emit(args: argparse.Namespace, report: dict[str, Any], text: str) -> None:
    out = json.dumps(report, indent=2, ensure_ascii=False) \
        if (args.json or args.format == "json") else text
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            raise BadInput(f"cannot write {args.output}: {e}")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)


def run(main_fn) -> int:
    try:
        return main_fn()
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
