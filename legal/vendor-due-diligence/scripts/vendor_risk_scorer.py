#!/usr/bin/env python3
"""Vendor Risk Scorer.

Scores a vendor across 6 risk dimensions from questionnaire answers in a JSON
file. Fields that are absent are reported as missing, never scored; a dimension
with too few answers is "not assessed" and excluded from the composite.
Thresholds are internal heuristics, not an external benchmark.

Usage:
    python3 vendor_risk_scorer.py vendor.json [--critical] [--format text|json]

Exit codes: 0 no action needed, 1 findings or missing data, 2 unusable input.
"""
import argparse
import json
import sys
from typing import Any, Dict, List

import vendor_scoring as vs

LABELS = {1: "LOW", 2: "MOD-LOW", 3: "MODERATE", 4: "HIGH", 5: "CRITICAL"}


def build(data: Any, name: str, critical: bool) -> Dict[str, Any]:
    r = vs.assess(data, name)
    comp, used = vs.composite(r["dimensions"], critical)
    unassessed = [d for d in vs.DIMENSIONS if r["dimensions"][d]["score"] is None]
    gaps = vs.ranked_gaps(r["gaps"])
    blockers = [g for g in gaps if g["severity"] in ("blocker", "major")]
    if comp is None:
        raise vs.InputError(f"{name}: no dimension has enough answers to score "
                            f"(need {int(vs.MIN_COVERAGE * 100)}% of its fields)")
    lv, rec = vs.level(comp)
    if unassessed:
        rec = f"Incomplete: {len(unassessed)} dimension(s) not assessed; {rec} is provisional"
    findings = len(gaps) + len(unassessed)
    exit_code = 1 if (blockers or unassessed or comp > 2.5) else 0
    actions: List[str] = [f"{g['field']}: {g['fix']}" for g in gaps[:3]]
    for d in unassessed:
        if len(actions) < 3:
            actions.append(f"{d}: answer {', '.join(r['dimensions'][d]['missing'])}")
    r.update(critical=critical, composite_score=comp, dimensions_scored=used, risk_level=lv,
             recommendation=rec, unassessed=unassessed, next_actions=actions[:3], exit_code=exit_code,
             verdict=("PASS" if exit_code == 0 else f"FIX {max(findings, 1)} issues"),
             basis="internal heuristic scoring; 1=low risk, 5=critical risk")
    return r


def text(r: Dict[str, Any]) -> str:
    o = [r["verdict"] + f" -- {r['vendor_name']}: {r['risk_level']} ({r['composite_score']:.2f}/5)", ""]
    o.append(f"Service:   {r.get('service_description') or 'not provided'}")
    o.append("Weighting: " + ("critical service (2x security, 2x compliance)" if r["critical"] else "standard"))
    o.append(f"Read:      {len(r['dimensions_scored'])}/6 dimensions scored")
    o.append(f"Decision:  {r['recommendation']}")
    o.append(f"Basis:     {r['basis']}")
    o += ["", "RISK HEAT MAP"]
    for d in vs.DIMENSIONS:
        x = r["dimensions"][d]
        if x["score"] is None:
            o.append(f"  {d.title():<13} [-----] not assessed ({x['answered']}/{x['total']} fields)")
        else:
            s = x["score"]
            cov = f" ({x['answered']}/{x['total']} fields)" if x.get("answered") is not None else " (pre-scored)"
            o.append(f"  {d.title():<13} [{'#' * s}{'.' * (5 - s)}] {s}/5 {LABELS[s]}{cov}")
    o += ["", "GAPS (worst first)"]
    if not r["gaps"]:
        o.append("  none")
    for g in vs.ranked_gaps(r["gaps"]):
        o.append(f"  [{g['severity'].upper()}] {g['field']} = {g['value']}: {g['finding']}")
        o.append(f"      fix: {g['fix']}")
    miss = [(d, r["dimensions"][d]["missing"]) for d in vs.DIMENSIONS if r["dimensions"][d]["missing"]]
    if miss:
        o += ["", "MISSING (not scored)"]
        for d, m in miss:
            o.append(f"  {d}: {', '.join(m)}")
    o += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)] if r["next_actions"] else []
    return "\n".join(o)


def main() -> None:
    ap = argparse.ArgumentParser(description="Score a vendor across 6 risk dimensions from questionnaire JSON.")
    ap.add_argument("input", help="JSON file with vendor_name and dimension objects")
    ap.add_argument("--critical", action="store_true", help="2x weight on security and compliance (critical service)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        r = build(vs.load_json(a.input), a.input, a.critical)
    except vs.InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text(r))
    sys.exit(r["exit_code"])


if __name__ == "__main__":
    main()
