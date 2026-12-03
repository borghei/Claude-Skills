#!/usr/bin/env python3
"""icp_scorer.py - audit an ICP definition, or rank accounts against an ICP.

Stdlib only. Two modes (inferred from the input when --mode is omitted):
  validate  input has "dimensions": audit completeness, specificity, exclusions
  score     input has "accounts":   rank accounts on 0-3 ratings per criterion

Exit codes: 0 clean, 1 findings, 2 unusable input (message on stderr).
Text is the default; --format json for machines (--json and --format markdown
are accepted aliases).

Validate input:
{
  "icp_name": "Mid-market HR analytics",
  "dimensions": {
    "firmographics": {"defined": true, "specific": true, "exclusions": ["Under 200 employees"]},
    "tech_stack": {"defined": true, "signals": ["Workday", "BambooHR"]},
    "buyer_persona": {"defined": true, "title": "VP People reporting to the CFO"},
    "jtbd": {"defined": true, "statement": "Give the board an attrition view without spreadsheet work"},
    "existing_alternatives": {"defined": true, "list": ["Excel + analyst"]},
    "trigger_events": {"defined": true, "list": ["new VP People", "board ask"]},
    "budget_authority": {"defined": true, "level": "VP signs up to $60K"},
    "reachability": {"defined": true, "channels": ["LinkedIn"], "list_size": 1200}
  },
  "disqualification_criteria_present": true
}

Score input ("scoring_weights" optional; the default is a heuristic):
{
  "icp_name": "Mid-market HR analytics",
  "scoring_weights": {"industry_fit": 15, "size_fit": 15},
  "accounts": [{"name": "Acme", "industry_fit": 3, "size_fit": 2}]
}
Every criterion with a weight must be rated 0-3 on every account; a missing or
out-of-range rating is reported and the account is left unscored, never zero.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

REQUIRED_DIMENSIONS = [
    "firmographics", "tech_stack", "buyer_persona", "jtbd",
    "existing_alternatives", "trigger_events", "budget_authority", "reachability",
]
MIN_DEFINED = 6          # heuristic: fewer than six of eight dimensions is too thin to qualify on
MIN_LIST_SIZE = 200      # heuristic: below this an outbound motion runs out of accounts quickly
# Heuristic: phrases that describe nearly every company, so they exclude nobody.
VAGUE = ["innovative", "growth-minded", "growth minded", "forward-thinking", "forward thinking",
         "any company", "all companies", "all industries", "any industry", "any size",
         "companies that want", "companies that need", "better insights", "digital transformation"]
# Heuristic default weights (sum 100), used only when the input gives none.
DEFAULT_WEIGHTS = {
    "industry_fit": 15, "size_fit": 15, "geography": 10, "tech_stack_fit": 15,
    "buyer_role_match": 15, "trigger_event_present": 15, "budget_authority": 10, "timeline": 5,
}
BANDS = [(80, "strong"), (60, "workable"), (40, "marginal"), (0, "disqualify")]  # heuristic cut-offs


class InputError(Exception):
    pass


def finding(severity: str, component: str, quote: str, rule: str, fix: str) -> dict[str, str]:
    return {"severity": severity, "component": component, "quote": quote, "rule": rule, "fix": fix}


def _list(v: Any) -> list[str]:
    return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []


def _vague_hit(text: str) -> str | None:
    low = text.lower()
    return next((v for v in VAGUE if v in low), None)


# (field, kind, minimum words for text fields, what to write)
CONTENT = {
    "firmographics": ("exclusions", "list", "Add at least two exclusions, e.g. \"Under 200 employees\", \"Public sector\"."),
    "tech_stack": ("signals", "list", "List the tools a target already runs, e.g. \"Workday\", \"BambooHR\"."),
    "buyer_persona": ("title", "text", "Name the title and reporting line, e.g. \"VP People reporting to the CFO\"."),
    "jtbd": ("statement", "text", "Write the job as outcome plus constraint, e.g. \"Give the board an attrition view without a week of spreadsheet work\"."),
    "existing_alternatives": ("list", "list", "Name what buyers use today, e.g. \"Excel plus a part-time analyst\"."),
    "trigger_events": ("list", "list", "List dated events that start buying, e.g. \"new VP People hired\", \"HRIS migration\"."),
    "budget_authority": ("level", "text", "State who signs and up to what, e.g. \"VP signs up to $60K; CFO above\"."),
    "reachability": ("channels", "list", "Name channels you can actually reach them on, e.g. \"LinkedIn outbound\"."),
}


def validate_icp(state: dict[str, Any]) -> dict[str, Any]:
    dims = state.get("dimensions")
    if not isinstance(dims, dict) or not dims:
        raise InputError("validate mode needs a non-empty \"dimensions\" object (see --help)")
    findings: list[dict[str, str]] = []
    ok = 0
    for d in REQUIRED_DIMENSIONS:
        dd = dims.get(d)
        field, kind, fix = CONTENT[d]
        if not isinstance(dd, dict):
            findings.append(finding("fail", d, "(missing)", "all eight dimensions are required", f"Add \"{d}\". {fix}"))
            continue
        if not dd.get("defined"):
            findings.append(finding("fail", d, json.dumps(dd)[:80], "dimension not marked defined", f"Define \"{d}\" and set defined=true. {fix}"))
            continue
        raw = dd.get(field)
        value = _list(raw) if kind == "list" else (raw.strip() if isinstance(raw, str) else "")
        if not value:
            findings.append(finding("fail", d, f"defined=true but \"{field}\" is empty", "a defined dimension needs content", fix))
            continue
        text = " ".join(value) if isinstance(value, list) else value
        hit = _vague_hit(text)
        if hit:
            findings.append(finding("warn", d, text[:80], f"vague term \"{hit}\" excludes nobody (heuristic)", fix))
        elif kind == "text" and len(text.split()) < 3:
            findings.append(finding("warn", d, text, "fewer than 3 words is too thin to qualify on (heuristic)", fix))
        ok += 1

    firmo = dims.get("firmographics") if isinstance(dims.get("firmographics"), dict) else {}
    if firmo.get("defined") and not firmo.get("specific"):
        findings.append(finding("warn", "firmographics", "specific=false", "firmographics not marked specific",
                                "Replace ranges and sector labels with a size band, region and sector a BDR can filter on."))
    reach = dims.get("reachability") if isinstance(dims.get("reachability"), dict) else {}
    # list_size may sit under reachability (documented) or at the top level; check both for type.
    for where, holder in (("reachability.list_size", reach), ("list_size", state)):
        v = holder.get("list_size")
        if v is not None:
            try:
                if isinstance(v, bool):
                    raise ValueError
                int(v)
            except (TypeError, ValueError):
                raise InputError(f"{where} must be a number, got {v!r}")
    if reach.get("defined"):
        raw_size = reach.get("list_size", state.get("list_size"))
        try:
            size = int(raw_size or 0)
        except (TypeError, ValueError):
            raise InputError(f"reachability.list_size must be a number, got {raw_size!r}")
        if size == 0:
            findings.append(finding("warn", "reachability", "list_size missing", "no addressable list size",
                                    "Count matching accounts in your data source and set list_size."))
        elif size < MIN_LIST_SIZE:
            findings.append(finding("warn", "reachability", f"list_size={size}",
                                    f"under {MIN_LIST_SIZE} accounts is thin for outbound (heuristic)",
                                    "Widen the size band or region, or plan a non-outbound channel."))
    if not state.get("disqualification_criteria_present"):
        findings.append(finding("warn", "(icp)", "disqualification_criteria_present=false",
                                "an ICP that excludes nobody is not an ICP",
                                "Write three accounts you would refuse (size, sector, stack) and set the flag."))
    if ok < MIN_DEFINED:
        findings.append(finding("fail", "(icp)", f"{ok}/8 dimensions defined with content",
                                f"fewer than {MIN_DEFINED} of 8 (heuristic)", "Fill the failing dimensions above first."))

    sev = {"fail": 0, "warn": 0}
    for f in findings:
        sev[f["severity"]] += 1
    order = {"fail": 0, "warn": 1}
    findings.sort(key=lambda f: order[f["severity"]])
    return {"icp_name": state.get("icp_name", ""), "mode": "validate", "read": {"dimensions_present": len(dims)},
            "dimensions_with_content": ok, "dimensions_required": len(REQUIRED_DIMENSIONS),
            "severity_counts": sev, "findings": findings}


def band_for(score: float) -> str:
    return next(name for cut, name in BANDS if score >= cut)


def score_accounts(state: dict[str, Any]) -> dict[str, Any]:
    accounts = state.get("accounts")
    if not isinstance(accounts, list) or not accounts:
        raise InputError("score mode needs a non-empty \"accounts\" list (see --help)")
    given = state.get("scoring_weights")
    if given is not None and (not isinstance(given, dict) or not given):
        raise InputError("\"scoring_weights\" must be a non-empty object")
    raw_w = given if given is not None else DEFAULT_WEIGHTS
    unknown = [k for k in raw_w if k not in DEFAULT_WEIGHTS]
    if unknown:
        raise InputError(f"unknown scoring_weights key(s) {unknown}; valid criteria: {', '.join(DEFAULT_WEIGHTS)}")
    if any(isinstance(v, bool) for v in raw_w.values()):
        raise InputError("\"scoring_weights\" values must be numbers, not true/false")
    try:
        raw_w = {k: float(v) for k, v in raw_w.items()}
    except (TypeError, ValueError):
        raise InputError("\"scoring_weights\" values must be numbers")
    if any(v < 0 for v in raw_w.values()) or sum(raw_w.values()) <= 0:
        raise InputError("\"scoring_weights\" must be non-negative and sum above zero")
    total_w = sum(raw_w.values())
    weights = {k: v / total_w * 100 for k, v in raw_w.items()}

    findings: list[dict[str, str]] = []
    scored: list[dict[str, Any]] = []
    for i, acc in enumerate(accounts, 1):
        if not isinstance(acc, dict):
            raise InputError(f"accounts[{i}] must be an object")
        name = str(acc.get("name") or "").strip()
        label = name or f"(account #{i})"
        if not name:
            findings.append(finding("warn", label, "name missing", "every account needs a name", "Add a \"name\" so the ranking is traceable."))
        total, bad = 0.0, []
        for dim, w in weights.items():
            v = acc.get(dim)
            if v is None:
                bad.append(dim)
                findings.append(finding("fail", label, f"{dim}: (missing)", "every weighted criterion needs a 0-3 rating",
                                        f"Rate {dim} 0-3 for {label}; missing is not zero."))
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or v not in (0, 1, 2, 3):
                bad.append(dim)
                findings.append(finding("fail", label, f"{dim}: {v!r}", "rating must be 0, 1, 2 or 3",
                                        f"Replace {v!r} with 0-3 for {dim}."))
            else:
                total += w * v / 3
        if bad:
            scored.append({"name": label, "score": None, "band": "unscored", "unrated": bad})
        else:
            scored.append({"name": label, "score": round(total, 1), "band": band_for(total)})
    scored.sort(key=lambda a: (a["score"] is None, -(a["score"] or 0)))
    counts = {n: 0 for _, n in BANDS}
    counts["unscored"] = 0
    for s in scored:
        counts[s["band"]] += 1
    sev = {"fail": sum(f["severity"] == "fail" for f in findings), "warn": sum(f["severity"] == "warn" for f in findings)}
    return {"icp_name": state.get("icp_name", ""), "mode": "score",
            "read": {"accounts": len(accounts), "criteria": len(weights)},
            "weights": {k: round(v, 1) for k, v in weights.items()},
            "weights_source": "input" if given is not None else "default (heuristic, tune against closed-won and closed-lost)",
            "band_cutoffs": "80 / 60 / 40 (heuristic)", "band_counts": counts,
            "severity_counts": sev, "findings": findings, "accounts": scored}


def next_actions(report: dict[str, Any]) -> list[str]:
    acts = [f["fix"] for f in report["findings"] if f["severity"] == "fail"]
    acts += [f["fix"] for f in report["findings"] if f["severity"] == "warn"]
    return acts[:3]


def verdict(report: dict[str, Any]) -> str:
    n = len(report["findings"])
    return f"FIX {n} issue{'s' if n != 1 else ''}" if n else "PASS"


def render_text(report: dict[str, Any]) -> str:
    L: list[str] = []
    if report["mode"] == "validate":
        L.append(f"# ICP validation: {report['icp_name'] or '(unnamed)'}")
        L.append(f"Read {report['read']['dimensions_present']} dimension(s); "
                 f"{report['dimensions_with_content']}/{report['dimensions_required']} defined with content.")
    else:
        L.append(f"# ICP scoring: {report['icp_name'] or '(unnamed)'}")
        L.append(f"Read {report['read']['accounts']} account(s) on {report['read']['criteria']} criteria; "
                 f"weights from {report['weights_source']}; bands {report['band_cutoffs']}.")
        L += ["", "| Account | Score | Band |", "|---|---|---|"]
        for a in report["accounts"]:
            s = f"{a['score']}/100" if a["score"] is not None else "unscored"
            L.append(f"| {a['name']} | {s} | {a['band']} |")
    if report["findings"]:
        L += ["", "## Findings"]
        for f in report["findings"]:
            L.append(f"- [{f['severity']}] {f['component']}: {f['quote']} -> {f['rule']}. Fix: {f['fix']}")
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(next_actions(report), 1)]
    L += ["", verdict(report)]
    return "\n".join(L)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Validate an ICP definition or score accounts against it.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file")
    p.add_argument("--input", help="JSON file (same as the positional argument)")
    p.add_argument("--mode", choices=["validate", "score"], help="default: inferred from the input")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default) or json; markdown is an alias of text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to this file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.input or args.input_pos
    if not path:
        print("error: give a JSON file (positional or --input)", file=sys.stderr)
        return 2
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(state, dict):
        print("error: top level must be a JSON object (see --help)", file=sys.stderr)
        return 2
    mode = args.mode or ("score" if "accounts" in state else "validate" if "dimensions" in state else None)
    if mode is None:
        print("error: input has neither \"dimensions\" nor \"accounts\" (see --help)", file=sys.stderr)
        return 2
    try:
        report = validate_icp(state) if mode == "validate" else score_accounts(state)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    report["verdict"] = verdict(report)
    report["next_actions"] = next_actions(report)
    as_json = args.json or args.format == "json"
    out = json.dumps(report, indent=2) if as_json else render_text(report)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
