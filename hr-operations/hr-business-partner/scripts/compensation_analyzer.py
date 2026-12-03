#!/usr/bin/env python3
"""
Compensation Analyzer - band alignment, compa-ratio and pay-gap checks.

Reads an employee compensation CSV and flags employees below/above their pay
band, compa-ratios outside 0.85-1.15 and within-level pay gaps between groups.
Rows with an unreadable salary or no usable band are reported as skipped; they
are never counted as zero. Equity output is descriptive (group averages within
a level), not a statistical test. Gaps are not controlled for tenure or
performance. Use it to decide where to look, then review cases with Legal.

Usage:
    python compensation_analyzer.py comp_data.csv
    python compensation_analyzer.py --file comp_data.csv --group gender --format json

Input CSV columns:
    employee_id, level, salary          (required)
    band_min, band_max                  (needed to judge band position)
    band_midpoint                       (optional; midpoint of min/max if absent)
    department, gender, ethnicity, location   (optional)

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import csv
import json
import math
import os
import sys
from collections import defaultdict

MIN_GROUP_SIZE = 5       # smallest group reported (privacy and noise heuristic)
CR_LOW, CR_HIGH = 0.85, 1.15   # compa-ratio review range (heuristic)
GAP_PCT = 5.0            # within-level gap that triggers review (heuristic)
BELOW_BAND_SHARE = 5.0   # % of staff below band that is a systemic issue (heuristic)


class InputError(Exception):
    pass


def num(val):
    try:
        v = float(str(val).replace(",", "").replace("$", "").strip())
    except (ValueError, TypeError):
        return None
    return v if math.isfinite(v) else None


def peek_header(path):
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            return [h.strip() for h in (csv.DictReader(f).fieldnames or [])]
    except (OSError, UnicodeDecodeError, csv.Error):
        return []


def read_rows(path, group):
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            header = [h.strip() for h in (reader.fieldnames or [])]
    except (UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot read {path} as CSV: {e}")
    missing = {"employee_id", "salary", "level"} - set(header)
    if missing:
        raise InputError("missing required columns: " + ", ".join(sorted(missing)))
    if group is not None and group not in header:
        raise InputError(f"--group column '{group}' not in file (columns: {', '.join(header)})")
    rows = [{(k or "").strip(): (v or "").strip() for k, v in r.items()} for r in rows]
    rows = [r for r in rows if any(r.values())]
    if not rows:
        raise InputError("no data rows")
    return rows


def prepare(rows):
    emps, skipped = [], []
    for i, r in enumerate(rows, 2):
        eid = r.get("employee_id") or f"row{i}"
        sal = num(r.get("salary"))
        if sal is None or sal <= 0:
            skipped.append({"employee_id": eid, "reason": f"salary '{r.get('salary','')}' is not a positive number"})
            continue
        lo, hi, mid = num(r.get("band_min")), num(r.get("band_max")), num(r.get("band_midpoint"))
        if lo is not None and hi is not None and (lo <= 0 or hi < lo):
            lo = hi = None
        if mid is None and lo is not None and hi is not None:
            mid = (lo + hi) / 2
        has_band = lo is not None and hi is not None and mid is not None and mid > 0
        emps.append({
            "employee_id": eid, "level": r.get("level", ""), "department": r.get("department", ""),
            "salary": sal, "band_min": lo if has_band else None, "band_max": hi if has_band else None,
            "midpoint": mid if has_band else None,
            "compa_ratio": round(sal / mid, 3) if has_band else None,
            "group_row": r,
        })
    return emps, skipped


def avg(xs):
    return sum(xs) / len(xs) if xs else 0.0


def band_findings(emps):
    out = []
    for e in emps:
        if e["band_min"] is None:
            continue
        s, lo, hi, cr = e["salary"], e["band_min"], e["band_max"], e["compa_ratio"]
        if s < lo:
            out.append({"kind": "below_band", "employee_id": e["employee_id"], "value": f"salary {s:,.0f}",
                        "rule": f"below band minimum {lo:,.0f} (level {e['level']})",
                        "fix": f"Raise {e['employee_id']} from {s:,.0f} to at least {lo:,.0f} (+{lo - s:,.0f}) at the next cycle.",
                        "cost": lo - s})
        elif s > hi:
            out.append({"kind": "above_band", "employee_id": e["employee_id"], "value": f"salary {s:,.0f}",
                        "rule": f"above band maximum {hi:,.0f} (level {e['level']})",
                        "fix": f"Hold base for {e['employee_id']} ({s:,.0f}, {s - hi:,.0f} over max); pay further growth as bonus or review the level or band.",
                        "cost": 0})
        if cr < CR_LOW or cr > CR_HIGH:
            out.append({"kind": "compa_ratio", "employee_id": e["employee_id"], "value": f"compa-ratio {cr:.3f}",
                        "rule": f"outside {CR_LOW}-{CR_HIGH} (heuristic review range)",
                        "fix": (f"Review {e['employee_id']} for a market adjustment toward midpoint {e['midpoint']:,.0f}."
                                if cr < CR_LOW else
                                f"Review {e['employee_id']}: {s:,.0f} is {cr:.2f}x midpoint {e['midpoint']:,.0f}; confirm level or performance justifies it."),
                        "cost": 0})
    return out


def equity(emps, group):
    if group is None:
        return {"field": None, "groups_seen": {}, "suppressed_groups": {}, "sufficient_data": False,
                "reason": "no gender column in file and no --group given; equity analysis skipped",
                "findings": []}
    groups = defaultdict(list)
    for e in emps:
        v = e["group_row"].get(group, "")
        if v:
            groups[v].append(e)
    valid = {k: v for k, v in groups.items() if len(v) >= MIN_GROUP_SIZE}
    suppressed = {k: len(v) for k, v in groups.items() if len(v) < MIN_GROUP_SIZE}
    res = {"field": group, "groups_seen": {k: len(v) for k, v in groups.items()},
           "suppressed_groups": suppressed, "sufficient_data": len(valid) >= 2,
           "overall": [], "within_level": [], "findings": []}
    if not res["sufficient_data"]:
        res["reason"] = f"need 2 or more '{group}' groups with {MIN_GROUP_SIZE}+ people each"
        return res
    ref = max(valid, key=lambda g: avg([e["salary"] for e in valid[g]]))
    ref_avg = avg([e["salary"] for e in valid[ref]])
    for g, es in sorted(valid.items()):
        a = avg([e["salary"] for e in es])
        res["overall"].append({"group": g, "count": len(es), "avg_salary": round(a),
                               "gap_vs_reference_pct": round((a - ref_avg) / ref_avg * 100, 1),
                               "reference": g == ref})
    by_level = defaultdict(lambda: defaultdict(list))
    for g, es in valid.items():
        for e in es:
            by_level[e["level"]][g].append(e["salary"])
    for level, gs in sorted(by_level.items()):
        sized = {g: s for g, s in gs.items() if len(s) >= MIN_GROUP_SIZE}
        if len(sized) < 2:
            continue
        top = max(sized, key=lambda g: avg(sized[g]))
        top_avg = avg(sized[top])
        for g, s in sorted(sized.items()):
            if g == top:
                continue
            gap = (avg(s) - top_avg) / top_avg * 100
            row = {"level": level, "group": g, "reference": top, "count": len(s),
                   "avg_salary": round(avg(s)), "reference_avg_salary": round(top_avg),
                   "gap_pct": round(gap, 1)}
            res["within_level"].append(row)
            if abs(gap) > GAP_PCT:
                cost = (top_avg - avg(s)) * len(s)
                res["findings"].append({
                    "kind": "pay_gap", "employee_id": f"{level}/{g}",
                    "value": f"{g} avg {avg(s):,.0f} vs {top} avg {top_avg:,.0f} ({gap:+.1f}%)",
                    "rule": f"within-level gap beyond {GAP_PCT:g}% (heuristic), n={len(s)} vs {len(sized[top])}",
                    "fix": (f"Review each {g} salary at {level} against role scope, tenure and performance with Legal; "
                            f"closing the whole average gap would cost about {cost:,.0f}."),
                    "cost": 0})
    return res


def run(emps, skipped, group):
    findings = band_findings(emps)
    eq = equity(emps, group)
    findings += eq["findings"]
    with_band = [e for e in emps if e["band_min"] is not None]
    below = [e for e in with_band if e["salary"] < e["band_min"]]
    if with_band and len(below) / len(with_band) * 100 > BELOW_BAND_SHARE:
        findings.insert(0, {
            "kind": "systemic_below_band", "employee_id": "ALL",
            "value": f"{len(below)} of {len(with_band)} below band ({len(below)/len(with_band)*100:.1f}%)",
            "rule": f"more than {BELOW_BAND_SHARE:g}% of staff below minimum (heuristic)",
            "fix": f"Fund a band-minimum correction: {sum(e['band_min'] - e['salary'] for e in below):,.0f} total, or refresh the bands if market data is stale.",
            "cost": 0})
    crs = [e["compa_ratio"] for e in with_band]
    summary = {
        "employees_analyzed": len(emps), "with_band": len(with_band),
        "avg_salary": round(avg([e["salary"] for e in emps])),
        "avg_compa_ratio": round(avg(crs), 3) if crs else None,
        "below_band": len(below),
        "above_band": sum(1 for e in with_band if e["salary"] > e["band_max"]),
    }
    if skipped:
        findings.append({"kind": "data", "employee_id": f"{len(skipped)} rows", "value": "; ".join(f"{s['employee_id']}: {s['reason']}" for s in skipped[:5]),
                         "rule": "rows skipped (not counted as zero)", "fix": "Correct the salary values and rerun."})
    if len(with_band) < len(emps):
        findings.append({"kind": "data", "employee_id": f"{len(emps) - len(with_band)} rows",
                         "value": "no usable band_min/band_max", "rule": "band position and compa-ratio not computed",
                         "fix": "Add band_min and band_max for those employees' level."})
    order = {"systemic_below_band": 0, "below_band": 1, "pay_gap": 2, "above_band": 3, "compa_ratio": 4, "data": 5}
    findings.sort(key=lambda f: order[f["kind"]])
    actions = []
    for f in findings:
        if f["kind"] == "compa_ratio" and any(g["employee_id"] == f["employee_id"] and g["kind"] == "below_band" for g in findings):
            continue
        actions.append(f["fix"])
        if len(actions) == 3:
            break
    levels = defaultdict(list)
    for e in with_band:
        levels[e["level"]].append(e)
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
        "read": {"rows_read": len(emps) + len(skipped), "analyzed": len(emps), "skipped": skipped},
        "summary": summary,
        "by_level": [{"level": l, "count": len(es), "avg_salary": round(avg([e["salary"] for e in es])),
                      "avg_compa_ratio": round(avg([e["compa_ratio"] for e in es]), 3)} for l, es in sorted(levels.items())],
        "equity": {k: v for k, v in eq.items() if k != "findings"},
        "findings": findings,
        "next_actions": actions,
        "basis": "Thresholds are internal heuristics. Gaps are group averages within a level, not controlled for tenure or performance.",
    }


def text(res):
    r, s = res["read"], res["summary"]
    L = ["COMPENSATION CHECK", "",
         f"Read: {r['rows_read']} rows, {r['analyzed']} analyzed, {len(r['skipped'])} skipped; {s['with_band']} with a usable band"]
    L.append(f"Avg salary {s['avg_salary']:,}; avg compa-ratio {s['avg_compa_ratio'] if s['avg_compa_ratio'] is not None else 'n/a'}; "
             f"below band {s['below_band']}; above band {s['above_band']}")
    if res["by_level"]:
        L += ["", f"{'Level':<8}{'N':>4}{'Avg salary':>13}{'Avg CR':>8}"]
        L += [f"{b['level']:<8}{b['count']:>4}{b['avg_salary']:>13,}{b['avg_compa_ratio']:>8.3f}" for b in res["by_level"]]
    eq = res["equity"]
    L += ["", f"Equity by {eq['field'] or '(none)'}:"]
    if not eq["sufficient_data"]:
        L.append(f"  not assessed: {eq['reason']} (seen: {eq['groups_seen']})")
    else:
        for g in eq["overall"]:
            L.append(f"  {g['group']:<14} n={g['count']:<4} avg {g['avg_salary']:>9,}  {g['gap_vs_reference_pct']:+.1f}%" + (" (reference)" if g["reference"] else ""))
        for g in eq["within_level"]:
            L.append(f"  {g['level']}: {g['group']} {g['gap_pct']:+.1f}% vs {g['reference']}")
    if res["findings"]:
        L += ["", "Findings:"]
        for i, f in enumerate(res["findings"], 1):
            L.append(f"  {i}. {f['employee_id']}: {f['value']}; rule: {f['rule']}")
            L.append(f"     fix: {f['fix']}")
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", res["basis"], res["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Check compensation data for band alignment and pay gaps.")
    p.add_argument("input", nargs="?", help="compensation CSV (or use --file)")
    p.add_argument("--file", help="compensation CSV")
    p.add_argument("--group", default=None, help="column for equity analysis (default: gender if present, else skipped)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.file or a.input
    try:
        if not path:
            raise InputError("no input file given (pass a CSV path or --file)")
        group = a.group
        if group is None:
            group = "gender" if "gender" in peek_header(path) else None
        emps, skipped = prepare(read_rows(path, group))
        if not emps:
            raise InputError("no row has a usable salary")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    res = run(emps, skipped, group)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else text(res))
    return 0 if not res["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
