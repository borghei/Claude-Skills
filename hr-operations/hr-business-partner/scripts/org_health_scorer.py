#!/usr/bin/env python3
"""
Org Health Scorer - check department people metrics against heuristic thresholds.

Reads a CSV with one row per department and reports, for each department, which
metrics breach a threshold, the exact value that did, and the action to take.
A department is only scored on a dimension when ALL of that dimension's metrics
are present in the file. Missing or unparseable metrics are reported as missing;
they are never replaced with a default. Dimension weights and thresholds are
internal heuristics (stated in the output), not published benchmarks.

Usage:
    python org_health_scorer.py org_metrics.csv
    python org_health_scorer.py --file org_metrics.csv --format json
    python org_health_scorer.py org_metrics.csv --threshold 60

Input CSV columns (department is required; every metric is optional):
    department, headcount,
    voluntary_turnover_pct, regrettable_turnover_pct   (retention, 0-100)
    engagement_score (0-100), enps (-100..100)          (engagement)
    high_performer_pct, low_performer_pct               (performance, 0-100)
    promotion_rate_pct (0-100), training_hours_avg      (development)
    compa_ratio_avg                                     (compensation, 0.3-2.5)
    open_role_pct (0-100), span_of_control, manager_score (1-5)   (structure)

Exit codes: 0 no findings, 1 findings (a threshold breach, a department below
--threshold, or a department with too little data to score), 2 unusable input.
"""

import argparse
import csv
import json
import os
import sys

# (heuristic) dimension weights, percent
DIMENSION_WEIGHTS = {
    "retention": 25, "engagement": 25, "performance": 15,
    "development": 15, "compensation": 10, "structure": 10,
}
MIN_DIMENSIONS = 3  # fewer scored dimensions than this => department not scored

# field -> (low, high) accepted range; values outside are treated as unparseable
RANGES = {
    "headcount": (0, 1e6),
    "voluntary_turnover_pct": (0, 100), "regrettable_turnover_pct": (0, 100),
    "engagement_score": (0, 100), "enps": (-100, 100),
    "high_performer_pct": (0, 100), "low_performer_pct": (0, 100),
    "promotion_rate_pct": (0, 100), "training_hours_avg": (0, 2000),
    "compa_ratio_avg": (0.3, 2.5), "open_role_pct": (0, 100),
    "span_of_control": (0, 200), "manager_score": (1, 5),
}

DIMENSION_FIELDS = {
    "retention": ["voluntary_turnover_pct", "regrettable_turnover_pct"],
    "engagement": ["engagement_score", "enps"],
    "performance": ["high_performer_pct", "low_performer_pct"],
    "development": ["promotion_rate_pct", "training_hours_avg"],
    "compensation": ["compa_ratio_avg"],
    "structure": ["open_role_pct", "span_of_control", "manager_score"],
}


class InputError(Exception):
    pass


# ---- dimension scores (0-100), heuristic bands ----

def score_retention(turnover, regrettable):
    t = 100 if turnover <= 8 else 85 if turnover <= 12 else 70 if turnover <= 15 else 50 if turnover <= 20 else 30 if turnover <= 25 else 15
    r = 100 if regrettable <= 15 else 80 if regrettable <= 25 else 60 if regrettable <= 35 else 35
    return round(t * 0.6 + r * 0.4)


def score_engagement(eng, enps):
    e = 100 if eng >= 80 else 80 if eng >= 70 else 60 if eng >= 60 else 40 if eng >= 50 else 20
    n = 100 if enps >= 40 else 80 if enps >= 20 else 55 if enps >= 0 else 30 if enps >= -20 else 15
    return round(e * 0.6 + n * 0.4)


def score_performance(high, low):
    if 15 <= high <= 25:
        h = 100
    elif 10 <= high < 15 or 25 < high <= 35:
        h = 75
    else:
        h = 50
    if 5 <= low <= 10:
        l = 100
    elif 3 <= low < 5:
        l = 80
    elif low < 3:
        l = 60
    elif low <= 20:
        l = 50
    else:
        l = 30
    return round(h * 0.6 + l * 0.4)


def score_development(promo, hours):
    p = 100 if 8 <= promo <= 15 else 70 if 5 <= promo < 8 or promo > 15 else 40
    t = 100 if hours >= 40 else 80 if hours >= 25 else 60 if hours >= 15 else 35
    return round(p * 0.5 + t * 0.5)


def score_compensation(cr):
    if 0.95 <= cr <= 1.05:
        return 100
    if 0.90 <= cr < 0.95 or 1.05 < cr <= 1.10:
        return 80
    if 0.85 <= cr < 0.90 or 1.10 < cr <= 1.15:
        return 60
    if 0.80 <= cr < 0.85:
        return 40
    return 25


def score_structure(open_pct, span, mgr):
    o = 100 if open_pct <= 5 else 75 if open_pct <= 10 else 50 if open_pct <= 15 else 25
    if 5 <= span <= 8:
        s = 100
    elif 4 <= span < 5 or 8 < span <= 10:
        s = 75
    elif 3 <= span < 4 or 10 < span <= 12:
        s = 50
    else:
        s = 30
    m = 100 if mgr >= 4.0 else 75 if mgr >= 3.5 else 50 if mgr >= 3.0 else 30
    return round(o * 0.3 + s * 0.3 + m * 0.4)


SCORERS = {
    "retention": score_retention, "engagement": score_engagement,
    "performance": score_performance, "development": score_development,
    "compensation": score_compensation, "structure": score_structure,
}

# threshold checks: (dimension, field, test, rule text, fix text template)
# fix templates may use {dept} and {value}
CHECKS = [
    ("retention", "voluntary_turnover_pct", lambda v: v > 15, "> 15% voluntary turnover (heuristic)",
     "Run stay interviews with the top performers in {dept} this month and pull exit reasons by manager; target below 15%."),
    ("retention", "regrettable_turnover_pct", lambda v: v > 30, "> 30% of exits regrettable (heuristic)",
     "Review the regrettable exits in {dept} for a common manager or pay band; open counter-offer review for the next at-risk high performer."),
    ("engagement", "engagement_score", lambda v: v < 65, "< 65 of 100 (heuristic)",
     "Hold a survey read-out in {dept} within 30 days and commit to the two lowest-scoring items with an owner and date."),
    ("engagement", "enps", lambda v: v < 10, "eNPS < 10 (heuristic)",
     "Interview detractors in {dept} (5 conversations) and publish one change in response."),
    ("performance", "high_performer_pct", lambda v: v > 35, "> 35% rated high (heuristic; rating inflation)",
     "Re-calibrate {dept}: each top rating needs two documented behavioral examples; expect a lower share."),
    ("performance", "low_performer_pct", lambda v: v < 3, "< 3% rated low (heuristic; no differentiation)",
     "Ask {dept} managers to justify an all-high distribution with evidence in the next calibration."),
    ("performance", "low_performer_pct", lambda v: v > 15, "> 15% rated low (heuristic)",
     "Check whether {dept} has a role-fit or hiring-quality problem before opening performance plans in bulk."),
    ("development", "promotion_rate_pct", lambda v: v < 5, "< 5% annual promotion rate (heuristic)",
     "List employees in {dept} past their level's typical tenure and review each for promotion or a stated gap."),
    ("development", "training_hours_avg", lambda v: v < 15, "< 15 training hours per head (heuristic)",
     "Set a 20-hour per-head learning budget for {dept} and book the first sessions this quarter."),
    ("compensation", "compa_ratio_avg", lambda v: v < 0.90, "compa-ratio < 0.90",
     "Run compensation_analyzer.py on {dept} and fund market adjustments for everyone below band minimum first."),
    ("compensation", "compa_ratio_avg", lambda v: v > 1.10, "compa-ratio > 1.10",
     "Check {dept} for employees above band maximum; freeze merit increases there or re-band the role."),
    ("structure", "open_role_pct", lambda v: v > 10, "> 10% of headcount open (heuristic)",
     "Prioritize the open roles in {dept} by revenue impact and close or freeze the bottom third."),
    ("structure", "span_of_control", lambda v: v < 4 or v > 10, "span outside 4-10 (heuristic)",
     "Re-cut reporting lines in {dept} toward 5-8 direct reports per manager."),
    ("structure", "manager_score", lambda v: v < 3.5, "manager score < 3.5 of 5 (heuristic)",
     "Start a manager coaching track in {dept} and re-survey in two quarters."),
]


def parse_value(raw, field):
    """Return float or None (blank/unparseable/out of range)."""
    if raw is None or not str(raw).strip():
        return None
    try:
        v = float(str(raw).strip().rstrip("%"))
    except ValueError:
        return None
    lo, hi = RANGES[field]
    return v if lo <= v <= hi else None


def read_rows(path):
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            header = [h.strip() for h in (reader.fieldnames or [])]
    except (UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot read {path} as CSV: {e}")
    if "department" not in header:
        raise InputError("missing required column 'department' (found: %s)" % (", ".join(header) or "none"))
    if not any(h in RANGES for h in header):
        raise InputError("no metric columns found; expected at least one of: " + ", ".join(RANGES))
    rows = [{(k or "").strip(): v for k, v in r.items()} for r in rows]
    rows = [r for r in rows if (r.get("department") or "").strip()]
    if not rows:
        raise InputError("no data rows with a department name")
    return rows


def score_department(row):
    dept = row["department"].strip()
    vals, missing = {}, []
    for field in RANGES:
        if field == "headcount":
            continue
        v = parse_value(row.get(field), field)
        if v is None:
            missing.append({"field": field, "raw": (row.get(field) or "").strip()})
        else:
            vals[field] = v
    hc = parse_value(row.get("headcount"), "headcount")

    dims = {}
    for dim, fields in DIMENSION_FIELDS.items():
        if all(f in vals for f in fields):
            dims[dim] = SCORERS[dim](*[vals[f] for f in fields])

    findings = []
    for dim, field, test, rule, fix in CHECKS:
        if field in vals and test(vals[field]):
            findings.append({
                "department": dept, "dimension": dim, "field": field, "value": vals[field],
                "rule": rule, "fix": fix.format(dept=dept, value=vals[field]),
            })

    overall = None
    if len(dims) >= MIN_DIMENSIONS:
        wsum = sum(DIMENSION_WEIGHTS[d] for d in dims)
        overall = round(sum(dims[d] * DIMENSION_WEIGHTS[d] for d in dims) / wsum)
    return {
        "department": dept,
        "headcount": int(hc) if hc is not None else None,
        "overall_score": overall,
        "dimensions_scored": sorted(dims),
        "dimension_scores": dims,
        "missing_metrics": missing,
        "findings": findings,
    }


def run(rows, threshold):
    depts = [score_department(r) for r in rows]
    findings, notes = [], []
    for d in depts:
        findings.extend(d["findings"])
        if d["overall_score"] is None:
            notes.append({
                "department": d["department"], "dimension": "data", "field": "metrics",
                "value": f"{len(d['dimensions_scored'])} of {len(DIMENSION_FIELDS)} dimensions complete",
                "rule": f"need at least {MIN_DIMENSIONS} complete dimensions to score",
                "fix": "Fill these columns for %s: %s." % (
                    d["department"], ", ".join(m["field"] for m in d["missing_metrics"]) or "all metric columns"),
            })
        elif d["overall_score"] < threshold:
            notes.append({
                "department": d["department"], "dimension": "overall", "field": "overall_score",
                "value": d["overall_score"], "rule": f"score below --threshold {threshold:g}",
                "fix": "Work the findings listed for %s, highest-weight dimension first." % d["department"],
            })
    all_findings = findings + notes
    scored = [d for d in depts if d["overall_score"] is not None]
    tot_hc = sum(d["headcount"] or 0 for d in scored)
    if scored:
        if tot_hc:
            org = round(sum(d["overall_score"] * (d["headcount"] or 0) for d in scored) / tot_hc)
        else:
            org = round(sum(d["overall_score"] for d in scored) / len(scored))
    else:
        org = None
    weight = {"retention": 0, "engagement": 1, "performance": 2, "development": 3, "compensation": 4, "structure": 5}
    ranked = sorted(all_findings, key=lambda f: (f["dimension"] == "data", -DIMENSION_WEIGHTS.get(f["dimension"], 0)))
    actions = []
    for f in ranked:
        if f["fix"] not in actions:
            actions.append(f["fix"])
        if len(actions) == 3:
            break
    return {
        "verdict": "PASS" if not all_findings else f"FIX {len(all_findings)} issues",
        "read": {"departments": len(depts), "scored": len(scored),
                 "unscored": [d["department"] for d in depts if d["overall_score"] is None]},
        "org_score_headcount_weighted": org,
        "basis": "Weights and thresholds are internal heuristics, not published benchmarks.",
        "departments": depts,
        "findings": all_findings,
        "next_actions": actions,
    }


def format_text(res, threshold):
    L = ["ORG HEALTH CHECK", ""]
    r = res["read"]
    L.append(f"Read: {r['departments']} departments, {r['scored']} scored"
             + (f", not scored: {', '.join(r['unscored'])}" if r["unscored"] else ""))
    if res["org_score_headcount_weighted"] is not None:
        L.append(f"Org score (headcount-weighted, heuristic): {res['org_score_headcount_weighted']}/100")
    L.append(res["basis"])
    L.append("")
    L.append(f"{'Department':<22} {'HC':>5} {'Score':>6}  Scored dimensions (score)")
    for d in sorted(res["departments"], key=lambda x: (x["overall_score"] is None, x["overall_score"] or 0)):
        s = "n/a" if d["overall_score"] is None else str(d["overall_score"])
        dims = ", ".join(f"{k} {v}" for k, v in d["dimension_scores"].items()) or "none"
        L.append(f"{d['department']:<22} {d['headcount'] if d['headcount'] is not None else '?':>5} {s:>6}  {dims}")
    miss = [(d["department"], d["missing_metrics"]) for d in res["departments"] if d["missing_metrics"]]
    if miss:
        L += ["", "Missing or unparseable metrics (not scored, not defaulted):"]
        for name, ms in miss:
            L.append(f"  {name}: " + ", ".join(m["field"] + (f" (got '{m['raw']}')" if m["raw"] else "") for m in ms))
    if res["findings"]:
        L += ["", "Findings:"]
        for i, f in enumerate(res["findings"], 1):
            L.append(f"  {i}. [{f['department']}] {f['field']} = {f['value']}  rule: {f['rule']}")
            L.append(f"     fix: {f['fix']}")
        L += ["", "Next actions:"]
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L += ["", res["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Check department people metrics against heuristic thresholds.")
    p.add_argument("input", nargs="?", help="org metrics CSV (or use --file)")
    p.add_argument("--file", help="org metrics CSV")
    p.add_argument("--threshold", type=float, default=65, help="flag departments scoring below this (default: 65)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.error = lambda m: (print(f"BLOCKED: {m.splitlines()[0]}", file=sys.stderr), sys.exit(2))
    a = p.parse_args()
    path = a.file or a.input
    fmt = "json" if a.json else a.format
    try:
        if not path:
            raise InputError("no input file given (pass a CSV path or --file)")
        rows = read_rows(path)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    res = run(rows, a.threshold)
    print(json.dumps(res, indent=2) if fmt == "json" else format_text(res, a.threshold))
    return 0 if not res["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
