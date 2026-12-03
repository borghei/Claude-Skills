#!/usr/bin/env python3
"""
swot_scorer.py - Audit a SWOT for completeness, evidence quality and TOWS
follow-through. Every finding quotes the input item, names the rule and gives a
concrete fix. There is no score: the verdict is PASS or FIX n issues.

Stdlib only.

Usage:
    python3 swot_scorer.py swot.json
    python3 swot_scorer.py --input swot.json --format json

Exit codes: 0 clean, 1 findings to act on, 2 unusable input.

Input schema:
{
  "swot_scope": "Acme entering European compliance market",
  "as_of": "2026-05-27",
  "strengths":     [{"text": "...", "evidence": "..."}],
  "weaknesses":    [{"text": "...", "evidence": "..."}],
  "opportunities": [{"text": "...", "evidence": "...", "trigger": "...",
                     "time_window_months": 12, "size_estimate": "..."}],
  "threats":       [{"text": "...", "evidence": "...", "likelihood": 1-5,
                     "severity": 1-5, "mitigation": "..."}],
  "tows_actions":  [{"type": "SO|ST|WO|WT", "action": "...", "priority": "high|medium|low"}]
}
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

# Internal heuristic list of empty phrases (not an external benchmark).
GENERIC_TERMS = [
    "great team", "great product", "strong brand", "innovative", "cutting-edge",
    "best-in-class", "competition", "ai", "growing market", "globalization",
    "globalisation", "market is huge", "world-class",
]
SHORT_ITEM_WORDS = 6  # heuristic: short items made of buzzwords are generic
QUADRANTS = ["strengths", "weaknesses", "opportunities", "threats"]
RANK = {"fail": 0, "warn": 1, "info": 2}


class InputError(Exception):
    pass


def generic_hits(text: str) -> list[str]:
    t = text.lower()
    short = len(t.split()) <= SHORT_ITEM_WORDS
    hits = []
    for g in GENERIC_TERMS:
        if g in ("ai", "competition") and not short:
            continue
        if re.search(r"(?<![\w-])" + re.escape(g) + r"(?![\w-])", t):
            hits.append(g)
    return hits


def finding(sev, block, quote, rule, fix):
    return {"severity": sev, "block": block, "quote": quote, "rule": rule, "fix": fix}


def q(item: dict) -> str:
    return str(item.get("text", "")).strip()[:80] or "(blank text)"


def to_rating(v: Any, quote: str, field: str) -> int | None:
    if v in (None, "", 0):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise InputError(f"{field} must be an integer 1-5, got {v!r} on item '{quote}'")
    if not 1 <= n <= 5:
        raise InputError(f"{field} must be 1-5, got {n} on item '{quote}'")
    return n


def audit(swot: dict[str, Any]) -> list[dict]:
    f: list[dict] = []
    scope = str(swot.get("swot_scope") or "").strip()
    if not scope:
        f.append(finding("fail", "scope", "(none)", "A SWOT answers one decision; scope is required",
                         'Add "swot_scope": one sentence naming the decision, e.g. "Acme entering the German mid-market in 2027"'))
    elif len(scope) < 20:
        f.append(finding("warn", "scope", scope, "Scope under 20 characters is rarely a decision (internal heuristic)",
                         f'Rewrite "{scope}" as who, what, where and when'))
    for name in QUADRANTS:
        items = swot.get(name) or []
        if not items:
            f.append(finding("fail", name, "(empty)", f"{name} has no items",
                             f"List 3-6 {name} with evidence"
                             + ("; every organisation has real weaknesses, none listed suggests low candour" if name == "weaknesses" else "")))
            continue
        if name == "strengths" and len(items) > 10:
            f.append(finding("warn", name, f"{len(items)} items", "More than 10 strengths dilutes focus (internal heuristic)",
                             "Keep the 5-6 that a buyer would pay for; move the rest to notes"))
        for it in items:
            quote = q(it)
            hits = generic_hits(str(it.get("text", "")))
            if hits:
                f.append(finding("warn", name, quote, f"Generic phrase: {', '.join(hits)}",
                                 "Replace with a measurable fact, e.g. a number, date, named customer or competitor comparison"))
            if name in ("strengths", "weaknesses", "opportunities", "threats") and not str(it.get("evidence") or "").strip():
                f.append(finding("warn", name, quote, "Item has no evidence",
                                 'Add "evidence": the data point, source and date behind this item'))
            if name == "opportunities":
                if not str(it.get("trigger") or "").strip():
                    f.append(finding("warn", name, quote, "Opportunity has no trigger",
                                     'Add "trigger": what changed that creates this opportunity'))
                if not it.get("time_window_months"):
                    f.append(finding("info", name, quote, "No time window",
                                     'Add "time_window_months": how long the opening lasts'))
                if not str(it.get("size_estimate") or "").strip():
                    f.append(finding("info", name, quote, "No size estimate",
                                     'Add "size_estimate": accounts, revenue or users, with its source'))
            if name == "threats":
                if to_rating(it.get("likelihood"), quote, "likelihood") is None:
                    f.append(finding("warn", name, quote, "Threat has no likelihood",
                                     'Add "likelihood" 1-5 (1 rare, 5 near certain)'))
                if to_rating(it.get("severity"), quote, "severity") is None:
                    f.append(finding("warn", name, quote, "Threat has no severity",
                                     'Add "severity" 1-5 (1 minor, 5 existential)'))
                if not str(it.get("mitigation") or "").strip():
                    f.append(finding("info", name, quote, "No mitigation",
                                     'Add "mitigation": the action that lowers likelihood or severity'))
    s_n, w_n = len(swot.get("strengths") or []), len(swot.get("weaknesses") or [])
    if 0 < w_n < 3:
        f.append(finding("warn", "weaknesses", f"{w_n} weakness(es)", "Fewer than 3 weaknesses (internal heuristic)",
                         "Add the weaknesses a competitor or customer would name first"))
    if s_n >= 6 and w_n <= 2:
        f.append(finding("warn", "weaknesses", f"{s_n} strengths vs {w_n} weaknesses",
                         "Strong asymmetry suggests bias (internal heuristic)", "Interview someone outside the team for the weaknesses"))
    actions = swot.get("tows_actions") or []
    if not actions:
        f.append(finding("warn", "tows", "(none)", "A SWOT without TOWS actions produces no decision",
                         'Add "tows_actions": at least one SO, WO, ST and WT move, 2-3 marked "high"'))
    else:
        present = {str(a.get("type", "")).upper() for a in actions}
        missing = sorted({"SO", "ST", "WO", "WT"} - present)
        if missing:
            f.append(finding("info", "tows", ", ".join(missing), "TOWS cells with no action",
                             f"Add one action for each of: {', '.join(missing)}"))
        high = sum(1 for a in actions if str(a.get("priority") or "").lower() == "high")
        if high == 0:
            f.append(finding("warn", "tows", f"{len(actions)} actions, 0 high", "No high-priority action",
                             'Mark the 2-3 actions to start first with "priority": "high"'))
        elif high > 5:
            f.append(finding("warn", "tows", f"{high} high-priority actions", "More than 5 high priorities is no priority (internal heuristic)",
                             "Demote all but the top 3"))
    f.sort(key=lambda x: RANK[x["severity"]])
    return f


def validate(swot: Any) -> None:
    if not isinstance(swot, dict):
        raise InputError("top level must be a JSON object (see the schema in --help)")
    if not any(swot.get(k) for k in QUADRANTS + ["swot_scope", "tows_actions"]):
        raise InputError("empty SWOT: no scope, quadrants or TOWS actions found")
    for k in QUADRANTS + ["tows_actions"]:
        v = swot.get(k)
        if v is not None and (not isinstance(v, list) or not all(isinstance(i, dict) for i in v)):
            raise InputError(f'"{k}" must be a list of objects, e.g. [{{"text": "..."}}]')


def verdict(findings: list[dict]) -> tuple[str, int]:
    act = [x for x in findings if x["severity"] in ("fail", "warn")]
    return (f"FIX {len(act)} issues", 1) if act else ("PASS", 0)


def next_actions(findings: list[dict]) -> list[str]:
    return [f'{x["block"]}: {x["fix"]}' for x in findings if x["severity"] in ("fail", "warn")][:3]


def render_text(swot, findings, v) -> str:
    lines = ["# SWOT Audit", "",
             f"Scope: {swot.get('swot_scope') or '(none)'}",
             "Read: " + ", ".join(f"{k} {len(swot.get(k) or [])}" for k in QUADRANTS + ["tows_actions"]), ""]
    if findings:
        lines += ["## Findings", ""]
        for x in findings:
            lines.append(f'- [{x["severity"]}] {x["block"]}: "{x["quote"]}" - {x["rule"]}. Fix: {x["fix"]}')
        lines.append("")
    na = next_actions(findings)
    if na:
        lines += ["## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(na, 1)] + [""]
    lines.append(v)
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit a SWOT for completeness, evidence and TOWS",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("path", nargs="?", help="JSON SWOT file")
    p.add_argument("--input", help="JSON SWOT file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to this file instead of stdout")
    a = p.parse_args()
    path = a.input or a.path
    if not path:
        print("error: give a SWOT JSON file (positional or --input)", file=sys.stderr)
        return 2
    try:
        swot = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    try:
        validate(swot)
        findings = audit(swot)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    v, code = verdict(findings)
    if a.json or a.format == "json":
        out = json.dumps({"verdict": v, "scope": swot.get("swot_scope", ""), "as_of": swot.get("as_of", ""),
                          "read": {k: len(swot.get(k) or []) for k in QUADRANTS + ["tows_actions"]},
                          "findings": findings, "next_actions": next_actions(findings)}, indent=2)
    else:
        out = render_text(swot, findings, v)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return code


if __name__ == "__main__":
    sys.exit(main())
