#!/usr/bin/env python3
"""
stakeholder_analyzer.py - Audit a stakeholder map for completeness, blocker
plans, cadence/owner by quadrant, and missing decision-makers.

Stdlib only. Heuristics are internal rules of this skill (power/interest >= 4
is "high"; cadence thresholds per quadrant), not external benchmarks.

Usage:
    python3 stakeholder_analyzer.py stakeholders.json
    python3 stakeholder_analyzer.py --input stakeholders.json --format json

Exit codes: 0 no fail/warn findings, 1 findings, 2 unusable input.

Input schema:
{
  "initiative": "Enterprise deal with Customer-X",
  "as_of": "2026-05-27",
  "stakeholders": [
      {
          "name": "Mary", "title": "VP IT",
          "power": 5, "interest": 5,        # integers 1-5, required
          "support": "champion",            # champion|supporter|neutral|skeptic|blocker
          "engagement_cadence": "weekly",   # daily|weekly|bi-weekly|monthly|quarterly
          "engagement_owner": "AE",
          "blocker_conversion_plan_present": true   # for blockers/skeptics
      }
  ]
}
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SUPPORT_VALUES = ["champion", "supporter", "neutral", "skeptic", "blocker"]
CADENCES = ["daily", "weekly", "bi-weekly", "monthly", "quarterly"]
TIGHT = {"daily", "weekly", "bi-weekly", "biweekly"}
MONTHLY_OR_TIGHTER = TIGHT | {"monthly"}


class InputError(Exception):
    pass


@dataclass
class Issue:
    severity: str
    stakeholder: str
    message: str
    fix: str


def quadrant_of(power: int, interest: int) -> str:
    p_high, i_high = power >= 4, interest >= 4
    if p_high and i_high:
        return "manage_closely"
    if p_high:
        return "keep_satisfied"
    if i_high:
        return "keep_informed"
    return "monitor"


def rating(s: dict[str, Any], key: str) -> int | None:
    v = s.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) \
            or not math.isfinite(v) or int(v) != v:
        return None
    return int(v)


def check_stakeholder(s: dict[str, Any]) -> tuple[list[Issue], str | None]:
    issues: list[Issue] = []
    name = str(s.get("name") or "").strip()
    label = name or "(unnamed)"
    if not name:
        issues.append(Issue("fail", label, "stakeholder has no name",
                            "Add a \"name\" (a person or a named role) to this entry."))
    power, interest = rating(s, "power"), rating(s, "interest")
    for key, val in (("power", power), ("interest", interest)):
        if val is None or not 1 <= val <= 5:
            issues.append(Issue("warn", label,
                f"{key}={s.get(key)!r} is missing or not an integer 1-5; not placed on the map",
                f"Set \"{key}\" to a whole number 1-5."))
    support = str(s.get("support") or "").lower()
    if support not in SUPPORT_VALUES:
        issues.append(Issue("warn", label,
            f"support={s.get('support')!r} is not one of {', '.join(SUPPORT_VALUES)}",
            f"Set \"support\" to one of: {', '.join(SUPPORT_VALUES)}."))

    placed = power is not None and interest is not None and 1 <= power <= 5 and 1 <= interest <= 5
    quad = quadrant_of(power, interest) if placed else None
    cadence = str(s.get("engagement_cadence") or "").lower()
    owner = str(s.get("engagement_owner") or "").strip()

    if quad == "manage_closely":
        if cadence not in TIGHT:
            issues.append(Issue("warn", label,
                f"Manage-Closely (power {power}, interest {interest}) needs bi-weekly or tighter; cadence is {cadence or 'missing'}",
                f"Set \"engagement_cadence\": \"weekly\" and book the recurring 1:1 with {label}."))
        if not owner:
            issues.append(Issue("warn", label, "Manage-Closely stakeholder has no engagement_owner",
                                f"Name one person who owns the relationship with {label}."))
    elif quad == "keep_satisfied":
        if cadence not in MONTHLY_OR_TIGHTER:
            issues.append(Issue("warn", label,
                f"Keep-Satisfied (power {power}, interest {interest}) needs monthly or tighter; cadence is {cadence or 'missing'} (sleeping-authority risk)",
                f"Set \"engagement_cadence\": \"monthly\" and schedule a five-minute pre-brief with {label}."))
        if not owner:
            issues.append(Issue("warn", label, "Keep-Satisfied stakeholder has no engagement_owner (sleeping-authority risk)",
                                f"Name one person who owns the monthly pre-brief with {label}."))

    if support in ("blocker", "skeptic") and not s.get("blocker_conversion_plan_present"):
        sev = "fail" if support == "blocker" and power is not None and power >= 4 else "warn"
        issues.append(Issue(sev, label,
            f"{support} (power {power}) has no conversion plan",
            f"Write the plan for {label}: their real objection, the evidence that could move them, who they listen to, "
            "and convert / neutralise / out-vote; then set \"blocker_conversion_plan_present\": true."))
    return issues, quad


def analyze(state: dict[str, Any]) -> dict[str, Any]:
    raw = state.get("stakeholders")
    if not isinstance(raw, list) or not raw:
        raise InputError("\"stakeholders\" must be a non-empty list")
    if not all(isinstance(s, dict) for s in raw):
        raise InputError("every entry in \"stakeholders\" must be an object")

    issues: list[Issue] = []
    by_quadrant: dict[str, list[str]] = {"manage_closely": [], "keep_satisfied": [], "keep_informed": [], "monitor": []}
    unplaced: list[str] = []
    by_support: Counter = Counter()
    hp_blockers = 0
    for idx, s in enumerate(raw, 1):
        found, quad = check_stakeholder(s)
        issues.extend(found)
        nm = str(s.get("name") or "").strip() or f"(unnamed #{idx})"
        if quad:
            by_quadrant[quad].append(nm)
        else:
            unplaced.append(nm)
        by_support[str(s.get("support") or "missing").lower()] += 1
        p = rating(s, "power")
        if str(s.get("support") or "").lower() == "blocker" and p is not None and p >= 4:
            hp_blockers += 1

    if hp_blockers:
        issues.append(Issue("warn", "(initiative)", f"{hp_blockers} high-power blocker(s) on the map",
            "Convert, neutralise or out-vote each one before the decision date; do not route around legal, security or finance approvers."))
    if not by_quadrant["manage_closely"]:
        issues.append(Issue("warn", "(initiative)", "no Manage-Closely stakeholder (power >= 4 and interest >= 4)",
            "Name the decision-maker or sponsor and rate them power 4-5 / interest 4-5, or confirm none exists."))
    if len(raw) < 5 and "major" in str(state.get("initiative") or "").lower():
        issues.append(Issue("info", "(initiative)",
            f"only {len(raw)} stakeholders for an initiative labelled \"major\" (internal heuristic: fewer than 5 is thin)",
            "Walk the list: sponsor, approvers/veto holders (legal, security, finance), implementers, users, external parties."))

    sev = Counter(i.severity for i in issues)
    counts = {k: sev.get(k, 0) for k in ("fail", "warn", "info")}
    order = {"fail": 0, "warn": 1, "info": 2}
    ranked = sorted(issues, key=lambda i: order[i.severity])
    next_actions = [i.fix for i in ranked if i.severity != "info"][:3]
    exit_code = 1 if counts["fail"] or counts["warn"] else 0
    verdict = "PASS" if exit_code == 0 else f"FIX {counts['fail'] + counts['warn']} issues"
    return {
        "verdict": verdict,
        "initiative": state.get("initiative", ""),
        "as_of": state.get("as_of", ""),
        "read": {"stakeholders": len(raw), "placed_on_map": len(raw) - len(unplaced), "unplaced": unplaced},
        "by_quadrant": by_quadrant,
        "by_support_count": dict(by_support),
        "high_power_blockers_count": hp_blockers,
        "severity_counts": counts,
        "issues": [i.__dict__ for i in ranked],
        "next_actions": next_actions,
        "exit_code": exit_code,
    }


def render_text(r: dict[str, Any]) -> str:
    L = [f"# Stakeholder Map Audit: {r['initiative'] or '(no initiative named)'}", "",
         f"Read {r['read']['stakeholders']} stakeholders, {r['read']['placed_on_map']} placed on the map"
         + (f", unplaced: {', '.join(r['read']['unplaced'])}" if r['read']['unplaced'] else "")
         + (f" (as of {r['as_of']})" if r['as_of'] else ""), "", "## By quadrant"]
    for q, names in r["by_quadrant"].items():
        L.append(f"- **{q}**: {', '.join(names) if names else '(none)'}")
    L += ["", "## By support"] + [f"- {k}: {v}" for k, v in r["by_support_count"].items()]
    sc = r["severity_counts"]
    L += ["", f"Severity: fail {sc['fail']} | warn {sc['warn']} | info {sc['info']}", "", "## Findings"]
    if not r["issues"]:
        L.append("_No findings._")
    else:
        L += ["| Severity | Stakeholder | Finding | Fix |", "|---|---|---|---|"]
        for i in r["issues"]:
            L.append(f"| {i['severity']} | {i['stakeholder']} | {i['message']} | {i['fix']} |")
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit a stakeholder map (JSON). Exit 0 clean, 1 findings, 2 unusable input.",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("path", nargs="?", help="stakeholder map JSON")
    p.add_argument("--input", help="stakeholder map JSON (same as positional)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                   help="text (markdown) or json; 'markdown' is an alias for text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    args = p.parse_args()

    src = args.input or args.path
    if not src:
        print("error: give a stakeholder JSON file (positional or --input)", file=sys.stderr)
        return 2
    try:
        state = json.loads(Path(src).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {src}: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: {src} is not valid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(state, dict):
        print("error: top level must be a JSON object with a \"stakeholders\" list (see --help)", file=sys.stderr)
        return 2
    try:
        report = analyze(state)
    except InputError as e:
        print(f"error: {e} (see schema in --help)", file=sys.stderr)
        return 2
    as_json = args.json or args.format == "json"
    out = json.dumps(report, indent=2) if as_json else render_text(report)
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
