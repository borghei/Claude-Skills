#!/usr/bin/env python3
"""Shared helpers for the referral-program tools: input loading, field checks, exit codes.

Exit codes used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

import json
import sys


class BadInput(Exception):
    """Raised when the input cannot be used; the message is printed as one line."""


def load_json(path) -> dict:
    if not path:
        raise BadInput("no input: pass a JSON file path (or '-' for stdin)")
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8") as fh:
                raw = fh.read()
    except OSError as exc:
        raise BadInput(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError:
        raise BadInput(f"{path} is not UTF-8 text")
    if not raw.strip():
        raise BadInput(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise BadInput(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not data:
        raise BadInput(f"{path} must be a non-empty JSON object")
    return data


def number(section, key, label, lo=None, hi=None, required=True, missing=None):
    """Read a numeric field. Returns None when absent (recorded in `missing`);
    raises BadInput when present but not a number or out of range."""
    if not isinstance(section, dict) or key not in section or section[key] is None:
        if required and missing is not None:
            missing.append(label)
        return None
    v = section[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise BadInput(f"{label} must be a number, got {v!r}")
    if lo is not None and v < lo:
        raise BadInput(f"{label} must be >= {lo}, got {v}")
    if hi is not None and v > hi:
        raise BadInput(f"{label} must be <= {hi}, got {v}")
    return float(v)


def section(data, key):
    s = data.get(key, {})
    if s is None:
        return {}
    if not isinstance(s, dict):
        raise BadInput(f"'{key}' must be a JSON object")
    return s


def finding(rule, quoted, threshold, fix, source="internal heuristic"):
    return {"rule": rule, "input": quoted, "threshold": threshold, "source": source, "fix": fix}


def verdict_for(findings, missing=()):
    if findings:
        return f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return "PASS" + (f" (not assessed: {', '.join(missing)})" if missing else "")


def render_findings(result):
    lines = []
    if result["findings"]:
        lines.append("FINDINGS")
        for i, f in enumerate(result["findings"], 1):
            lines.append(f"  {i}. [{f['rule']}] {f['input']}")
            lines.append(f"     threshold: {f['threshold']} ({f['source']})")
            lines.append(f"     fix: {f['fix']}")
    if result["next_actions"]:
        lines.append("NEXT ACTIONS")
        for i, a in enumerate(result["next_actions"], 1):
            lines.append(f"  {i}. {a}")
    if result["missing"]:
        lines.append("NOT ASSESSED (field missing from input): " + ", ".join(result["missing"]))
    return lines


def run(path, fmt, analyze, format_text):
    try:
        data = load_json(path)
        result = analyze(data)
    except BadInput as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result))
    return 1 if result["findings"] else 0
