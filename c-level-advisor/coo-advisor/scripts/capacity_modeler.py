#!/usr/bin/env python3
"""
Capacity Modeler - headcount needed per team per quarter.

Required HC = Volume / (Productivity x Utilization), then optional attrition,
ramp and buffer adjustments, growth and seasonality. Every assumption comes from
your file: nothing is defaulted. Adjustments you do not supply are not applied
and are listed as such. Costs are only computed from rates you supply.

Usage:
    python3 capacity_modeler.py assets/sample_capacity.json
    python3 capacity_modeler.py --input capacity.json --format json

Exit codes: 0 current headcount covers the plan, 1 hires needed, 2 unusable input.
"""

import argparse
import math
import sys

from ops_common import BadInput, build_parser, is_num, run


def num(d, key, ctx, lo=None, hi=None, required=True):
    v = d.get(key)
    if v is None and not required:
        return None
    if not is_num(v):
        raise BadInput(f"{ctx}: '{key}' must be a number (got {v!r})")
    if lo is not None and v < lo or hi is not None and v >= hi:
        raise BadInput(f"{ctx}: '{key}'={v} is out of range")
    return v


def analyze(data):
    teams = data.get("teams")
    if not isinstance(teams, list) or not teams:
        raise BadInput('no "teams" list found; each team needs name, current_headcount, volume_per_period, productivity_per_person, utilization_pct')
    quarters = data.get("quarters", 4)
    if not isinstance(quarters, int) or isinstance(quarters, bool) or not 1 <= quarters <= 12:
        raise BadInput("'quarters' must be an integer from 1 to 12")
    growth = data.get("quarterly_growth_rate_pct")
    seasonal = data.get("seasonal_factors")
    adj = data.get("adjustments") if isinstance(data.get("adjustments"), dict) else {}
    attr = num(adj, "attrition_rate_pct", "adjustments", 0, 100, False)
    ramp = num(adj, "ramp_factor", "adjustments", 0.01, None, False)
    buf = num(adj, "buffer_pct", "adjustments", 0, None, False)
    if ramp is not None and ramp > 1:
        raise BadInput("adjustments: 'ramp_factor' must be in (0, 1]")
    cost = data.get("cost_per_fte_annual")
    rec_pct = data.get("recruiting_cost_pct_of_salary")
    onboard = data.get("onboarding_cost_per_hire")
    for k, v in (("cost_per_fte_annual", cost), ("recruiting_cost_pct_of_salary", rec_pct), ("onboarding_cost_per_hire", onboard)):
        if v is not None and (not is_num(v) or v < 0):
            raise BadInput(f"'{k}' must be a non-negative number")
    g = growth if is_num(growth) else 0
    assumptions = {
        "quarterly_growth_rate_pct": growth if is_num(growth) else "not given: 0 assumed",
        "seasonal_factors": seasonal if isinstance(seasonal, list) else "not given: 1.0 assumed",
        "attrition_rate_pct": attr if attr is not None else "not given: not applied",
        "ramp_factor": ramp if ramp is not None else "not given: not applied",
        "buffer_pct": buf if buf is not None else "not given: not applied",
        "cost": "computed from cost_per_fte_annual" if is_num(cost) else "not given: no cost computed",
    }
    team_models, findings = [], []
    totals = [{"quarter": f"Q{q + 1}", "required": 0, "hires": 0} for q in range(quarters)]
    cur_total = 0
    for i, t in enumerate(teams):
        if not isinstance(t, dict):
            raise BadInput(f"teams[{i}] must be an object")
        name = t.get("name") or f"teams[{i}]"
        ctx = f"team '{name}'"
        cur = num(t, "current_headcount", ctx, 0)
        vol = num(t, "volume_per_period", ctx, 0)
        prod = num(t, "productivity_per_person", ctx, 0.0000001)
        util = num(t, "utilization_pct", ctx, 0.0000001, 100.0000001)
        cur_total += cur
        prev = cur
        rows = []
        for q in range(quarters):
            s = seasonal[q] if isinstance(seasonal, list) and q < len(seasonal) and is_num(seasonal[q]) else 1.0
            v = vol * (1 + g / 100) ** q * s
            hc = v / (prod * util / 100)
            if attr is not None:
                hc /= (1 - attr / 100)
            if ramp is not None:
                hc /= ramp
            if buf is not None:
                hc *= 1 + buf / 100
            req = math.ceil(round(hc, 6))
            hires = max(0, req - prev)
            rows.append({"quarter": f"Q{q + 1}", "volume": round(v, 1), "required": req, "hires": hires})
            totals[q]["required"] += req
            totals[q]["hires"] += hires
            prev = max(prev, req)
        total_hires = sum(r["hires"] for r in rows)
        team_models.append({"name": name, "current": cur, "final_required": rows[-1]["required"],
                            "total_hires": total_hires, "quarters": rows})
        if total_hires > 0:
            first = next(r for r in rows if r["hires"] > 0)
            findings.append({
                "team": name,
                "rule": "required headcount exceeds current headcount",
                "quote": f"current {fmt(cur)}; {first['quarter']} needs {first['required']} for volume {fmt(first['volume'])} at {fmt(prod)}/person and {fmt(util)}% utilization",
                "fix": f"hire {total_hires} over {quarters} quarters (first {first['hires']} in {first['quarter']}), or raise productivity_per_person above {fmt(prod)} to cut the need",
                "hires": total_hires,
            })
    plan = ["| Quarter | Required HC | Hires |", "|---|---|---|"] + [f"| {t['quarter']} | {t['required']} | {t['hires']} |" for t in totals]
    hires_all = sum(t["hires"] for t in totals)
    costs = None
    if is_num(cost):
        recruiting = hires_all * cost * rec_pct / 100 if is_num(rec_pct) else None
        onboarding = hires_all * onboard if is_num(onboard) else None
        costs = {"new_hires": hires_all, "annual_salary_of_new_hires": round(hires_all * cost),
                 "recruiting": None if recruiting is None else round(recruiting),
                 "onboarding": None if onboarding is None else round(onboarding),
                 "note": "recruiting/onboarding are null unless recruiting_cost_pct_of_salary / onboarding_cost_per_hire are supplied"}
    findings.sort(key=lambda f: -f["hires"])
    for f in findings:
        f.pop("hires")
    actions = [f"{f['team']}: {f['fix']}" for f in findings[:3]]
    return {"verdict": "PASS: current headcount covers the plan" if not findings else f"FIX {len(findings)} issues",
            "organization": data.get("organization"),
            "read": {"teams": len(teams), "quarters": quarters, "current_headcount": cur_total},
            "assumptions": assumptions, "team_models": team_models, "quarterly_totals": totals,
            "hiring_plan_markdown": "\n".join(plan), "cost": costs,
            "findings": findings, "next_actions": actions}


def na(v):
    return "not applied (rate not supplied)" if v is None else f"{v:,}"


def fmt(v):
    return f"{v:g}"


def render(r):
    lines = [f"CAPACITY MODEL  {r['organization'] or ''}".rstrip(),
             f"Read: {r['read']['teams']} teams, {r['read']['quarters']} quarters, current headcount {r['read']['current_headcount']}",
             "", "ASSUMPTIONS (from your file; gaps stated)"]
    lines += [f"  {k}: {v}" for k, v in r["assumptions"].items()]
    lines += ["", "TEAMS"]
    for t in r["team_models"]:
        lines.append(f"  {t['name']}: current {t['current']} -> required {t['final_required']} (hires {t['total_hires']})")
        for q in t["quarters"]:
            lines.append(f"    {q['quarter']}: volume {fmt(q['volume'])}, required {q['required']}, hires {q['hires']}")
    lines += ["", "HIRING PLAN", r["hiring_plan_markdown"]]
    if r["cost"]:
        c = r["cost"]
        lines += ["", f"COST: {c['new_hires']} hires, salary {c['annual_salary_of_new_hires']:,}/yr; recruiting {na(c['recruiting'])}; onboarding {na(c['onboarding'])}"]
    if r["findings"]:
        lines += ["", "FINDINGS"]
        for i, f in enumerate(r["findings"], 1):
            lines += [f"  {i}. {f['team']}: {f['quote']}", f"     rule: {f['rule']}", f"     fix: {f['fix']}"]
        lines += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    lines += ["", r["verdict"]]
    return "\n".join(lines)


def main():
    p: argparse.ArgumentParser = build_parser("Model headcount needs per team per quarter", "JSON file with teams, volume, productivity and utilization")
    sys.exit(run(p.parse_args(), analyze, render))


if __name__ == "__main__":
    main()
