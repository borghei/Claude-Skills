#!/usr/bin/env python3
"""
Attrition Predictor - rank employees by a transparent, rule-based flight-risk heuristic.

This is NOT a trained model: the bands and weights below are uncalibrated heuristics, so use the
score to prioritise stay conversations, never to make decisions about an individual.
Factors whose columns are blank or absent are left out and the remaining weights are rescaled;
nothing is filled with a default.

Usage:
    python3 attrition_predictor.py employees.csv
    python3 attrition_predictor.py --file employees.csv --threshold 70 --format json
    python3 attrition_predictor.py employees.csv --top 20

Required columns: employee_id, tenure_months, salary_ratio_to_market, engagement_score
Optional columns: department, level, performance_rating (1-5), months_since_promotion,
                  manager_tenure_months, training_hours_ytd

Exit codes: 0 nobody at or above --threshold, 1 at least one employee at or above it,
            2 unusable input.
"""

import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from people_common import add_format, die, num, read_csv, want_json  # noqa: E402

# Internal heuristic weights (sum 100). Not derived from data.
WEIGHTS = {
    "compensation": 25,
    "promotion": 20,
    "engagement": 20,
    "tenure": 15,
    "manager": 10,
    "development": 10,
}
ACTION_FLOOR = 55  # a factor scoring below this is not worth an action (heuristic)

TENURE_BANDS = [
    (0, 6, 30, "New hire, settling in"),
    (6, 18, 60, "6-18 month window"),
    (18, 36, 40, "18-36 months"),
    (36, 60, 50, "36-60 months, may look externally"),
    (60, 120, 35, "Established"),
    (120, 10**6, 25, "Long tenure"),
]

# column -> (min, max) accepted range
RANGES = {
    "tenure_months": (0, 1200),
    "salary_ratio_to_market": (0.2, 3.0),
    "engagement_score": (1, 5),
    "performance_rating": (1, 5),
    "months_since_promotion": (0, 1200),
    "manager_tenure_months": (0, 1200),
    "training_hours_ytd": (0, 2000),
}


def band(value, cuts):
    for limit, score, label in cuts:
        if value >= limit:
            return score, label
    return cuts[-1][1], cuts[-1][2]


def f_comp(r):
    return band(r, [(1.05, 10, "Above market"), (0.95, 25, "At market"), (0.90, 55, "Slightly below market"),
                    (0.85, 75, "Below market"), (0, 95, "Significantly below market")])


def f_promo(m):
    for hi, s, lab in [(12, 10, "Recently promoted"), (24, 30, "Within normal cycle"),
                       (36, 55, "Approaching stagnation"), (48, 75, "Promotion overdue")]:
        if m <= hi:
            return s, lab
    return 90, "Significant stagnation"


def f_eng(e):
    return band(e, [(4.5, 10, "Highly engaged"), (4.0, 25, "Engaged"), (3.5, 45, "Neutral"),
                    (3.0, 70, "Disengaged"), (0, 90, "Highly disengaged")])


def f_tenure(m):
    for lo, hi, s, lab in TENURE_BANDS:
        if lo <= m < hi:
            return s, lab
    return 25, "Long tenure"


def f_mgr(m):
    return band(m, [(24, 15, "Stable manager"), (12, 30, "Moderate manager tenure"),
                    (6, 55, "Recent manager change"), (0, 80, "Very new manager")])


def f_dev(h):
    return band(h, [(40, 10, "Strong development"), (20, 30, "Adequate development"),
                    (10, 55, "Below average development"), (0, 80, "Minimal development")])


def fix_for(factor, v):
    """Concrete action tied to the employee's own value."""
    if factor == "compensation":
        pct = (0.95 / v - 1) * 100
        return f"Review pay: ratio {v:.2f} -> 0.95 needs about +{pct:.0f}% (pay ratio target is a heuristic)"
    if factor == "promotion":
        return f"Run a promotion-readiness review now: {v:.0f} months since last promotion (flag line 36)"
    if factor == "engagement":
        return f"Hold a stay interview within 2 weeks: engagement {v:.1f}/5 is below 3.5"
    if factor == "tenure":
        if v < 18:
            return f"Career-path conversation before month 18 ({18 - v:.0f} months left)"
        return f"Career-path conversation: {v:.0f} months in role window with elevated base risk"
    if factor == "manager":
        return f"Add skip-level check-ins until the manager reaches 12 months ({max(0, 12 - v):.0f} left)"
    return f"Book {max(0, 20 - v):.0f} more training hours (has {v:.0f} YTD, line is 20)"


def score_row(vals):
    """vals: dict of column -> float|None. Returns dict or None when nothing scorable."""
    spec = [
        ("compensation", "salary_ratio_to_market", f_comp, "ratio"),
        ("promotion", "months_since_promotion", f_promo, "months"),
        ("engagement", "engagement_score", f_eng, "score"),
        ("tenure", "tenure_months", f_tenure, "months"),
        ("manager", "manager_tenure_months", f_mgr, "months"),
        ("development", "training_hours_ytd", f_dev, "hrs"),
    ]
    factors, missing = [], []
    for name, col, fn, unit in spec:
        v = vals.get(col)
        if v is None:
            missing.append(col)
            continue
        s, lab = fn(v)
        factors.append({"factor": name, "score": s, "weight": WEIGHTS[name], "value": v,
                        "detail": f"{lab} ({col}={v:g})", "fix": fix_for(name, v) if s >= ACTION_FLOOR else None})
    wsum = sum(f["weight"] for f in factors)
    overall = sum(f["score"] * f["weight"] for f in factors) / wsum
    perf = vals.get("performance_rating")
    if perf is not None and perf >= 4.0 and overall > 50:
        overall = min(100, overall * 1.1)  # heuristic: losing a strong performer costs more
    overall = round(overall, 1)
    level = "CRITICAL" if overall >= 75 else "HIGH" if overall >= 50 else "MEDIUM" if overall >= 30 else "LOW"
    factors.sort(key=lambda f: f["score"] * f["weight"], reverse=True)
    return {"risk_score": overall, "risk_level": level, "performance_rating": perf,
            "factor_coverage_pct": round(wsum, 0), "missing_factors": missing,
            "top_risk_factors": factors[:3], "all_factors": factors}


def parse_rows(rows, header):
    scored, skipped, seen, dupes = [], [], set(), []
    cols = list(RANGES)
    for i, row in enumerate(rows, start=2):  # line 1 is the header
        eid = row.get("employee_id", "")
        if not eid:
            skipped.append(f"line {i}: employee_id is blank")
            continue
        vals, bad = {}, None
        for c in cols:
            if c not in header:
                vals[c] = None
                continue
            v, st = num(row.get(c))
            if st == "invalid":
                bad = f"line {i} ({eid}): {c}={row.get(c)!r} is not a number"
                break
            lo, hi = RANGES[c]
            if v is not None and not (lo <= v <= hi):
                bad = f"line {i} ({eid}): {c}={v:g} outside accepted range {lo}-{hi}"
                break
            vals[c] = v
        if bad is None:
            for c in ("tenure_months", "salary_ratio_to_market", "engagement_score"):
                if vals[c] is None:
                    bad = f"line {i} ({eid}): required value {c} is blank"
                    break
        if bad:
            skipped.append(bad)
            continue
        if eid in seen:
            dupes.append(eid)
        seen.add(eid)
        res = score_row(vals)
        res.update({"employee_id": eid, "department": row.get("department", ""), "level": row.get("level", "")})
        scored.append(res)
    return scored, skipped, dupes


def summarise(results, threshold=75):
    n = len(results)
    dist = {k: sum(1 for r in results if r["risk_level"] == k) for k in ("CRITICAL", "HIGH", "MEDIUM", "LOW")}
    by_dept = defaultdict(list)
    for r in results:
        by_dept[r["department"] or "Unknown"].append(r["risk_score"])
    depts = [{"department": d, "employee_count": len(s), "avg_risk_score": round(sum(s) / len(s), 1),
              f"at_or_above_{threshold:g}": sum(1 for x in s if x >= threshold)} for d, s in by_dept.items()]
    depts.sort(key=lambda d: d["avg_risk_score"], reverse=True)
    return {"employees_scored": n, "risk_distribution": dist,
            "avg_risk_score": round(sum(r["risk_score"] for r in results) / n, 1),
            "high_performers_at_risk": sum(1 for r in results if (r["performance_rating"] or 0) >= 4.0
                                           and r["risk_level"] in ("CRITICAL", "HIGH")),
            "department_summary": depts}


def next_actions(flagged, summary, skipped):
    acts = []
    if flagged:
        top = flagged[0]
        acts.append(f"Start with {top['employee_id']} (risk {top['risk_score']}): "
                    f"{(top['top_risk_factors'][0]['fix'] or top['top_risk_factors'][0]['detail'])}")
    if summary["high_performers_at_risk"]:
        acts.append(f"Hold stay interviews for the {summary['high_performers_at_risk']} high performer(s) rated 4+ at HIGH/CRITICAL risk.")
    if skipped:
        acts.append(f"Fix {len(skipped)} unscored row(s) listed under 'Not scored' and re-run.")
    return acts[:3]


def main():
    p = argparse.ArgumentParser(description="Rank employees by a rule-based attrition-risk heuristic (not a trained model).")
    p.add_argument("input", nargs="?", help="employee CSV (or use --file / --input); '-' reads stdin")
    p.add_argument("--file", "--input", dest="file", help="employee CSV")
    p.add_argument("--threshold", type=float, default=50, help="flag employees scoring at or above this, 0-100 scale (default 50)")
    p.add_argument("--top", type=int, default=None, help="list only the N highest-risk flagged employees")
    add_format(p)
    a = p.parse_args()

    path = a.file or a.input
    if not path:
        die("no input file: pass employees.csv or --file employees.csv")
    if not (1 < a.threshold <= 100):
        die(f"--threshold {a.threshold} is outside the 0-100 scale (e.g. --threshold 70)")
    if a.top is not None and a.top < 1:
        die("--top must be 1 or more")

    rows, header = read_csv(path, ["employee_id", "tenure_months", "salary_ratio_to_market", "engagement_score"], "employee CSV")
    results, skipped, dupes = parse_rows(rows, header)
    if not results:
        die(f"none of {len(rows)} rows could be scored; first problem: {skipped[0] if skipped else 'unknown'}")
    results.sort(key=lambda r: r["risk_score"], reverse=True)
    summary = summarise(results, a.threshold)
    flagged = [r for r in results if r["risk_score"] >= a.threshold]
    shown = flagged[:a.top] if a.top else flagged
    verdict = (f"FIX {len(flagged)} of {len(results)} employees at or above risk {a.threshold:g}"
               if flagged else f"PASS: no employee at or above risk {a.threshold:g}")
    actions = next_actions(flagged, summary, skipped)
    table = ["| employee_id | department | risk | level | first action |", "|---|---|---|---|---|"]
    for r in shown:
        f0 = r["top_risk_factors"][0]
        table.append(f"| {r['employee_id']} | {r['department']} | {r['risk_score']} | {r['risk_level']} | {f0['fix'] or 'monitor'} |")
    table_md = "\n".join(table)

    if want_json(a):
        print(json.dumps({
            "verdict": verdict, "exit_code": 1 if flagged else 0,
            "read": {"rows": len(rows), "scored": len(results), "not_scored": skipped, "duplicate_ids": sorted(set(dupes))},
            "method": "rule-based heuristic; weights and bands are uncalibrated, not a trained model",
            "threshold": a.threshold, "summary": summary, "flagged_employees": shown,
            "next_actions": actions, "artifact": {"retention_actions_markdown": table_md},
        }, indent=2))
    else:
        d = summary["risk_distribution"]
        out = [f"Read {len(rows)} rows, scored {len(results)}, not scored {len(skipped)}"
               f" (method: rule-based heuristic, weights uncalibrated)", verdict, ""]
        out.append(f"Distribution: CRITICAL {d['CRITICAL']}  HIGH {d['HIGH']}  MEDIUM {d['MEDIUM']}  LOW {d['LOW']}"
                   f"   avg {summary['avg_risk_score']}")
        out.append("")
        out.append("Departments (highest average first):")
        for dp in summary["department_summary"]:
            small = "  [n<5: individual-level]" if dp["employee_count"] < 5 else ""
            out.append(f"  {dp['department']:<20} n={dp['employee_count']:<3} avg {dp['avg_risk_score']}{small}")
        for r in shown:
            tag = " [rated 4+]" if (r["performance_rating"] or 0) >= 4 else ""
            out.append(f"\n{r['employee_id']} | {r['department']} | {r['risk_score']} {r['risk_level']}{tag}")
            for f in r["top_risk_factors"]:
                out.append(f"  - {f['detail']}  -> {f['fix'] or 'no action (factor below 55)'}")
            if r["missing_factors"]:
                out.append(f"  (not scored, blank: {', '.join(r['missing_factors'])})")
        if skipped:
            out.append("\nNot scored:")
            out += [f"  {s}" for s in skipped[:20]]
        if dupes:
            out.append(f"\nDuplicate employee_id: {', '.join(sorted(set(dupes)))}")
        if shown:
            out += ["", "Retention actions (paste-ready):", table_md]
        if actions:
            out += ["", "Next actions:"] + [f"  {i}. {x}" for i, x in enumerate(actions, 1)]
        out.append("")
        out.append(verdict)
        print("\n".join(out))
    sys.exit(1 if flagged else 0)


if __name__ == "__main__":
    main()
