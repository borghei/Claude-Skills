#!/usr/bin/env python3
"""ICP Fit Scorer - check prospects against YOUR ideal customer profile.

The ICP comes from you (--icp file); there is no built-in profile. Each
criterion is either a numeric range {"min":..,"max":..,"weight":..} or a value
list {"values":[..],"weight":..}, grouped by category. A prospect field that is
absent is reported as missing and left out of the fit percentage (it is never
scored as zero); a prospect with under half of the ICP weight observable is
reported UNSCORED rather than graded.

Usage:
    python3 icp_fit_scorer.py prospects.json --icp icp.json
    python3 icp_fit_scorer.py prospects.json --icp icp.json --min-fit 70 --format json
    python3 icp_fit_scorer.py --demo            # labelled DEMO DATA

Exit codes: 0 every prospect fits, 1 at least one prospect misses or is
unscored, 2 unusable input.
"""

import argparse
import json
import sys

MIN_COVERAGE = 0.5  # internal heuristic: below this share of ICP weight observable, do not score

DEMO_ICP = {
    "firmographics": {
        "employees": {"min": 50, "max": 5000, "weight": 20},
        "industry": {"values": ["saas", "fintech"], "weight": 20},
        "geography": {"values": ["us", "uk"], "weight": 10},
    },
    "behavioral": {"pain_level": {"min": 3, "max": 5, "weight": 10}},
}
DEMO_PROSPECTS = [
    {"name": "TechStart Inc", "employees": 120, "industry": "saas", "geography": "us", "pain_level": 4},
    {"name": "BigCorp Ltd", "employees": 8000, "industry": "manufacturing", "geography": "uk", "pain_level": 2},
    {"name": "SmallBiz", "employees": 15, "industry": "retail"},
]


class InputError(Exception):
    pass


def load_json(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {what} {path}: {e}")
    if not text.strip():
        raise InputError(f"{what} {path} is empty")
    try:
        return json.loads(text)
    except ValueError as e:
        raise InputError(f"{what} {path} is not valid JSON: {e}")


def validate_icp(icp):
    if not isinstance(icp, dict) or not icp:
        raise InputError("ICP must be a non-empty object: {category: {criterion: {...}}}")
    rules = []
    for cat, crits in icp.items():
        if not isinstance(crits, dict):
            raise InputError(f"ICP category '{cat}' must be an object of criteria")
        for name, c in crits.items():
            if not isinstance(c, dict) or not (("min" in c and "max" in c) or "values" in c):
                raise InputError(f"ICP criterion '{name}' needs min+max or values")
            w = c.get("weight", 10)
            if not isinstance(w, (int, float)) or w <= 0:
                raise InputError(f"ICP criterion '{name}' has a non-positive weight")
            rules.append((cat, name, c, w))
    return rules


def score_prospect(p, rules):
    total = sum(r[3] for r in rules)
    earned = assessed = 0.0
    crit = []
    for cat, name, c, w in rules:
        v = p.get(name)
        if v is None or v == "" or v == []:
            crit.append({"criterion": name, "status": "missing", "weight": w,
                         "fix": f"Collect '{name}' for this prospect before judging fit."})
            continue
        assessed += w
        if "values" in c:
            have = {str(x).lower() for x in (v if isinstance(v, list) else [v])}
            want = [str(x) for x in c["values"]]
            ok = bool(have & {x.lower() for x in want})
            rule = f"one of {want}"
            fix = f"Out of ICP on {name}. Either disqualify, or add \"{v if not isinstance(v, list) else v[0]}\" to the '{name}' values if it is a segment you serve."
        else:
            try:
                num = float(v)
            except (TypeError, ValueError):
                crit.append({"criterion": name, "status": "invalid", "value": v, "weight": w,
                             "rule": f"number between {c['min']} and {c['max']}",
                             "fix": f"'{name}' must be numeric; replace \"{v}\" with a number."})
                assessed -= w
                continue
            ok = c["min"] <= num <= c["max"]
            rule = f"between {c['min']} and {c['max']}"
            fix = (f"{name}={v} is {'below' if num < c['min'] else 'above'} the ICP range; "
                   f"disqualify, or change the range to include {v} if you serve this size.")
        if ok:
            earned += w
        crit.append({"criterion": name, "status": "match" if ok else "miss", "value": v, "weight": w,
                     "rule": rule, **({} if ok else {"fix": fix})})
    coverage = assessed / total
    fit = round(100 * earned / assessed, 1) if assessed else None
    return {"prospect": str(p.get("name") or p.get("company") or "unnamed"), "coverage_pct": round(100 * coverage, 1),
            "fit_pct": fit, "criteria": crit, "assessed_weight": assessed, "total_weight": total}


def verdict(r, min_fit):
    if r["fit_pct"] is None or r["coverage_pct"] < 100 * MIN_COVERAGE:
        return "UNSCORED"
    return "FIT" if r["fit_pct"] >= min_fit else "NOT_FIT"


def render(rep):
    L = [f"Read {rep['prospects_read']} prospects against {rep['criteria_in_icp']} ICP criteria "
         f"(fit threshold {rep['min_fit']}% is a heuristic; coverage = share of ICP weight we could observe)"]
    if rep.get("demo"):
        L.insert(0, "DEMO DATA - not your prospects")
    L.append("")
    for r in rep["results"]:
        fit = "n/a" if r["fit_pct"] is None else f"{r['fit_pct']:.0f}%"
        L.append(f"{r['prospect']}: {r['verdict']} (fit {fit}, coverage {r['coverage_pct']:.0f}%)")
        for c in r["criteria"]:
            if c["status"] == "match":
                L.append(f"    + {c['criterion']} = {c['value']} ({c['rule']})")
            elif c["status"] == "missing":
                L.append(f"    ? {c['criterion']} missing. Fix: {c['fix']}")
            else:
                L.append(f"    - {c['criterion']} = \"{c['value']}\" needs {c['rule']}. Fix: {c['fix']}")
    if rep["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    L += ["", rep["verdict"]]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check prospects against a user-supplied ICP (range and value-list criteria)")
    ap.add_argument("input", nargs="?", help="JSON file: list of prospects or {\"prospects\": [...]}")
    ap.add_argument("--icp", help="ICP config JSON (required unless --demo)")
    ap.add_argument("--min-fit", type=float, default=60.0, help="fit %% needed to count as FIT (default 60, heuristic)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    ap.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    a = ap.parse_args(argv)
    try:
        if a.demo:
            icp, data = DEMO_ICP, DEMO_PROSPECTS
        else:
            if not a.input or not a.icp:
                raise InputError("need a prospects file and --icp icp.json (or --demo)")
            icp, data = load_json(a.icp, "ICP"), load_json(a.input, "prospects")
        rules = validate_icp(icp)
        if isinstance(data, dict):
            data = data.get("prospects")
        if not isinstance(data, list) or not data or not all(isinstance(x, dict) for x in data):
            raise InputError("prospects must be a non-empty list of objects")
        names = {r[1] for r in rules}
        if not any(names & set(p) for p in data):
            raise InputError("no prospect has any field named in the ICP (" + ", ".join(sorted(names)) + ")")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    results = []
    for p in data:
        r = score_prospect(p, rules)
        r["verdict"] = verdict(r, a.min_fit)
        results.append(r)
    bad = [r for r in results if r["verdict"] != "PASS" and r["verdict"] != "FIT"]
    actions = []
    for r in sorted(bad, key=lambda r: (r["fit_pct"] is None, -(r["fit_pct"] or 0))):
        first = next((c for c in r["criteria"] if c["status"] in ("miss", "invalid", "missing")), None)
        if first:
            actions.append(f"{r['prospect']} ({r['verdict']}): {first['fix']}")
    rep = {"demo": a.demo, "prospects_read": len(results), "criteria_in_icp": len(rules), "min_fit": a.min_fit,
           "results": results, "next_actions": actions[:3],
           "verdict": "PASS" if not bad else f"FIX {len(bad)} of {len(results)} prospects outside ICP or unscored"}
    print(json.dumps(rep, indent=2) if (a.format == "json" or a.json_alias) else render(rep))
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())
