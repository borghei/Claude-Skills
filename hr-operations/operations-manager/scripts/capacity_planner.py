#!/usr/bin/env python3
"""
Capacity Planner - compare staffed hours with forecast demand per team and period.

Usage:
    python3 capacity_planner.py resources.csv --forecast demand.csv --productivity 0.8
    python3 capacity_planner.py --file resources.csv --forecast demand.csv --format json

resources.csv (required: team, headcount, hours_per_day, days_per_week):
    team, role, headcount (FTE, decimals allowed), hours_per_day, days_per_week,
    productivity (0-1, optional per row; otherwise --productivity is required)

demand.csv (required: period, team, demand_hours):
    period, team, demand_hours, priority (critical|high|medium|low), project

Nothing is defaulted: no hours, days or productivity are invented. Demand for each
period is compared with capacity for --weeks-per-period weeks (default 1: periods
are weeks). A team with no demand row for a period is reported as missing for that
period, not as 0 hours.

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse  # noqa: F401 (parser class lives in opscommon)
import math
import sys
from collections import OrderedDict

from opscommon import (OneLineParser, add_format_args, fail, num, print_json, read_csv, top_actions,
                       verdict_line, want_json)

# Internal heuristics (not external benchmarks). SKILL.md targets 80-90% utilization.
OVER = 100.0
NEAR = 90.0
UNDER = 50.0


def key(t):
    return " ".join(t.split()).casefold()


def load_capacity(rows, default_prod):
    teams, skipped = OrderedDict(), []
    for r in rows:
        try:
            hc, hd, dw = num(r["headcount"]), num(r["hours_per_day"]), num(r["days_per_week"])
            prod = num(r.get("productivity", ""))
        except ValueError:
            skipped.append(f"resources line {r['_line']}: non-numeric or negative headcount/hours/days/productivity")
            continue
        if None in (hc, hd, dw) or not r["team"]:
            skipped.append(f"resources line {r['_line']}: team, headcount, hours_per_day or days_per_week is blank")
            continue
        if prod is None:
            prod = default_prod
        if prod is None:
            fail(f"resources line {r['_line']} has no productivity and --productivity was not given; "
                 "set a column value or pass --productivity (e.g. 0.8)")
        if not 0 < prod <= 1:
            skipped.append(f"resources line {r['_line']}: productivity {prod:g} outside (0, 1]")
            continue
        t = teams.setdefault(key(r["team"]), {"team": r["team"], "headcount": 0.0, "weekly_hours": 0.0, "roles": {}})
        t["headcount"] += hc
        t["weekly_hours"] += hc * hd * dw * prod
        role = r.get("role", "") or "(no role)"
        t["roles"][role] = t["roles"].get(role, 0) + hc
    return teams, skipped


def load_demand(rows):
    dem, periods, skipped = OrderedDict(), [], []
    for r in rows:
        try:
            h = num(r["demand_hours"])
        except ValueError:
            skipped.append(f"forecast line {r['_line']}: demand_hours '{r['demand_hours']}' is not a non-negative number")
            continue
        if h is None or not r["team"] or not r["period"]:
            skipped.append(f"forecast line {r['_line']}: period, team or demand_hours is blank")
            continue
        if r["period"] not in periods:
            periods.append(r["period"])
        t = dem.setdefault(key(r["team"]), {"team": r["team"], "periods": OrderedDict()})
        p = t["periods"].setdefault(r["period"], {"demand": 0.0, "critical": 0.0, "projects": []})
        p["demand"] += h
        if r.get("priority", "").lower() == "critical":
            p["critical"] += h
        proj = r.get("project", "")
        if proj and proj not in p["projects"]:
            p["projects"].append(proj)
    return dem, periods, skipped


def status(u):
    return "OVER_CAPACITY" if u > OVER else "NEAR_CAPACITY" if u > NEAR else "OPTIMAL" if u >= UNDER else "UNDER_UTILIZED"


def analyze(cap, dem, periods, wpp):
    out = []
    for k in list(cap.keys()) + [k for k in dem if k not in cap]:
        c = cap.get(k)
        d = dem.get(k)
        name = (c or d)["team"]
        weekly = c["weekly_hours"] if c else 0.0
        hc = c["headcount"] if c else 0.0
        capacity = weekly * wpp
        per = []
        if d:
            for pname in periods:
                pd = d["periods"].get(pname)
                if pd is None:
                    continue
                util = round(pd["demand"] / capacity * 100, 1) if capacity else None
                per.append({"period": pname, "capacity_hours": round(capacity, 1), "demand_hours": round(pd["demand"], 1),
                            "gap_hours": round(capacity - pd["demand"], 1), "utilization_pct": util,
                            "status": status(util) if util is not None else "NO_CAPACITY",
                            "critical_hours": pd["critical"], "projects": pd["projects"]})
        missing = [p for p in periods if not d or p not in d["periods"]]
        utils = [p["utilization_pct"] for p in per if p["utilization_pct"] is not None]
        tot_d = sum(p["demand_hours"] for p in per)
        per_fte = capacity / hc if hc else None
        peak = max(per, key=lambda p: p["demand_hours"]) if per else None
        out.append({
            "team": name, "headcount": round(hc, 2), "capacity_hours_per_period": round(capacity, 1),
            "has_resources": c is not None, "has_demand": d is not None,
            "periods_with_demand": len(per), "periods_missing": missing,
            "avg_utilization_pct": round(tot_d / (capacity * len(per)) * 100, 1) if capacity and per else None,
            "peak_utilization_pct": max(utils) if utils else None,
            "peak_period": peak["period"] if peak else None,
            "peak_demand_hours": peak["demand_hours"] if peak else None,
            "peak_critical_hours": peak["critical_hours"] if peak else None,
            "total_demand_hours": round(tot_d, 1),
            "total_surplus_hours": round(sum(max(0, p["gap_hours"]) for p in per), 1),
            "total_deficit_hours": round(sum(max(0, -p["gap_hours"]) for p in per), 1),
            "per_fte_hours": round(per_fte, 1) if per_fte else None,
            "roles": c["roles"] if c else {}, "periods": per,
        })
    return out


def find_issues(teams):
    f = []
    over_names = [t["team"] for t in teams if t["peak_utilization_pct"] and t["peak_utilization_pct"] > OVER]
    for t in teams:
        if t["has_demand"] and not t["has_resources"]:
            f.append({"rule": "demand for a team with no resource rows", "impact": t["total_demand_hours"],
                      "quote": f"forecast has {t['total_demand_hours']:.0f}h for '{t['team']}' but resources.csv has no such team",
                      "fix": f"Add '{t['team']}' rows to resources.csv, or correct the team spelling, or assign the {t['total_demand_hours']:.0f}h to a staffed team."})
            continue
        pk, avg = t["peak_utilization_pct"], t["avg_utilization_pct"]
        if pk is None:
            continue
        pf = t["per_fte_hours"] or 0
        if pk > OVER:
            short = t["peak_demand_hours"] - t["capacity_hours_per_period"]
            fte = short / pf if pf else 0
            crit = f"; {t['peak_critical_hours']:.0f}h of it is critical" if t["peak_critical_hours"] else ""
            f.append({"rule": f"peak utilization > {OVER:g}% [heuristic]", "impact": short,
                      "quote": f"{t['team']}, {t['peak_period']}: demand {t['peak_demand_hours']:.0f}h vs capacity "
                               f"{t['capacity_hours_per_period']:.0f}h = {pk}%{crit}",
                      "fix": f"Add {math.ceil(fte * 10) / 10:.1f} FTE (to {t['headcount'] + math.ceil(fte * 10) / 10:g}) or move {short:.0f}h "
                             f"out of {t['peak_period']} (defer or reassign)."})
        elif pk > NEAR and avg is not None and avg > 85:
            buf = t["peak_demand_hours"] / (NEAR / 100) - t["capacity_hours_per_period"]
            f.append({"rule": f"peak {NEAR:g}-{OVER:g}% and average > 85% [heuristic]", "impact": buf,
                      "quote": f"{t['team']}: average {avg}%, peak {pk}% in {t['peak_period']}",
                      "fix": f"Add {buf:.0f}h of buffer for {t['peak_period']} (about {buf / pf if pf else 0:.1f} FTE of cross-trained or contingent staff) "
                             f"to bring the peak to {NEAR:g}%."})
        if avg is not None and avg < UNDER:
            sur = t["total_surplus_hours"]
            tgt = f"to {', '.join(over_names)}" if over_names else "to a team with a deficit or hold hiring"
            f.append({"rule": f"average utilization < {UNDER:g}% [heuristic]", "impact": sur / 10,
                      "quote": f"{t['team']}: average {avg}% over {t['periods_with_demand']} periods, {sur:.0f}h unused",
                      "fix": f"Redeploy up to {sur:.0f}h {tgt}; do not backfill vacancies."})
    return f


def artifact(teams):
    out = ["| Team | Headcount | Capacity/period (h) | Avg util % | Peak util % | Peak period | FTE to cover peak |",
           "|---|---|---|---|---|---|---|"]
    for t in teams:
        if t["peak_utilization_pct"] is None:
            continue
        pf = t["per_fte_hours"]
        short = max(0, t["peak_demand_hours"] - t["capacity_hours_per_period"])
        fte = f"{math.ceil(short / pf * 10) / 10:.1f}" if pf else "n/a"
        out.append(f"| {t['team']} | {t['headcount']:g} | {t['capacity_hours_per_period']:.0f} | {t['avg_utilization_pct']} | "
                   f"{t['peak_utilization_pct']} | {t['peak_period']} | {fte} |")
    return "\n".join(out)


def main():
    p = OneLineParser(description="Compare staffed hours with forecast demand per team and period.")
    p.add_argument("input", nargs="?", help="resources CSV")
    p.add_argument("--file", "--input", dest="file", help="resources CSV (same as positional)")
    p.add_argument("--forecast", required=True, help="demand forecast CSV")
    p.add_argument("--productivity", type=float, default=None,
                   help="productivity factor in (0,1] for rows without one; required if the column is absent")
    p.add_argument("--weeks-per-period", type=float, default=1.0, help="weeks in each forecast period (default 1)")
    add_format_args(p)
    a = p.parse_args()
    if not math.isfinite(a.weeks_per_period) or a.weeks_per_period <= 0:
        fail("--weeks-per-period must be a finite number > 0")
    if a.productivity is not None and not 0 < a.productivity <= 1:
        fail("--productivity must be in (0, 1]")
    rrows, _ = read_csv(a.file or a.input, ["team", "headcount", "hours_per_day", "days_per_week"], "resources")
    drows, _ = read_csv(a.forecast, ["period", "team", "demand_hours"], "forecast")
    cap, sk1 = load_capacity(rrows, a.productivity)
    dem, periods, sk2 = load_demand(drows)
    if not cap:
        fail("no usable resource rows")
    if not dem:
        fail("no usable forecast rows")
    teams = analyze(cap, dem, periods, a.weeks_per_period)
    findings = find_issues(teams)
    actions = top_actions(findings)
    art = artifact(teams)
    verdict = verdict_line(findings)
    notes = [f"'{t['team']}' has resources but no forecast rows (not scored)" for t in teams if t["has_resources"] and not t["has_demand"]]
    notes += [f"'{t['team']}' has no forecast row for: {', '.join(t['periods_missing'])} (treated as missing, not 0h)"
              for t in teams if t["has_demand"] and t["periods_missing"] and t["has_resources"]]
    read = {"resource_rows": len(rrows), "forecast_rows": len(drows), "teams": len(teams), "periods": periods,
            "skipped": sk1 + sk2, "notes": notes, "weeks_per_period": a.weeks_per_period}
    if want_json(a):
        print_json({"verdict": verdict, "read": read, "findings": findings, "next_actions": actions,
                    "artifact": {"capacity_table_markdown": art}, "teams": teams})
    else:
        L = [verdict, "",
             f"Read {len(rrows)} resource rows and {len(drows)} forecast rows: {len(teams)} teams, {len(periods)} periods "
             f"(each period = {a.weeks_per_period:g} week(s) of capacity)"]
        L += [f"  skipped {s}" for s in sk1 + sk2] + [f"  note: {n}" for n in notes]
        L += ["", "Findings:"]
        if not findings:
            L.append("  none")
        for i, x in enumerate(findings, 1):
            L += [f"  {i}. {x['rule']}", f"     input: {x['quote']}", f"     fix:   {x['fix']}"]
        L += ["", "Next actions (ranked by hours at stake):"] + [f"  {i}. {x}" for i, x in enumerate(actions, 1)]
        if not actions:
            L.append("  none")
        L += ["", "Capacity table (paste-ready):", art, ""]
        print("\n".join(L))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
