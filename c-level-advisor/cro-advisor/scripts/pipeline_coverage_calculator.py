#!/usr/bin/env python3
"""Pipeline Coverage Calculator: coverage vs quota, stage mix, aging, concentration.

Reads a JSON file with quota, quarter_position and deals. Exit codes: 0 clean,
1 findings, 2 unusable input.

Coverage targets (4x / 3x / 2x / 1.5x by quarter position), stage age limits and
stage-to-next conversion rates are internal heuristics from SKILL.md, not a sourced
benchmark. Replace them with your own historical rates when you have them.
"""

import argparse
import json
import math
import sys

TARGETS = {"q_minus_1": 4.0, "q_start": 3.0, "mid_quarter": 2.0, "q_end": 1.5}
STAGES = ["lead", "discovery", "evaluation", "proposal", "negotiation"]
MAX_AGE = {"lead": 14, "discovery": 21, "evaluation": 30, "proposal": 21, "negotiation": 14}
CONV_NEXT = {"lead": 0.25, "discovery": 0.55, "evaluation": 0.45, "proposal": 0.55, "negotiation": 0.75}


def close_prob(stage):
    """Chance of closing from this stage = product of the stage-to-next rates from here on."""
    p = 1.0
    for s in STAGES[STAGES.index(stage):]:
        p *= CONV_NEXT[s]
    return p


class InputError(Exception):
    pass


def num(v, where, positive=False):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise InputError(f"{where} must be a number, got {json.dumps(v)}")
    if v < 0 or (positive and v == 0):
        raise InputError(f"{where} must be {'greater than 0' if positive else 'not negative'}, got {v}")
    return float(v)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except (ValueError, UnicodeDecodeError) as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(d, dict):
        raise InputError("top level must be a JSON object with quota, quarter_position and deals")
    if "quota" not in d:
        raise InputError("'quota' is required (no default is assumed)")
    d["quota"] = num(d["quota"], "quota", positive=True)
    if d.get("quarter_position") not in TARGETS:
        raise InputError(f"'quarter_position' must be one of {', '.join(TARGETS)}, got {json.dumps(d.get('quarter_position'))}")
    deals = d.get("deals")
    if not isinstance(deals, list) or not deals:
        raise InputError("'deals' must be a non-empty list")
    clean = []
    for i, x in enumerate(deals):
        w = f"deals[{i}]"
        if not isinstance(x, dict):
            raise InputError(f"{w} must be an object")
        if "value" not in x or "stage" not in x:
            raise InputError(f"{w} needs 'value' and 'stage'")
        age = x.get("age_days")
        clean.append({"name": str(x.get("name", f"deal {i + 1}")), "value": num(x["value"], f"{w}.value"),
                      "stage": str(x["stage"]).strip().lower(),
                      "age_days": None if age is None else num(age, f"{w}.age_days")})
    d["deals"] = clean
    return d


def money(x):
    return f"${x:,.0f}"


def analyze(d):
    quota, pos, deals = d["quota"], d["quarter_position"], d["deals"]
    known = [x for x in deals if x["stage"] in STAGES]
    unknown = [x for x in deals if x["stage"] not in STAGES]
    total = sum(x["value"] for x in deals)
    cov = total / quota
    target = TARGETS[pos]
    weighted = sum(x["value"] * close_prob(x["stage"]) for x in known)
    findings = []

    def add(rule, severity, found, threshold, fix):
        findings.append({"rule": rule, "severity": severity, "found": found, "threshold": threshold, "fix": fix})

    if cov < target:
        gap = target * quota - total
        add("Coverage below target", "critical" if cov < target * 0.75 else "warning",
            f"{cov:.2f}x = {money(total)} pipeline / {money(quota)} quota at {pos}",
            f"{target}x at {pos} (SKILL.md heuristic)",
            f"Add {money(gap)} of qualified pipeline to reach {target}x, or lower the forecast.")
    if weighted < quota and known:
        add("Weighted pipeline below quota", "warning",
            f"stage-weighted pipeline {money(weighted)} = {weighted / quota:.2f}x quota",
            "weighted pipeline >= quota (stage rates are internal heuristics)",
            f"Even if every stage converts at the heuristic rate, expect about {money(weighted)}; "
            f"find {money(quota - weighted)} more late-stage pipeline or reset the target.")
    dist = {}
    aged_total = 0
    for s in STAGES:
        ds = [x for x in known if x["stage"] == s]
        aged = [x for x in ds if x["age_days"] is not None and x["age_days"] > MAX_AGE[s]]
        dist[s] = {"deals": len(ds), "value": sum(x["value"] for x in ds),
                   "no_age": sum(1 for x in ds if x["age_days"] is None), "aged": len(aged)}
        for x in sorted(aged, key=lambda y: -y["age_days"]):
            aged_total += 1
            add("Deal past stage age limit", "warning",
                f"{x['name']}: {money(x['value'])} in {s} for {x['age_days']:.0f}d",
                f"{MAX_AGE[s]}d in {s} (internal heuristic)",
                f"Re-qualify '{x['name']}' against the {s} exit criteria this week; if it cannot be "
                f"moved to the next stage, close it lost or drop it from the forecast.")
    for s in ("discovery", "evaluation"):
        if dist[s]["deals"] == 0:
            add("Empty stage", "warning", f"no deals in {s}", f"at least 1 deal in {s}",
                f"Source {s}-stage opportunities now; late stages will drain without them.")
    for x in deals:
        if total > 0 and x["value"] / total >= 0.25:
            add("Single deal is 25%+ of pipeline", "warning",
                f"{x['name']}: {money(x['value'])} = {x['value'] / total * 100:.1f}% of pipeline",
                "no deal >= 25% of pipeline (internal heuristic)",
                f"Build {money(x['value'] - 0.25 * total)} of other pipeline so '{x['name']}' drops below 25%.")
    for x in unknown:
        add("Unrecognized stage", "warning", f"{x['name']}: stage '{x['stage']}' ({money(x['value'])})",
            f"stage in {', '.join(STAGES)}", "Map the deal to a recognized stage; it is counted in total pipeline but not in the stage analysis or weighting.")
    order = {"critical": 0, "warning": 1}
    return {
        "company": str(d.get("company", "unnamed")),
        "read": {"deals": len(deals), "recognized_stage": len(known), "unrecognized_stage": len(unknown),
                 "deals_without_age": sum(1 for x in deals if x["age_days"] is None)},
        "quota": quota, "quarter_position": pos, "total_pipeline": total,
        "coverage_ratio": round(cov, 2), "coverage_target": target,
        "weighted_pipeline": round(weighted, 0), "weighted_coverage": round(weighted / quota, 2),
        "stage_distribution": dist, "aged_deals": aged_total, "findings": findings,
        "next_actions": [f"{f['rule']}: {f['fix']}" for f in sorted(findings, key=lambda f: order[f["severity"]])][:3],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def text(r):
    L = [f"Pipeline coverage: {r['company']}",
         f"Read {r['read']['deals']} deals ({r['read']['recognized_stage']} with a recognized stage, "
         f"{r['read']['unrecognized_stage']} unrecognized, {r['read']['deals_without_age']} without age_days).",
         f"Quota {money(r['quota'])} | pipeline {money(r['total_pipeline'])} | coverage {r['coverage_ratio']}x "
         f"(target {r['coverage_target']}x at {r['quarter_position']}) | weighted {money(r['weighted_pipeline'])} "
         f"= {r['weighted_coverage']}x"]
    for s, i in r["stage_distribution"].items():
        L.append(f"  {s}: {i['deals']} deals, {money(i['value'])}, aged {i['aged']}")
    if r["findings"]:
        L.append("Findings:")
        for f in r["findings"]:
            L.append(f"  [{f['severity']}] {f['rule']}: {f['found']}")
            L.append(f"      threshold: {f['threshold']}")
            L.append(f"      fix: {f['fix']}")
        L.append("Next actions:")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append(r["verdict"])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Pipeline coverage vs quota, stage aging, concentration. "
                                 "Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON file with quota, quarter_position, deals")
    ap.add_argument("--input", help="JSON file (same as the positional argument)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given (pass a path or --input)")
        res = analyze(load(path))
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else text(res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
