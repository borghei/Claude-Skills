#!/usr/bin/env python3
"""
Headcount Planner - quarter-by-quarter headcount plan from growth and attrition rates.

Per department: expected attrition (backfills) + growth hires + approved open roles (filled in Q1)
are the hires needed; an optional --hiring-capacity caps hires per quarter per department.
Fractional attrition/growth is accumulated and rounded cumulatively, so small departments are not
inflated by per-quarter rounding. Costs are shown only when avg_cost_per_hire / avg_salary are in
the file; nothing is defaulted.

Usage:
    python3 headcount_planner.py workforce.csv --growth 0.15 --attrition 0.12
    python3 headcount_planner.py --file workforce.csv --growth 0.15 --attrition 0.12 --hiring-capacity 3 --format json

Columns: department, current_headcount (required); open_roles, attrition_rate, growth_rate
         (annual fractions, override the flags per row), hiring_capacity (hires per quarter,
         overrides --hiring-capacity per row), avg_cost_per_hire, avg_salary (optional).

Exit codes: 0 every department reaches its target, 1 at least one department falls short of
            its target (capacity-limited), 2 unusable input.
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from people_common import add_format, die, num, read_csv, want_json  # noqa: E402


def rnd(x):
    return int(math.floor(x + 0.5))


def project(hc, open_roles, growth, attr, quarters, cap):
    """Run the quarter loop. Returns (plan rows, final headcount)."""
    plan, running = [], hc
    cum_attr = cum_grow = 0.0
    done_attr = done_grow = 0
    for q in range(1, quarters + 1):
        cum_attr += running * attr / 4
        cum_grow += hc * growth / 4
        a = rnd(cum_attr) - done_attr
        g = rnd(cum_grow) - done_grow
        done_attr += a
        done_grow += g
        op = open_roles if q == 1 else 0
        need = a + g + op
        hires = min(need, cap) if cap is not None else need
        end = running + hires - a
        plan.append({"quarter": f"Q{q}", "start_headcount": running, "expected_attrition": a,
                     "growth_hires": g, "open_role_fills": op, "hires_needed": need,
                     "hires": hires, "unfilled": need - hires, "end_headcount": end})
        running = end
    return plan, running


def forecast(row, line, g_default, a_default, quarters, cap_default):
    name = row["department"]
    hc, st = num(row.get("current_headcount"))
    if st != "ok" or hc < 0 or hc != int(hc):
        return None, f"line {line} ({name or '?'}): current_headcount={row.get('current_headcount')!r} is not a whole number >= 0"
    hc = int(hc)
    out = {}
    for col, default in (("attrition_rate", a_default), ("growth_rate", g_default)):
        v, st = num(row.get(col))
        if st == "invalid":
            return None, f"line {line} ({name}): {col}={row.get(col)!r} is not a number"
        v = default if v is None else v
        if v is None:
            return None, f"line {line} ({name}): no {col} in the row and no --{'attrition' if col.startswith('a') else 'growth'} flag"
        if not -1 <= v <= 1.5 or (col == "attrition_rate" and v < 0):
            return None, f"line {line} ({name}): {col}={v:g} must be an annual fraction (0.12 = 12%), not a percent"
        out[col] = v
    cap, st = num(row.get("hiring_capacity"))
    if st == "invalid" or (cap is not None and (cap < 0 or cap != int(cap))):
        return None, f"line {line} ({name}): hiring_capacity={row.get('hiring_capacity')!r} is not a whole number >= 0"
    cap = int(cap) if cap is not None else cap_default
    orv, st = num(row.get("open_roles"))
    if st == "invalid" or (orv is not None and (orv < 0 or orv != int(orv))):
        return None, f"line {line} ({name}): open_roles={row.get('open_roles')!r} is not a whole number >= 0"
    open_roles = int(orv or 0)
    cost, cst = num(row.get("avg_cost_per_hire"))
    sal, sst = num(row.get("avg_salary"))
    if "invalid" in (cst, sst):
        return None, f"line {line} ({name}): avg_cost_per_hire/avg_salary must be numeric"
    growth, attr = out["growth_rate"], out["attrition_rate"]
    target = rnd(hc * (1 + growth))
    plan, final = project(hc, open_roles, growth, attr, quarters, cap)
    total_hires = sum(p["hires"] for p in plan)
    uncapped_plan, _ = project(hc, open_roles, growth, attr, quarters, None)
    needed_cap = max(p["hires_needed"] for p in uncapped_plan)
    res = {"department": name, "current_headcount": hc, "open_roles": open_roles, "growth_rate": growth,
           "attrition_rate": attr, "hiring_capacity": cap, "target_headcount": target, "final_headcount": final,
           "gap_to_target": target - final, "total_hires": total_hires,
           "capacity_needed_per_quarter": needed_cap,
           "hiring_cost": round(total_hires * cost) if cost is not None else None,
           "net_new_salary_runrate": round((final - hc) * sal) if sal is not None else None,
           "quarterly_plan": plan}
    return res, None


def main():
    p = argparse.ArgumentParser(description="Quarter-by-quarter headcount plan.")
    p.add_argument("input", nargs="?", help="workforce CSV (or --file / --input); '-' reads stdin")
    p.add_argument("--file", "--input", dest="file", help="workforce CSV")
    p.add_argument("--growth", type=float, default=None, help="annual growth rate, 0.15 = 15%% (rows may override)")
    p.add_argument("--attrition", type=float, default=None, help="annual attrition rate, 0.12 = 12%% (rows may override)")
    p.add_argument("--quarters", type=int, default=4, help="quarters to plan (default 4)")
    p.add_argument("--hiring-capacity", type=int, default=None, help="max hires per quarter per department")
    add_format(p)
    a = p.parse_args()

    path = a.file or a.input
    if not path:
        die("no input file: pass workforce.csv or --file workforce.csv")
    if not 1 <= a.quarters <= 40:
        die("--quarters must be between 1 and 40")
    if a.hiring_capacity is not None and a.hiring_capacity < 0:
        die("--hiring-capacity must be 0 or more")
    for flag, val, lo in (("--growth", a.growth, -1), ("--attrition", a.attrition, 0)):
        if val is not None and not lo <= val <= 1.5:
            die(f"{flag} {val:g} must be an annual fraction (0.12 = 12%), not a percent")
    rows, _ = read_csv(path, ["department", "current_headcount"], "workforce CSV")

    fcs, bad = [], []
    for i, row in enumerate(rows, start=2):
        if not row.get("department"):
            bad.append(f"line {i}: department is blank")
            continue
        f, err = forecast(row, i, a.growth, a.attrition, a.quarters, a.hiring_capacity)
        (fcs.append(f) if f else bad.append(err))
    if not fcs:
        die(f"no department could be planned; first problem: {bad[0]}")

    short = [f for f in fcs if f["gap_to_target"] > 0]
    tot = lambda k: sum(f[k] for f in fcs)  # noqa: E731
    costs_known = all(f["hiring_cost"] is not None for f in fcs)
    sal_known = all(f["net_new_salary_runrate"] is not None for f in fcs)
    summary = {"current_headcount": tot("current_headcount"), "target_headcount": tot("target_headcount"),
               "projected_headcount": tot("final_headcount"), "total_hires": tot("total_hires"),
               "total_open_roles": tot("open_roles"),
               "hiring_cost": tot("hiring_cost") if costs_known else None,
               "net_new_salary_runrate": tot("net_new_salary_runrate") if sal_known else None}
    findings = []
    for f in short:
        findings.append({"department": f["department"],
                         "finding": (f"{f['department']}: plan ends at {f['final_headcount']} vs target {f['target_headcount']} "
                                     f"(short {f['gap_to_target']}) with hiring capacity {f['hiring_capacity']}/quarter"),
                         "fix": (f"Raise per-quarter hiring capacity for {f['department']} to "
                                 f"{f['capacity_needed_per_quarter']} (needed in the busiest quarter), or lower its growth target")})
    verdict = (f"FIX {len(short)} of {len(fcs)} departments miss their target headcount" if short
               else f"PASS: all {len(fcs)} departments reach their target headcount")
    actions = [x["fix"] for x in findings][:3]
    if bad and len(actions) < 3:
        actions.append(f"Fix {len(bad)} unplanned row(s) listed under 'Not planned' and re-run.")
    table = ["| Department | Current | Target | Projected | Hires | Gap |", "|---|---|---|---|---|---|"]
    table += [f"| {f['department']} | {f['current_headcount']} | {f['target_headcount']} | {f['final_headcount']} | {f['total_hires']} | {f['gap_to_target']:+d} |" for f in fcs]
    table_md = "\n".join(table)

    if want_json(a):
        print(json.dumps({"verdict": verdict, "exit_code": 1 if short else 0,
                          "read": {"rows": len(rows), "planned": len(fcs), "not_planned": bad},
                          "assumptions": "open roles are added to Q1 hires on top of growth hires; hires start at the start of the quarter; rates are annual and applied quarterly (/4)",
                          "summary": summary, "findings": findings, "departments": fcs,
                          "next_actions": actions, "artifact": {"plan_markdown": table_md}}, indent=2))
    else:
        out = [f"Read {len(rows)} rows, planned {len(fcs)}, not planned {len(bad)}; horizon {a.quarters} quarters", verdict, "",
               f"Headcount {summary['current_headcount']} -> projected {summary['projected_headcount']} "
               f"(target {summary['target_headcount']}); hires {summary['total_hires']}; open roles in Q1 {summary['total_open_roles']}"]
        out.append("Hiring cost: " + (f"${summary['hiring_cost']:,}" if costs_known else "n/a (avg_cost_per_hire missing in file)"))
        out.append("Net-new salary run-rate: " + (f"${summary['net_new_salary_runrate']:,}/yr" if sal_known else "n/a (avg_salary missing in file)"))
        out.append("Assumptions: open roles are added to Q1 hires on top of growth hires; rates are annual, applied /4 per quarter.")
        out += ["", "Plan (paste-ready):", table_md, ""]
        for f in fcs:
            out.append(f"{f['department']} (growth {f['growth_rate']:.0%}, attrition {f['attrition_rate']:.0%})")
            for q in f["quarterly_plan"]:
                un = f"  unfilled {q['unfilled']}" if q["unfilled"] else ""
                out.append(f"  {q['quarter']}: start {q['start_headcount']}  attrition {q['expected_attrition']}  growth {q['growth_hires']}"
                           f"  open {q['open_role_fills']}  hires {q['hires']}  end {q['end_headcount']}{un}")
        if findings:
            out.append("\nFindings:")
            for x in findings:
                out += [f"  - {x['finding']}", f"    fix: {x['fix']}"]
        if bad:
            out.append("\nNot planned:")
            out += [f"  {b}" for b in bad[:20]]
        if actions:
            out += ["", "Next actions:"] + [f"  {i}. {x}" for i, x in enumerate(actions, 1)]
        out += ["", verdict]
        print("\n".join(out))
    sys.exit(1 if short else 0)


if __name__ == "__main__":
    main()
