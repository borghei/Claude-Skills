"""Shared helpers for the product-analytics tools (library module, not a command)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


class Unusable(Exception):
    """Input is missing, unreadable, empty or the wrong shape (exit 2)."""


def build_parser(description: str, epilog: str = "") -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description, epilog=epilog,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input_pos", nargs="?", metavar="INPUT",
                   help="JSON file ('-' reads stdin); same as --input")
    p.add_argument("--input", dest="input_opt", help="JSON file ('-' reads stdin)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                   help="text (default; 'markdown' is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")
    return p


def load_json(args: argparse.Namespace) -> Any:
    path = args.input_opt or args.input_pos
    if not path:
        raise Unusable("no input given; pass a JSON file (see --help for the schema)")
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Unusable(f"cannot read {path}: {e}")
    if not raw.strip():
        raise Unusable(f"{path} is empty")
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise Unusable(f"{path} is not valid JSON: {e}")


def is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def finding(severity: str, where: str, quote: str, rule: str, fix: str,
            threshold: str = "") -> dict[str, str]:
    return {"severity": severity, "where": where, "quote": quote,
            "rule": rule, "threshold": threshold, "fix": fix}


def verdict_line(findings: list[dict[str, str]]) -> tuple[str, int]:
    n = sum(1 for f in findings if f["severity"] in ("fail", "warn"))
    return ("PASS", 0) if n == 0 else (f"FIX {n} issue{'s' if n != 1 else ''}", 1)


def findings_text(findings: list[dict[str, str]]) -> list[str]:
    order = {"fail": 0, "warn": 1, "info": 2}
    out = []
    for i, f in enumerate(sorted(findings, key=lambda f: order.get(f["severity"], 9)), 1):
        out.append(f"{i}. [{f['severity']}] {f['where']}: {f['quote']}")
        out.append(f"   rule: {f['rule']}" + (f" ({f['threshold']})" if f["threshold"] else ""))
        out.append(f"   fix: {f['fix']}")
    return out


def run(main_fn) -> None:
    try:
        sys.exit(main_fn())
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    except BrokenPipeError:
        sys.exit(0)


def emit(args: argparse.Namespace, report: dict[str, Any], text: str) -> None:
    out = json.dumps(report, indent=2, ensure_ascii=False) if (
        args.json or args.format == "json") else text
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            raise Unusable(f"cannot write {args.output}: {e}")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
