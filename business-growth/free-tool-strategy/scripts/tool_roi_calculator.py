#!/usr/bin/env python3
"""Free Tool ROI Calculator.

Break-even and 12-month projection from YOUR assumptions: build cost, steady
monthly sessions, lead conversion %, value per lead and monthly hosting.
Nothing is assumed except the traffic ramp, which is a labelled heuristic:
month 1 = 30%, month 2 = 60%, month 3+ = 100% of steady traffic. Backlink
value is not modelled.

Exit codes: 0 breaks even within --target-months (default 6, the skill's
internal target); 1 later than that or never; 2 invalid input.
"""
import argparse
import json
import sys

RAMP = {1: 0.30, 2: 0.60}  # heuristic, not a benchmark
HORIZON = 120


class Bad(Exception):
    pass


def project(build, traffic, conv, value, hosting, months, mult=1.0):
    cum_cost, cum_rev, rows, be = build, 0.0, [], None
    for m in range(1, months + 1):
        t = traffic * mult * RAMP.get(m, 1.0)
        leads = t * conv / 100.0
        rev = leads * value
        cum_cost += hosting
        cum_rev += rev
        net = cum_rev - cum_cost
        if be is None and net >= 0:
            be = m
        rows.append({"month": m, "traffic": round(t), "leads": round(leads, 1), "revenue": round(rev, 2),
                     "cumulative_cost": round(cum_cost, 2), "cumulative_revenue": round(cum_rev, 2),
                     "net_position": round(net, 2)})
    return rows, be


def analyse(build, traffic, conv, value, hosting, target):
    rows, _ = project(build, traffic, conv, value, hosting, 12)
    _, be = project(build, traffic, conv, value, hosting, HORIZON)
    steady_leads = traffic * conv / 100.0
    steady_net = steady_leads * value - hosting
    cost12 = build + hosting * 12
    rev12 = rows[-1]["cumulative_revenue"]
    roi = round((rev12 - cost12) / cost12 * 100, 1) if cost12 > 0 else None
    scen = []
    for mult, label in [(0.5, "Conservative (50% of your traffic)"), (1.0, "Base case"),
                        (1.5, "Optimistic (150%)"), (2.0, "Viral (200%)")]:
        r, b = project(build, traffic, conv, value, hosting, 12, mult)
        scen.append({"scenario": label, "annual_revenue": r[-1]["cumulative_revenue"],
                     "breakeven_month": b, "net_position_month_12": r[-1]["net_position"]})
    findings = []
    inp = f"build={build:g}, traffic={traffic:g}, conversion={conv:g}%, lead_value={value:g}, hosting={hosting:g}"
    if be is None:
        need = (hosting + build / target) / (conv / 100.0 * value) if conv * value > 0 else None
        findings.append({"quote": inp, "rule": f"never breaks even within {HORIZON} months",
                         "fix": (f"Raise steady traffic to about {need:,.0f} sessions/month (all else equal) or cut build cost."
                                 if need else "Conversion rate and lead value must both be above 0.")})
    elif be > target:
        # traffic needed for break-even at the target month under the ramp
        ramp_sum = sum(RAMP.get(m, 1.0) for m in range(1, target + 1))
        per_visit = conv / 100.0 * value
        need = (build + hosting * target) / (per_visit * ramp_sum) if per_visit > 0 else None
        findings.append({"quote": inp, "rule": f"break-even in month {be}, target is month {target} (internal target)",
                         "fix": (f"Reach about {need:,.0f} steady sessions/month, or cut build cost to at most "
                                 f"{per_visit * traffic * ramp_sum - hosting * target:,.0f}.") if need else "Raise lead value or conversion."})
    if steady_leads < 10:
        findings.append({"quote": f"monthly leads at steady traffic = {steady_leads:.1f}",
                         "rule": "under 10 leads/month (internal heuristic): too few to learn from",
                         "fix": "Target a higher-volume keyword or raise the conversion rate before building."})
    if conv > 25:
        findings.append({"quote": f"conversion_rate = {conv:g}%",
                         "rule": "above 25% is unusual for a free tool (heuristic); check the source of this number",
                         "fix": "Use your own funnel data; if none, model 2-5% as a stress case and compare."})
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    actions = [f["fix"] for f in findings][:3]
    return {
        "verdict": verdict,
        "read": {"inputs": {"build_cost": build, "monthly_traffic": traffic, "conversion_rate_pct": conv,
                            "lead_value": value, "monthly_hosting": hosting, "target_months": target}},
        "assumptions": "Traffic ramp 30%/60%/100% in months 1/2/3+ (heuristic). Backlink value not modelled.",
        "steady_state": {"monthly_leads": round(steady_leads, 1), "monthly_net": round(steady_net, 2)},
        "year_one": {"revenue": rev12, "cost": round(cost12, 2), "profit": round(rev12 - cost12, 2), "roi_pct": roi,
                     "breakeven_month": be},
        "projection": rows, "scenarios": scen, "findings": findings, "next_actions": actions,
        "exit": 0 if not findings else 1,
    }


def text(r):
    i, y, s = r["read"]["inputs"], r["year_one"], r["steady_state"]
    L = [f"Read: build ${i['build_cost']:,.0f}, {i['monthly_traffic']:,.0f} sessions/month, {i['conversion_rate_pct']:g}% conversion, "
         f"${i['lead_value']:,.0f}/lead, hosting ${i['monthly_hosting']:,.0f}/month.",
         "Assumption: " + r["assumptions"],
         f"Steady state: {s['monthly_leads']} leads/month, net ${s['monthly_net']:,.0f}/month.",
         f"Year one: revenue ${y['revenue']:,.0f}, cost ${y['cost']:,.0f}, profit ${y['profit']:,.0f}, "
         f"ROI {y['roi_pct']}%, break-even {'month ' + str(y['breakeven_month']) if y['breakeven_month'] else 'not within 120 months'}.",
         "", f"{'Month':>5} {'Traffic':>8} {'Leads':>6} {'Revenue':>9} {'Net':>9}"]
    for m in r["projection"]:
        L.append(f"{m['month']:>5} {m['traffic']:>8,} {m['leads']:>6.0f} {m['revenue']:>9,.0f} {m['net_position']:>9,.0f}")
    L.append("\nScenarios (traffic multiplier on your number):")
    for sc in r["scenarios"]:
        L.append(f"  {sc['scenario']:<36} month-12 net ${sc['net_position_month_12']:>9,.0f}  break-even "
                 f"{sc['breakeven_month'] or 'never (12m)'}")
    for f in r["findings"]:
        L.append(f"\n- {f['quote']} | {f['rule']}\n  fix: {f['fix']}")
    L.append(r["verdict"])
    return "\n".join(L)


def num(name, v, lo=0.0, hi=None, strict=False):
    if v != v or v in (float("inf"), float("-inf")):
        raise Bad(f"{name} must be a finite number")
    if (v <= lo if strict else v < lo):
        raise Bad(f"{name} must be {'greater than' if strict else 'at least'} {lo:g}, got {v:g}")
    if hi is not None and v > hi:
        raise Bad(f"{name} must be at most {hi:g}, got {v:g}")
    return v


def main(argv=None):
    p = argparse.ArgumentParser(description="ROI and break-even for a free tool from your assumptions. Exit 0 within target, 1 not, 2 bad input.")
    p.add_argument("--build-cost", type=float, required=True, help="total build cost in dollars (>= 0)")
    p.add_argument("--monthly-traffic", type=float, required=True, help="steady monthly sessions after the 3-month ramp (> 0)")
    p.add_argument("--conversion-rate", type=float, required=True, help="lead conversion rate in percent (0-100)")
    p.add_argument("--lead-value", type=float, required=True, help="dollar value of one captured lead (>= 0)")
    p.add_argument("--monthly-hosting", type=float, required=True, help="monthly hosting and maintenance cost in dollars (>= 0)")
    p.add_argument("--target-months", type=int, default=6, help="break-even target in months (default 6, internal target)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    try:
        r = analyse(num("--build-cost", a.build_cost), num("--monthly-traffic", a.monthly_traffic, strict=True),
                    num("--conversion-rate", a.conversion_rate, hi=100), num("--lead-value", a.lead_value),
                    num("--monthly-hosting", a.monthly_hosting), int(num("--target-months", a.target_months, 1, 120)))
    except Bad as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text(r))
    return r["exit"]


if __name__ == "__main__":
    sys.exit(main())
