#!/usr/bin/env python3
"""
confidence_band_generator.py - recommend a confidence band per roadmap item
from readiness evidence, and flag items declared more firmly than the evidence
supports.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 confidence_band_generator.py items.json
    python3 confidence_band_generator.py --input items.json --format json

Input: {"as_of": "YYYY-MM-DD", "items": [{
  "id", "name",
  "spec_complete": bool, "design_complete": bool,          (required)
  "dependency_risk": "low|medium|high",                    (required)
  "prototype_built": bool, "ship_target_date": "YYYY-MM-DD",
  "estimated_eng_weeks": n, "team_capacity_eng_weeks_per_qtr": n,
  "history_team_estimate_accuracy": "good|fair|poor",
  "scope_changes_last_month": n, "external_dependencies": [...],
  "declared_confidence": "commit|plan|aspire|strategic intent"  (what you plan to say)
}]}

Points and cut-offs are an internal heuristic, not an industry benchmark.
Optional fields that are absent are listed as "not provided" and cost nothing, except that
an item with no estimate, no estimate history and no target date is capped at "plan".
Optional fields that are present but wrong-typed or out of range are findings.
"""
from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from roadmap_io import BANDS, InputError, emit, load_json, norm_band, parse_date

REQUIRED = ("spec_complete", "design_complete", "dependency_risk")
RANK = {b: k for k, b in enumerate(reversed(BANDS))}  # higher = firmer
NEXT_STEP = {"commit": "plan", "plan": "aspire", "aspire": "strategic intent"}


def assess(item: dict[str, Any], today) -> dict[str, Any]:
    iid, name = str(item.get("id", "")), str(item.get("name", ""))
    r: dict[str, Any] = {"id": iid, "name": name, "band": None, "points": None,
                         "deductions": [], "not_provided": [], "problems": [], "to_reach_commit": []}
    for k in REQUIRED:
        if k not in item or item[k] is None:
            r["problems"].append(f"{k} missing")
    for k in ("spec_complete", "design_complete", "prototype_built"):
        if k in item and item[k] is not None and not isinstance(item[k], bool):
            r["problems"].append(f"{k}={item[k]!r} is not true/false")
    dep = str(item.get("dependency_risk", "")).lower() if item.get("dependency_risk") is not None else ""
    if dep and dep not in ("low", "medium", "high"):
        r["problems"].append(f"dependency_risk={item['dependency_risk']!r} not low/medium/high")
    hist = item.get("history_team_estimate_accuracy")
    if hist is not None and str(hist).lower() not in ("good", "fair", "poor"):
        r["problems"].append(f"history_team_estimate_accuracy={hist!r} not good/fair/poor")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    for k, lo_ok in (("estimated_eng_weeks", True), ("team_capacity_eng_weeks_per_qtr", False)):
        v = item.get(k)
        if v is None:
            continue
        if not num(v) or v < 0 or (not lo_ok and v == 0):
            r["problems"].append(f"{k}={v!r} must be a number {'>= 0' if lo_ok else '> 0'}")
    v = item.get("scope_changes_last_month")
    if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and v >= 0):
        r["problems"].append(f"scope_changes_last_month={v!r} must be a whole number >= 0")
    v = item.get("ship_target_date")
    if v is not None and parse_date(v) is None:
        r["problems"].append(f"ship_target_date={v!r} must be YYYY-MM-DD")
    v = item.get("external_dependencies")
    if v is not None and not isinstance(v, list):
        r["problems"].append(f"external_dependencies={v!r} must be a list")
    if r["problems"]:
        return r

    pts, d, fix = 100, r["deductions"], r["to_reach_commit"]
    if not item["spec_complete"]:
        pts -= 25; d.append("spec not complete (-25)"); fix.append("complete the spec")
    if not item["design_complete"]:
        pts -= 15; d.append("design not complete (-15)"); fix.append("complete the design")
    if "prototype_built" not in item:
        r["not_provided"].append("prototype_built")
    elif not item["prototype_built"]:
        pts -= 10; d.append("no prototype (-10)"); fix.append("build a prototype")
    if dep == "high":
        pts -= 20; d.append("high dependency risk (-20)"); fix.append("de-risk or remove the dependency")
    elif dep == "medium":
        pts -= 10; d.append("medium dependency risk (-10)")
    cap, wk = item.get("team_capacity_eng_weeks_per_qtr"), item.get("estimated_eng_weeks")
    if isinstance(cap, (int, float)) and isinstance(wk, (int, float)) and cap > 0:
        u = wk / cap
        if u > 0.5:
            pts -= 15; d.append(f"uses {u:.0%} of quarterly capacity ({wk:g}/{cap:g} eng-weeks) (-15)"); fix.append("cut scope below 50% of capacity")
        elif u > 0.3:
            pts -= 5; d.append(f"uses {u:.0%} of quarterly capacity (-5)")
    else:
        r["not_provided"].append("estimated_eng_weeks/team_capacity_eng_weeks_per_qtr")
    if hist is None:
        r["not_provided"].append("history_team_estimate_accuracy")
    elif str(hist).lower() == "poor":
        pts -= 15; d.append("team estimate history poor (-15)")
    elif str(hist).lower() == "fair":
        pts -= 5; d.append("team estimate history fair (-5)")
    sc = item.get("scope_changes_last_month")
    if isinstance(sc, int) and not isinstance(sc, bool):
        if sc >= 2:
            pts -= 15; d.append(f"{sc} scope changes last month (-15)"); fix.append("freeze scope for a month")
        elif sc == 1:
            pts -= 5; d.append("1 scope change last month (-5)")
    else:
        r["not_provided"].append("scope_changes_last_month")
    ext = item.get("external_dependencies") or []
    if ext:
        pen = min(15, 5 * len(ext)); pts -= pen
        d.append(f"{len(ext)} external dependencies (-{pen})")
    days = (parse_date(item.get("ship_target_date")) - today).days if today and parse_date(item.get("ship_target_date")) else None
    if days is None:
        r["not_provided"].append("ship_target_date/as_of")
    elif 0 < days < 30 and pts < 80:
        pts -= 10; d.append(f"target in {days} days with weak readiness (-10)")
    elif days <= 0:
        r["problems"].append(f"ship_target_date is {abs(days)} days before as_of")
    pts = max(0, pts)
    r["points"] = pts
    band = "commit" if pts >= 80 else "plan" if pts >= 55 else "aspire" if pts >= 30 else "strategic intent"
    # hard gate: never commit on an unfinished spec or high dependency risk
    if band == "commit" and (not item["spec_complete"] or dep == "high"):
        band = "plan"
    # no estimate, history or date evidence: readiness flags alone cannot support a commit
    if band == "commit" and len(r["not_provided"]) >= 3 and "history_team_estimate_accuracy" in r["not_provided"] \
            and "ship_target_date/as_of" in r["not_provided"] \
            and "estimated_eng_weeks/team_capacity_eng_weeks_per_qtr" in r["not_provided"]:
        band = "plan"
        d.append("no estimate, estimate history or date evidence: capped at plan until one is provided")
        fix.append("provide estimated_eng_weeks with capacity, history_team_estimate_accuracy, or ship_target_date")
    r["band"] = band
    return r


def main() -> int:
    p = argparse.ArgumentParser(description="Recommend confidence bands and flag over-promised items",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("items", nargs="?", help="items JSON (or use --input)")
    p.add_argument("--input", help="items JSON")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output")
    a = p.parse_args()
    path = a.input or a.items
    try:
        if not path:
            raise InputError("no items file given (positional path or --input)")
        st = load_json(path, "items")
        if not isinstance(st, dict) or not isinstance(st.get("items"), list) or not st["items"]:
            raise InputError('items file needs {"items": [ ... ]} with at least one item')
        if not all(isinstance(i, dict) for i in st["items"]):
            raise InputError("every entry in items must be an object")
        if st.get("as_of") and parse_date(st["as_of"]) is None:
            raise InputError(f'as_of={st["as_of"]!r} must be YYYY-MM-DD')
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    today = parse_date(st.get("as_of"))
    results, findings = [], []
    for it in st["items"]:
        r = assess(it, today)
        results.append(r)
        who = f"{r['id']} {r['name']}".strip() or "(unnamed item)"
        if r["problems"]:
            findings.append({"item": who, "quote": "; ".join(r["problems"]),
                             "rule": "Cannot rate an item without its required evidence",
                             "fix": f"Correct or supply the fields named above for {who} (required: {', '.join(REQUIRED)}); it is unrated until then."})
            continue
        raw = it.get("declared_confidence")
        dec = norm_band(raw)
        if raw is not None and dec is None:
            findings.append({"item": who, "quote": f"declared_confidence={raw!r}", "rule": "Band must be commit, plan, aspire or strategic intent",
                             "fix": f"Use one of {', '.join(BANDS)}."})
        elif dec and RANK[dec] > RANK[r["band"]]:
            steps = "; ".join(r["to_reach_commit"]) if dec == "commit" and r["to_reach_commit"] else "improve the listed deductions"
            findings.append({"item": who, "quote": f'declared "{dec}", evidence supports "{r["band"]}" ({r["points"]} points)',
                             "rule": "Declared band is firmer than readiness evidence (internal heuristic: 80+ commit, 55+ plan, 30+ aspire)",
                             "fix": f'Say "{r["band"]}" for {who} externally, or to hold "{dec}": {steps}.'})
    counts = {b: sum(1 for r in results if r["band"] == b) for b in BANDS}
    counts["unrated"] = sum(1 for r in results if r["band"] is None)
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    if a.json or a.format == "json":
        out = json.dumps({"verdict": verdict, "read": {"items": len(results), "as_of": st.get("as_of")},
                          "band_counts": counts, "assessments": results, "findings": findings}, indent=2)
    else:
        L = [f"{verdict} - read {len(results)} items; " + ", ".join(f"{k}: {v}" for k, v in counts.items() if v)]
        if findings:
            L.append("")
            for k, x in enumerate(findings, 1):
                L.append(f"{k}. [{x['item']}] {x['quote']}\n   rule: {x['rule']}\n   fix: {x['fix']}")
        L.append("\n| ID | Item | Points (heuristic) | Recommended band | Declared |\n|---|---|---|---|---|")
        for r, it in zip(results, st["items"]):
            L.append(f"| {r['id']} | {r['name']} | {r['points'] if r['points'] is not None else 'n/a'} | "
                     f"{r['band'] or 'unrated'} | {it.get('declared_confidence', '-')} |")
        for r in results:
            if r["deductions"] or r["not_provided"]:
                L.append(f"\n{r['id']} {r['name']}: " + ("; ".join(r["deductions"]) or "no deductions")
                         + (f". Not provided: {', '.join(r['not_provided'])}" if r["not_provided"] else ""))
        out = "\n".join(L)
    emit(out, a.output)
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
