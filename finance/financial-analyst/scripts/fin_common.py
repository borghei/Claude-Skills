#!/usr/bin/env python3
"""Shared helpers for the financial-analyst tools (library, not a command).

Exit codes used by every tool: 0 clean, 1 findings, 2 unusable input.
"""

import json
import math
import sys


class InputError(Exception):
    """Raised when the input cannot be used; the tool prints it and exits 2."""


def load_json(path, section=None):
    """Read a JSON object from a path ('-' for stdin).

    If `section` is given and the file is a bundle with that key (as in
    assets/sample_financial_data.json), the nested object is returned.
    """
    try:
        if path == "-":
            raw = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8") as fh:
                raw = fh.read()
    except OSError as exc:
        raise InputError(f"cannot read '{path}': {exc.strerror or exc}")
    except UnicodeDecodeError:
        raise InputError(f"'{path}' is not UTF-8 text")
    if not raw.strip():
        raise InputError(f"'{path}' is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in '{path}': {exc}")
    if not isinstance(data, dict):
        raise InputError("top-level JSON must be an object, got " + type(data).__name__)
    if section and isinstance(data.get(section), dict):
        data = data[section]
    if not data:
        raise InputError("input object is empty")
    return data


def num(obj, key, problems, label=None):
    """Return obj[key] as a float, or None. Records why in `problems`."""
    label = label or key
    if not isinstance(obj, dict) or key not in obj or obj[key] is None:
        problems.append(f"{label}: missing")
        return None
    v = obj[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        problems.append(f"{label}: not a number ({v!r})")
        return None
    return float(v)


def money(v):
    if v is None or v == float("inf"):
        return "n/a"
    s = "-" if v < 0 else ""
    a = abs(v)
    if a >= 1e9:
        return f"{s}${a / 1e9:,.2f}B"
    if a >= 1e6:
        return f"{s}${a / 1e6:,.2f}M"
    if a >= 1e3:
        return f"{s}${a / 1e3:,.1f}K"
    return f"{s}${a:,.2f}"


def sanitize(obj):
    """Make results JSON-safe (inf/nan become null)."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    return obj


def verdict_line(findings):
    n = len(findings)
    return "PASS" if not n else f"FIX {n} issue{'s' if n != 1 else ''}"


def top_actions(findings, n=3):
    """Findings carry `impact` (sortable number); return up to n fix strings."""
    ranked = sorted(findings, key=lambda f: -f.get("impact", 0))
    return [f["fix"] for f in ranked[:n]]


def render_findings(findings):
    """Text block: one entry per finding plus the ranked next actions."""
    lines = []
    if findings:
        lines.append("\nFINDINGS")
        for i, f in enumerate(findings, 1):
            lines.append(f"  {i}. [{f['rule']}] {f['evidence']}")
            lines.append(f"     Threshold: {f['threshold']}")
            lines.append(f"     Fix: {f['fix']}")
        lines.append("\nNEXT ACTIONS (by impact)")
        for i, a in enumerate(top_actions(findings), 1):
            lines.append(f"  {i}. {a}")
    return "\n".join(lines)


def finish(result, findings, fmt, text):
    """Print text or JSON and return the exit code (0 or 1)."""
    result["verdict"] = verdict_line(findings)
    result["findings"] = findings
    result["next_actions"] = top_actions(findings)
    if fmt == "json":
        print(json.dumps(sanitize(result), indent=2))
    else:
        print(text + render_findings(findings) + "\n\n" + result["verdict"])
    return 1 if findings else 0
