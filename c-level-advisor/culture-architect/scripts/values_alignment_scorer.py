#!/usr/bin/env python3
"""Values Alignment Scorer - compare stated values with observed behaviour.

Per value: stated importance (1-10) vs behavioural evidence (1-10), a defined trade-off, and observed
violations. Optional Competing Values Framework (CVF) current/desired percentages. Thresholds are
internal heuristics (see SKILL.md).

Usage:
    python3 values_alignment_scorer.py values.json [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import sys

from culture_common import Unusable, add_format_args, is_num, resolve_input, run

QUADRANTS = {"clan": "Clan (Collaborate)", "adhocracy": "Adhocracy (Create)",
             "market": "Market (Compete)", "hierarchy": "Hierarchy (Control)"}
MAX_VALUES = 5  # heuristic from SKILL.md: more than 5 values is not memorable


def status(stated, observed):
    ratio = observed / stated
    if ratio >= 0.9:
        return "Aligned", round(min(ratio, 1) * 100, 1)
    if ratio >= 0.6:
        return "Gap", round(ratio * 100, 1)
    return "Value-washing risk", round(ratio * 100, 1)


def cvf(block, skipped):
    out = {}
    for which in ("current", "desired"):
        d = block.get(which)
        if not isinstance(d, dict) or not d:
            raise Unusable(f"cvf_assessment.{which} must be an object of quadrant percentages")
        for k, v in d.items():
            if k not in QUADRANTS or not is_num(v) or v < 0:
                raise Unusable(f"cvf_assessment.{which}.{k}={v!r}: quadrant must be one of {', '.join(QUADRANTS)} with a non-negative number")
        out[which] = d
    return out


def analyze(data):
    values = data.get("values")
    if not isinstance(values, list) or not values:
        raise Unusable("'values' must be a non-empty list of objects")
    assessed, findings = [], []
    for i, v in enumerate(values):
        if not isinstance(v, dict) or not v.get("name"):
            raise Unusable(f"values[{i}] needs a 'name'")
        name = str(v["name"])
        s, o = v.get("stated_importance"), v.get("behavioral_evidence_score")
        for fld, x in (("stated_importance", s), ("behavioral_evidence_score", o)):
            if not is_num(x) or not 1 <= x <= 10:
                raise Unusable(f"values[{i}] '{name}': {fld}={x!r} must be a number from 1 to 10 (missing data is not scored as zero)")
        st, score = status(s, o)
        trade = (v.get("trade_off") or "").strip()
        behaviors = v.get("observable_behaviors") or []
        viol = v.get("observed_violations") or []
        assessed.append({"name": name, "stated_importance": s, "behavioral_evidence": o, "alignment_pct": score,
                         "status": st, "trade_off": trade or None, "observable_behaviors": behaviors, "violations": viol})
        q = f"'{name}': stated {s}/10, evidence {o}/10"
        if st == "Value-washing risk":
            findings.append({"rule": "evidence below 60% of stated importance (internal heuristic)", "quote": q,
                             "fix": f"Either name two behaviours that prove '{name}' and a date to show them, or rewrite/drop the value to match reality."})
        elif st == "Gap":
            findings.append({"rule": "evidence between 60% and 90% of stated importance (internal heuristic)", "quote": q,
                             "fix": f"Pick the one recent decision where '{name}' lost and review it with the team; agree what would have counted as living it."})
        if not trade:
            findings.append({"rule": "no trade-off defined: a value that costs nothing is a platitude", "quote": f"'{name}': trade_off missing",
                             "fix": f"Write '{name} over <what you give up>, for example when <situation>' and test it against the last hard decision."})
        if viol and not behaviors:
            findings.append({"rule": "violations observed but no behaviour defined", "quote": f"'{name}': violations {viol}",
                             "fix": f"Define the observable behaviour for '{name}' so the violations above can be called out by name."})
    if len(values) > MAX_VALUES:
        findings.append({"rule": f"more than {MAX_VALUES} values (heuristic)", "quote": f"{len(values)} values: " + ", ".join(a['name'] for a in assessed),
                         "fix": f"Cut to {MAX_VALUES} or fewer; drop the ones with the lowest evidence score first."})
    cv = None
    notes = []
    if data.get("cvf_assessment"):
        c = cvf(data["cvf_assessment"], [])
        for which in ("current", "desired"):
            tot = sum(c[which].values())
            if abs(tot - 100) > 5:
                findings.append({"rule": "CVF percentages must total 100 (+/-5)", "quote": f"cvf_assessment.{which} sums to {tot}",
                                 "fix": f"Re-allocate the 100 points across the four quadrants for '{which}'."})
        quads = {}
        for k, lab in QUADRANTS.items():
            cur, des = c["current"].get(k), c["desired"].get(k)
            quads[k] = {"label": lab, "current_pct": cur, "desired_pct": des,
                        "shift": None if cur is None or des is None else round(des - cur, 1)}
        dc, dd = max(c["current"], key=c["current"].get), max(c["desired"], key=c["desired"].get)
        cv = {"quadrants": quads, "dominant_current": QUADRANTS[dc], "dominant_desired": QUADRANTS[dd], "shift_needed": dc != dd}
        if dc != dd:
            notes.append(f"Dominant culture differs: {QUADRANTS[dc]} -> {QUADRANTS[dd]}. Culture shifts are multi-year; plan milestones per quarter.")
    return {"organization": data.get("organization"),
            "read": {"values": len(values), "cvf": cv is not None},
            "values": assessed, "cvf": cv, "notes": notes, "findings": findings,
            "next_actions": [f["fix"] for f in findings[:3]],
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"}


def render(r):
    L = [f"VALUES ALIGNMENT: {r['organization'] or 'organization not named'}",
         f"Read: {r['read']['values']} values, CVF {'present' if r['read']['cvf'] else 'not given'}",
         "(No overall score: an average would hide a single washed value.)", ""]
    for v in r["values"]:
        L.append(f"  {v['name']}: stated {v['stated_importance']}/10, evidence {v['behavioral_evidence']}/10 -> {v['alignment_pct']}% {v['status']}"
                 f"; trade-off: {v['trade_off'] or 'NONE'}")
    if r["cvf"]:
        L.append("\nCVF:")
        for q in r["cvf"]["quadrants"].values():
            L.append(f"  {q['label']}: {q['current_pct']}% -> {q['desired_pct']}%")
    L += [f"\nNote: {n}" for n in r["notes"]]
    if r["findings"]:
        L.append("\nFindings:")
        for f in r["findings"]:
            L.append(f"  {f['quote']}  -- rule: {f['rule']}\n      Fix: {f['fix']}")
        L.append("\nNext actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L.append(f"\n{r['verdict']}")
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Score stated values against observed behaviour. Reads a JSON file path; stdin (-) is not supported. Exit 0 clean, 1 findings, 2 unusable input.")
    add_format_args(p, "JSON file: {\"values\":[{\"name\":..,\"stated_importance\":1-10,\"behavioral_evidence_score\":1-10,\"trade_off\":..}],\"cvf_assessment\":{\"current\":{..},\"desired\":{..}}}")
    a = p.parse_args()
    sys.exit(run(a, resolve_input(p, a), analyze, render))


if __name__ == "__main__":
    main()
