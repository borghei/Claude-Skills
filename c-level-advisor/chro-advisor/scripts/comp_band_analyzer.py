#!/usr/bin/env python3
"""Compensation band analyzer: compa-ratio, band position, pay-gap flags, adjustment cost.

Compa-ratio = base_salary / band midpoint. Thresholds (0.90 low, 1.10 high, 0.05 gap) are
internal heuristics. Employees whose level has no valid band are reported, never skipped.
Exit codes: 0 all within band and no flags, 1 findings, 2 unusable input.
"""
import sys

from chro_io import Unusable, build_parser, emit, load_json, num, run

LOW, HIGH, GAP = 0.90, 1.10, 0.05


def analyse(data):
    bands, emps = data.get("bands"), data["employees"] if "employees" in data else None
    if not isinstance(bands, dict) or not bands or not isinstance(emps, list) or not emps:
        raise Unusable("expected 'bands' (object keyed by level) and 'employees' (list)")
    good = {}
    findings = []
    for lv, b in bands.items():
        mn, md, mx = (num(b.get(k)) if isinstance(b, dict) else None for k in ("min", "mid", "max"))
        if None in (mn, md, mx) or not 0 < mn <= md <= mx:
            findings.append({"rule": "invalid band", "subject": lv, "quote": repr(b),
                             "fix": f"set {lv} to numbers with 0 < min <= mid <= max"})
        else:
            good[lv] = (mn, md, mx)
    rows, cost = [], 0
    for i, e in enumerate(emps, 1):
        if not isinstance(e, dict):
            findings.append({"rule": "unreadable employee", "subject": f"#{i}", "quote": repr(e), "fix": "make it an object"})
            continue
        name, lv, sal = e.get("name") or f"#{i}", e.get("level"), num(e.get("base_salary"))
        if sal is None or sal <= 0:
            findings.append({"rule": "missing salary", "subject": name, "quote": f"base_salary={e.get('base_salary')!r}",
                             "fix": "supply base_salary as a positive number"})
            continue
        if lv not in good:
            findings.append({"rule": "no valid band for level", "subject": name, "quote": f"level={lv!r}, salary {sal:,.0f}",
                             "fix": f"add a band for {lv!r} to 'bands' or correct the level"})
            continue
        mn, md, mx = good[lv]
        cr = sal / md
        perf = e.get("performance_rating")
        adj, pos = 0, "in band"
        if sal < mn:
            pos, adj = "below band", mn - sal
            fix = f"raise base to at least the band minimum {mn:,.0f} (+{adj:,.0f}/yr)"
        elif sal > mx:
            pos = "above band"
            fix = f"freeze base until the band moves past {sal:,.0f}; pay any growth as equity or bonus, or re-level"
        elif cr < LOW:
            pos = "low in band"
            if isinstance(perf, (int, float)) and not isinstance(perf, bool) and perf >= 3:
                adj = LOW * md - sal
                fix = f"raise to compa-ratio {LOW:.2f} = {LOW * md:,.0f} (+{adj:,.0f}/yr)"
            else:
                fix = "performance_rating missing or below 3: no raise proposed; set the rating to size an adjustment"
        else:
            fix = None
        adj = max(0, round(adj))
        cost += adj
        rows.append({"name": name, "level": lv, "salary": sal, "band": [mn, md, mx], "compa_ratio": round(cr, 2),
                     "position": pos, "adjustment": adj, "gender": e.get("gender", "")})
        if fix:
            findings.append({"rule": f"{pos} (compa-ratio {cr:.2f}; heuristic low < {LOW})", "subject": name,
                             "quote": f"{lv} salary {sal:,.0f} vs band {mn:,.0f}-{md:,.0f}-{mx:,.0f}", "fix": fix})
    gaps = []
    for lv in sorted({r["level"] for r in rows}):
        m = [r["compa_ratio"] for r in rows if r["level"] == lv and r["gender"] == "M"]
        f = [r["compa_ratio"] for r in rows if r["level"] == lv and r["gender"] == "F"]
        if m and f:
            am, af = sum(m) / len(m), sum(f) / len(f)
            if abs(am - af) > GAP:
                gaps.append(lv)
                findings.append({"rule": f"average compa-ratio gap > {GAP} between M and F (internal heuristic, small n)",
                                 "subject": lv, "quote": f"M={am:.2f} (n={len(m)}) vs F={af:.2f} (n={len(f)})",
                                 "fix": f"review each {lv} salary in the lower group against role, tenure and performance; fix unexplained gaps in the next cycle"})
    ng = sum(1 for r in rows if r["gender"] not in ("M", "F"))
    within = sum(1 for r in rows if r["position"] != "below band" and r["position"] != "above band")
    pct = round(100 * within / len(rows)) if rows else 0
    actions = []
    if cost:
        actions.append(f"approve the adjustment budget of {cost:,.0f}/yr (below-band first)")
    if gaps:
        actions.append("review pay-gap levels: " + ", ".join(gaps))
    if any(r["position"] == "above band" for r in rows):
        actions.append("decide freeze or re-level for above-band employees")
    verdict = ("PASS: every employee has a valid band, none outside it, no pay-gap flag" if not findings
               else f"FIX {len(findings)} issues; {pct}% within band; adjustment cost {cost:,.0f}/yr")
    return {"verdict": verdict, "read": {"bands": len(good), "bands_invalid": len(bands) - len(good), "employees": len(emps),
            "analysed": len(rows), "gender_not_M_or_F": ng}, "analysis": rows, "pct_within_band": pct,
            "adjustment_cost_annual": cost, "findings": findings, "next_actions": actions[:3]}


def text(r):
    out = [r["verdict"], f"Read {r['read']['employees']} employees, analysed {r['read']['analysed']}, {r['read']['bands']} valid bands.", ""]
    for a in sorted(r["analysis"], key=lambda x: x["compa_ratio"]):
        out.append(f"  {a['name']:<18} {a['level']:<4} {a['salary']:>9,.0f}  compa {a['compa_ratio']:.2f}  {a['position']}")
    for f in r["findings"]:
        out += ["", f"- {f['subject']}: {f['rule']}", f"    input: {f['quote']}", f"    fix:   {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = build_parser("Analyze compensation bands from a JSON file.", "JSON file with 'bands' and 'employees'")
    args = p.parse_args(sys.argv[1:])
    return emit(args, (res := analyse(load_json(args, "employees"))), text(res))


if __name__ == "__main__":
    run(main)
