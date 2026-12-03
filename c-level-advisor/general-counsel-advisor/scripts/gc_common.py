"""Shared helpers for the general-counsel-advisor tools (library, not a command)."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_object(path: str, list_key: str) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError(f"{path}: top level must be a JSON object with a '{list_key}' array")
    rows = data.get(list_key)
    if not isinstance(rows, list) or not rows:
        raise InputError(f"{path}: '{list_key}' must be a non-empty array")
    if not all(isinstance(r, dict) for r in rows):
        raise InputError(f"{path}: every entry in '{list_key}' must be an object")
    return data


def parse_date(s: Any) -> date | None:
    if not isinstance(s, str):
        return None
    try:
        return datetime.strptime(s.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def resolve_as_of(data: dict[str, Any], notes: list[str]) -> date:
    d = parse_date(data.get("as_of"))
    if d:
        return d
    today = date.today()
    notes.append(f"as_of missing or not YYYY-MM-DD; used today's date {today.isoformat()}")
    return today


def as_int(v: Any, lo: int, hi: int) -> int | None:
    if isinstance(v, bool):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        return None
    return n if lo <= n <= hi else None


def finding(rule: str, quote: str, threshold: str, fix: str, severity: str = "high", ref: str = "") -> dict[str, str]:
    return {"id": ref, "severity": severity, "rule": rule, "quote": quote,
            "threshold": threshold, "fix": fix}


def render_findings(findings: list[dict[str, str]]) -> list[str]:
    out = []
    for i, f in enumerate(findings, 1):
        out.append(f"{i}. [{f['severity']}] {f['id']} {f['rule']}".replace("  ", " "))
        out.append(f"   input: {f['quote']}")
        out.append(f"   rule: {f['threshold']}")
        out.append(f"   fix: {f['fix']}")
    return out


def finish(args_format: str, report: dict[str, Any], text: str, output: str | None) -> int:
    out = json.dumps(report, indent=2) if args_format == "json" else text
    if output:
        Path(output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {output}", file=sys.stderr)
    else:
        print(out)
    return 1 if report["findings"] else 0


def add_common_args(p, input_help: str) -> None:
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help=input_help)
    p.add_argument("--input", dest="input_opt", help=input_help)
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")


def resolve_args(args) -> tuple[str | None, str]:
    path = args.input_opt or args.input_pos
    fmt = "json" if args.json else ("json" if args.format == "json" else "text")
    return path, fmt


def next_actions(findings: list[dict[str, str]], limit: int = 3) -> list[str]:
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    ranked = sorted(findings, key=lambda f: order.get(f["severity"], 9))
    return [f"{f['id']} {f['fix']}".strip() for f in ranked[:limit]]
