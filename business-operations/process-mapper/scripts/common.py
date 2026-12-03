"""Shared input loading, validation and reporting helpers for the process-mapper tools.

Exit codes used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional


class InputError(Exception):
    """Raised when the input file is missing, unreadable, empty or the wrong shape."""


def build_parser(description: str, sample: str) -> argparse.ArgumentParser:
    """Create the standard command line: positional or --input, --format, legacy --json."""
    p = argparse.ArgumentParser(description=description)
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help=f"JSON input file (see assets/{sample})")
    p.add_argument("--input", dest="input_opt", help="same as the positional INPUT")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    return p


def load_json(args: argparse.Namespace) -> Dict[str, Any]:
    """Read the input JSON object named on the command line."""
    path = args.input_opt or args.input_pos
    if not path:
        raise InputError("no input file given (pass a JSON file path)")
    try:
        raw = Path(path).read_text(encoding="utf-8")
    except FileNotFoundError:
        raise InputError(f"input file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc})")
    if not isinstance(data, dict):
        raise InputError(f"{path} must contain a JSON object, not {type(data).__name__}")
    return data


def num(rec: Dict[str, Any], key: str, label: str, lo: float = 0.0, hi: Optional[float] = None,
        hi_exclusive: bool = False, required: bool = True) -> Optional[float]:
    """Return a numeric field, raising InputError naming the record when it is missing or invalid."""
    if key not in rec or rec[key] is None:
        if required:
            raise InputError(f"{label} is missing '{key}' (missing data is not assumed to be zero)")
        return None
    v = rec[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{label} has '{key}' = {v!r}; expected a number")
    if v < lo:
        raise InputError(f"{label} has '{key}' = {v}; must be >= {lo:g}")
    if hi is not None and (v >= hi if hi_exclusive else v > hi):
        raise InputError(f"{label} has '{key}' = {v}; must be {'<' if hi_exclusive else '<='} {hi:g}")
    return float(v)


def text(rec: Dict[str, Any], key: str, label: str) -> str:
    """Return a required non-empty string field."""
    v = rec.get(key)
    if not isinstance(v, str) or not v.strip():
        raise InputError(f"{label} is missing '{key}'")
    return v.strip()


def steps_of(data: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return the validated step list: non-empty, dict records, unique ids."""
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        raise InputError("input needs a non-empty 'steps' array")
    ids = []
    for i, s in enumerate(steps):
        if not isinstance(s, dict):
            raise InputError(f"steps[{i}] must be an object")
        ids.append(text(s, "id", f"steps[{i}]"))
    dupes = sorted({x for x in ids if ids.count(x) > 1})
    if dupes:
        raise InputError(f"step ids must be unique; repeated: {', '.join(dupes)}")
    return steps


def finding(rule: str, quote: str, fix: str, impact: float) -> Dict[str, Any]:
    """Build one finding: rule, the quoted input values, the fix, and a ranking weight."""
    return {"rule": rule, "quote": quote, "fix": fix, "impact": round(impact, 1)}


def next_actions(findings: List[Dict[str, Any]]) -> List[str]:
    """At most three fixes, highest impact first."""
    ranked = sorted(findings, key=lambda f: -f["impact"])
    seen: List[str] = []
    for f in ranked:
        if f["fix"] not in seen:
            seen.append(f["fix"])
        if len(seen) == 3:
            break
    return seen


def verdict(findings: List[Dict[str, Any]]) -> str:
    """One verdict line."""
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def print_findings(findings: List[Dict[str, Any]]) -> None:
    """Print findings with quote, rule and fix, then the ranked next actions and verdict."""
    if findings:
        print("\nFINDINGS")
        for i, f in enumerate(findings, 1):
            print(f"{i}. [{f['rule']}] {f['quote']}")
            print(f"   Fix: {f['fix']}")
        print("\nNEXT ACTIONS (ranked by impact)")
        for i, a in enumerate(next_actions(findings), 1):
            print(f"{i}. {a}")
    print(f"\n{verdict(findings)}")


def md_table(headers: List[str], rows: List[List[Any]]) -> str:
    """Render a markdown table."""
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |")
    return "\n".join(out)


def run(analyse, render, args: argparse.Namespace) -> int:
    """Load, analyse, print; return the exit code (0 clean, 1 findings, 2 unusable input)."""
    try:
        result = analyse(load_json(args))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        result["verdict"] = verdict(result["findings"])
        result["next_actions"] = next_actions(result["findings"])
        print(json.dumps(result, indent=2))
    else:
        render(result)
    return 1 if result["findings"] else 0
