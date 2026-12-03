#!/usr/bin/env python3
"""Vendor Comparison.

Compares two or more vendors side by side. Each input is either a raw
questionnaire JSON (scored with the same engine as vendor_risk_scorer.py) or a
JSON whose dimensions already carry a "score" (1-5). Vendors are ranked only on
dimensions that every vendor has scored, so a missing dimension is never
silently filled in. Composites closer than 0.25 are reported as a tie (internal
heuristic) and no preferred vendor is named.

Usage:
    python3 vendor_comparison.py a.json b.json [c.json ...] [--critical] [--format text|json]

Exit codes: 0 clear preferred vendor with no blocker/major gap, 1 findings
(tie, blocker/major gaps, or dimensions excluded), 2 unusable input.
"""
import argparse
import json
import os
import sys
from typing import Any, Dict, List

import vendor_scoring as vs


def compare(files: List[str], critical: bool) -> Dict[str, Any]:
    vendors = []
    for f in files:
        vendors.append(vs.assess(vs.load_json(f), os.path.basename(f).replace(".json", "")))
    names = [v["vendor_name"] for v in vendors]
    if len(set(names)) != len(names):
        raise vs.InputError("duplicate vendor_name values: " + ", ".join(sorted({n for n in names if names.count(n) > 1})))
    common = [d for d in vs.DIMENSIONS if all(v["dimensions"][d]["score"] is not None for v in vendors)]
    if not common:
        raise vs.InputError("no dimension is scored for every vendor, so nothing is comparable")
    excluded = [d for d in vs.DIMENSIONS if d not in common]
    rows = []
    for v in vendors:
        comp, _ = vs.composite(v["dimensions"], critical, common)
        lv, rec = vs.level(comp)
        rows.append({"vendor_name": v["vendor_name"], "composite_score": comp, "risk_level": lv,
                     "recommendation": rec, "scores": {d: v["dimensions"][d]["score"] for d in common},
                     "gaps": vs.ranked_gaps(v["gaps"])})
    rows.sort(key=lambda r: r["composite_score"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    delta = round(rows[-1]["composite_score"] - rows[0]["composite_score"], 2)
    sw: Dict[str, Dict[str, List[str]]] = {}
    for r in rows:
        s: List[str] = []
        w: List[str] = []
        for d in common:
            others = [x["scores"][d] for x in rows if x is not r]
            avg = sum(others) / len(others)
            if r["scores"][d] < avg - 0.5:
                s.append(f"{d} {r['scores'][d]}/5 vs others' avg {avg:.1f}")
            elif r["scores"][d] > avg + 0.5:
                w.append(f"{d} {r['scores'][d]}/5 vs others' avg {avg:.1f}")
        sw[r["vendor_name"]] = {"strengths": s, "weaknesses": w}
    tie = delta < vs.TIE_DELTA
    top = rows[0]
    serious = [g for g in top["gaps"] if g["severity"] in ("blocker", "major")]
    if tie:
        rec: Dict[str, Any] = {"preferred_vendor": None,
                               "reason": f"Tie: best-to-worst gap {delta:.2f} is under {vs.TIE_DELTA} (heuristic). "
                                         "Decide on price, evidence quality and gap fixes."}
    else:
        rec = {"preferred_vendor": top["vendor_name"], "composite_score": top["composite_score"],
               "risk_level": top["risk_level"], "decision": top["recommendation"],
               "reason": f"Lowest composite risk ({top['composite_score']:.2f} vs {rows[1]['composite_score']:.2f} next) "
                         f"over {len(common)} common dimension(s)"}
    actions = [f"{r['vendor_name']} {g['field']}: {g['fix']}" for r in rows for g in r["gaps"][:1]][:3]
    if excluded and len(actions) < 3:
        actions.append(f"Collect answers for {', '.join(excluded)} from every vendor so they can be compared")
    exit_code = 1 if (tie or serious or excluded or any(r["gaps"] and r["gaps"][0]["severity"] == "blocker" for r in rows)) else 0
    n = len(excluded) + sum(len(r["gaps"]) for r in rows) + (1 if tie else 0)
    return {"verdict": "PASS" if exit_code == 0 else f"FIX {max(n, 1)} issues", "critical": critical,
            "vendor_count": len(rows), "dimensions_compared": common, "dimensions_excluded": excluded,
            "ranking": rows, "strengths_weaknesses": sw, "recommendation": rec, "risk_delta": delta,
            "next_actions": actions[:3], "exit_code": exit_code,
            "basis": "internal heuristic scoring; 1=low risk, 5=critical risk"}


def text(r: Dict[str, Any]) -> str:
    rec = r["recommendation"]
    head = rec["preferred_vendor"] or "no preferred vendor (tie)"
    o = [f"{r['verdict']} -- {r['vendor_count']} vendors compared, preferred: {head}", ""]
    o.append(f"Read:      {len(r['dimensions_compared'])}/6 dimensions scored for every vendor"
             + (f"; excluded (not scored for all): {', '.join(r['dimensions_excluded'])}" if r["dimensions_excluded"] else ""))
    o.append("Weighting: " + ("critical service (2x security, 2x compliance)" if r["critical"] else "standard"))
    o.append(f"Basis:     {r['basis']}")
    o += ["", f"{'Rank':<5}{'Vendor':<24}{'Composite':>9}  Risk level"]
    for x in r["ranking"]:
        o.append(f"{x['rank']:<5}{x['vendor_name'][:23]:<24}{x['composite_score']:>9.2f}  {x['risk_level']}")
    o += ["", "SCORES (1=low risk, 5=critical)", f"  {'dimension':<14}" + "".join(f"{x['vendor_name'][:14]:>16}" for x in r["ranking"])]
    for d in r["dimensions_compared"]:
        o.append(f"  {d:<14}" + "".join(f"{x['scores'][d]:>16}" for x in r["ranking"]))
    o += ["", "GAPS PER VENDOR"]
    for x in r["ranking"]:
        o.append(f"  {x['vendor_name']}:" + ("" if x["gaps"] else " none"))
        for g in x["gaps"]:
            o.append(f"    [{g['severity'].upper()}] {g['field']} = {g['value']}: {g['finding']}")
            o.append(f"        fix: {g['fix']}")
    o += ["", "DECISION", f"  {rec['reason']}"]
    if rec["preferred_vendor"]:
        o.append(f"  Action for {rec['preferred_vendor']}: {rec['decision']}")
    o.append(f"  Best-to-worst delta: {r['risk_delta']:.2f}")
    if r["next_actions"]:
        o += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(o)


def main() -> None:
    ap = argparse.ArgumentParser(description="Compare vendors side by side from questionnaire or pre-scored JSON.")
    ap.add_argument("inputs", nargs="+", help="two or more vendor JSON files")
    ap.add_argument("--critical", action="store_true", help="2x weight on security and compliance")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        if len(a.inputs) < 2:
            raise vs.InputError("at least 2 vendor files are required")
        r = compare(a.inputs, a.critical)
    except vs.InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text(r))
    sys.exit(r["exit_code"])


if __name__ == "__main__":
    main()
