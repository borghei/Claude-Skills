#!/usr/bin/env python3
"""
eng_capacity_planner.py - project usable engineering capacity per team over the
next N quarters (attrition, hiring ramp, overhead tax) and compare it with the
demand you supply. Flags deficit teams and oversupplied teams, and says how many
extra hires close each deficit.

Every planning parameter comes from your file; nothing is defaulted.

Usage:
    python3 scripts/eng_capacity_planner.py assets/sample_capacity.json
    python3 scripts/eng_capacity_planner.py --input capacity.json --format json
    python3 scripts/eng_capacity_planner.py capacity.json --quarters 3

Input (all fields marked * are required):
{
  "starting_quarter": "Q3-2026",          # optional label
  "horizon_quarters": 4,                  # * (or --quarters)
  "overhead_pct": 35,                     # * PTO + on-call + meetings + recruiting
  "ramp_curve": [0.3, 0.6, 0.9, 1.0],     # * productivity of a hire in quarter 1, 2, 3, 4+
  "regrettable_attrition_pct_annual": 8,  # *
  "teams": [{                             # *
      "id": "payments", "name": "Payments",
      "current_engineers": 8,             # *
      "hires_planned_by_quarter": [1, 2, 0, 0],   # optional; absent = no hires (stated in output)
      "demand_eng_quarters_per_quarter": [9, 10, 11, 11]   # * one value per horizon quarter
  }]
}

Exit codes: 0 no deficit or oversupply, 1 at least one team in deficit/oversupply,
2 unusable input.
"""

from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from vpe_common import InputError, add_common_args, emit, fmt, input_path, load_object, number

# Internal heuristics: shortfalls under 2% of demand are ignored; under 75% utilization is oversupply.
OVERSUPPLY_UTILIZATION_PCT = 75.0


def quarter_labels(start: str | None, n: int) -> list[str]:
    try:
        prefix, year = (start or "").split("-")
        q, y = int(prefix[1]), int(year)
        if prefix[0] != "Q" or not 1 <= q <= 4:
            raise ValueError
    except (ValueError, IndexError):
        return [f"Q{i + 1}" for i in range(n)]
    out = []
    for _ in range(n):
        out.append(f"Q{q}-{y}")
        q += 1
        if q > 4:
            q, y = 1, y + 1
    return out


def ramp(curve: list[float], since: int) -> float:
    return curve[min(since, len(curve) - 1)]


def project_team(t: dict[str, Any], horizon: int, labels: list[str], overhead: float,
                 curve: list[float], attrition_annual: float) -> dict[str, Any]:
    where = f"teams[{t['_i']}]."
    name = t.get("name") or t.get("id") or f"team {t['_i'] + 1}"
    start = number(t, "current_engineers", where, lo=0)
    if start is None:
        raise InputError(f"{where}current_engineers is required")
    demand = t.get("demand_eng_quarters_per_quarter")
    if not isinstance(demand, list) or len(demand) < horizon or \
            any(isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0 for x in demand[:horizon]):
        raise InputError(f"{where}demand_eng_quarters_per_quarter needs {horizon} non-negative numbers "
                         f"(one per horizon quarter), got {demand!r}")
    hires_raw = t.get("hires_planned_by_quarter")
    hires = [0] * horizon
    hires_stated = hires_raw is not None
    if hires_stated:
        if not isinstance(hires_raw, list) or any(isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0
                                                   for x in hires_raw):
            raise InputError(f"{where}hires_planned_by_quarter must be a list of non-negative numbers")
        for i, x in enumerate(hires_raw[:horizon]):
            hires[i] = x

    keep = 1.0 - attrition_annual / 100.0 / 4.0
    use = 1.0 - overhead / 100.0
    tenured = float(start)
    cohorts: list[list[float]] = []  # [added_quarter, remaining_count]
    rows, tot_use, tot_dem = [], 0.0, 0.0
    for q in range(horizon):
        hc_start = tenured + sum(c[1] for c in cohorts)
        tenured *= keep
        for c in cohorts:
            c[1] *= keep
        lost = hc_start - (tenured + sum(c[1] for c in cohorts))
        cohorts.append([q, float(hires[q])])
        hc_end = tenured + sum(c[1] for c in cohorts)
        useful = (tenured + sum(c[1] * ramp(curve, q - c[0]) for c in cohorts)) * use
        d = float(demand[q])
        rows.append({
            "quarter": labels[q], "headcount_start": round(hc_start, 1), "hires": hires[q],
            "attrition": round(lost, 1), "headcount_end": round(hc_end, 1),
            "useful_eng_quarters": round(useful, 1), "demand_eng_quarters": d,
            "surplus_deficit": round(useful - d, 1),
            "utilization_pct": round(d / useful * 100, 1) if useful > 0 else None,
        })
        tot_use += useful
        tot_dem += d

    delta = tot_use - tot_dem
    util = round(tot_dem / tot_use * 100, 1) if tot_use > 0 else None
    per_hire = sum(ramp(curve, q) for q in range(horizon)) * use  # one hire landing in the first quarter
    findings = []
    if delta < -0.02 * tot_dem - 1e-9:  # ignore shortfalls under 2% of demand
        extra = math.ceil(-delta / per_hire) if per_hire > 0 else None
        worst = min(rows, key=lambda r: r["surplus_deficit"])
        findings.append({
            "kind": "deficit",
            "evidence": f"{name}: useful {tot_use:.1f} vs demand {tot_dem:.1f} engineer-quarters over "
                        f"{horizon} quarters (deficit {-delta:.1f}); worst quarter {worst['quarter']} "
                        f"({worst['surplus_deficit']:+.1f})",
            "rule": "usable capacity (headcount after attrition, ramp and overhead) must cover demand",
            "fix": (f"hire {extra} more engineer(s) in the first quarter (each adds {per_hire:.1f} usable "
                    f"engineer-quarters over the horizon at this ramp), or cut {-delta:.1f} engineer-quarters "
                    f"of demand" if extra else "cut demand; the ramp curve gives new hires no capacity"),
            "extra_hires": extra,
        })
    elif util is not None and util < OVERSUPPLY_UTILIZATION_PCT:
        findings.append({
            "kind": "oversupply",
            "evidence": f"{name}: demand {tot_dem:.1f} uses {util}% of {tot_use:.1f} usable engineer-quarters",
            "rule": f"utilization below {OVERSUPPLY_UTILIZATION_PCT:.0f}% (internal heuristic)",
            "fix": f"pull forward {tot_use - tot_dem:.1f} engineer-quarters of roadmap work, move engineers "
                   f"to a deficit team, or defer the planned hires",
        })
    return {"id": t.get("id", ""), "name": name, "starting_headcount": start,
            "hires_stated": hires_stated, "total_useful": round(tot_use, 1),
            "total_demand": round(tot_dem, 1), "surplus_deficit": round(delta, 1),
            "utilization_pct": util, "quarters": rows, "findings": findings}


def build(raw: dict[str, Any], quarters_override: int | None) -> dict[str, Any]:
    horizon_f = float(quarters_override) if quarters_override else number(raw, "horizon_quarters", "", lo=1, hi=12)
    overhead = number(raw, "overhead_pct", "", lo=0, hi=95)
    attrition = number(raw, "regrettable_attrition_pct_annual", "", lo=0, hi=100)
    curve = raw.get("ramp_curve")
    missing = [k for k, v in (("horizon_quarters (or --quarters)", horizon_f), ("overhead_pct", overhead),
                              ("regrettable_attrition_pct_annual", attrition), ("ramp_curve", curve),
                              ("teams", raw.get("teams"))) if v is None]
    if missing:
        raise InputError("missing required field(s): " + ", ".join(missing) +
                         "; this tool does not invent planning parameters")
    if not float(horizon_f).is_integer():
        raise InputError(f"horizon_quarters must be a whole number, got {horizon_f}")
    horizon = int(horizon_f)
    if not isinstance(curve, list) or not curve or any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not 0 <= x <= 1.5 for x in curve):
        raise InputError(f"ramp_curve must be a non-empty list of numbers between 0 and 1.5, got {curve!r}")
    teams = raw["teams"]
    if not isinstance(teams, list) or not teams or any(not isinstance(t, dict) for t in teams):
        raise InputError("teams must be a non-empty list of objects")
    labels = quarter_labels(raw.get("starting_quarter"), horizon)
    reports = []
    for i, t in enumerate(teams):
        t = dict(t)
        t["_i"] = i
        reports.append(project_team(t, horizon, labels, overhead, curve, attrition))
    findings = [dict(f, team=r["name"]) for r in reports for f in r["findings"]]
    findings.sort(key=lambda f: (f["kind"] != "deficit", -(f.get("extra_hires") or 0)))
    useful = round(sum(r["total_useful"] for r in reports), 1)
    demand = round(sum(r["total_demand"] for r in reports), 1)
    actions = [f"{f['team']}: {f['fix']}" for f in findings[:3]]
    return {
        "read": {"teams": len(reports), "horizon_quarters": horizon, "starting_quarter": labels[0],
                 "teams_without_hiring_plan": [r["name"] for r in reports if not r["hires_stated"]]},
        "parameters": {"overhead_pct": overhead, "ramp_curve": curve, "attrition_pct_annual": attrition},
        "rollup": {"total_useful_eng_quarters": useful, "total_demand_eng_quarters": demand,
                   "surplus_deficit": round(useful - demand, 1),
                   "deficit_teams": [r["name"] for r in reports if r["surplus_deficit"] < 0]},
        "teams": reports,
        "findings": findings,
        "next_actions": actions,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
    }


def render(res: dict[str, Any]) -> str:
    r, p, ro = res["read"], res["parameters"], res["rollup"]
    L = [res["verdict"], "",
         f"Read {r['teams']} team(s), {r['horizon_quarters']} quarters from {r['starting_quarter']}; "
         f"overhead {fmt(p['overhead_pct'])}%, attrition {fmt(p['attrition_pct_annual'])}%/yr, "
         f"ramp {p['ramp_curve']}."]
    if r["teams_without_hiring_plan"]:
        L.append("No hiring plan given (assumed zero hires): " + ", ".join(r["teams_without_hiring_plan"]))
    L += ["", f"Org: useful {ro['total_useful_eng_quarters']} vs demand {ro['total_demand_eng_quarters']} "
              f"engineer-quarters ({ro['surplus_deficit']:+}).", ""]
    for t in res["teams"]:
        L += [f"### {t['name']}  useful {t['total_useful']} / demand {t['total_demand']} "
              f"({t['surplus_deficit']:+})",
              "| Quarter | HC start | Hires | Attrition | HC end | Useful | Demand | Delta |",
              "|---|---|---|---|---|---|---|---|"]
        for q in t["quarters"]:
            L.append(f"| {q['quarter']} | {q['headcount_start']} | {fmt(q['hires'])} | {q['attrition']} | "
                     f"{q['headcount_end']} | {q['useful_eng_quarters']} | {q['demand_eng_quarters']:g} | "
                     f"{q['surplus_deficit']:+} |")
        L.append("")
    if res["findings"]:
        L.append("## Findings")
        for f in res["findings"]:
            L += [f"- [{f['kind']}] {f['evidence']}", f"  Rule: {f['rule']}", f"  Fix: {f['fix']}"]
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(L)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Project engineering capacity against demand",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(p, "capacity inputs")
    p.add_argument("--quarters", type=int, help="override horizon_quarters")
    args = p.parse_args(argv)
    try:
        res = build(load_object(input_path(args)), args.quarters)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    emit(args, render(res), res)
    return 0 if not res["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
