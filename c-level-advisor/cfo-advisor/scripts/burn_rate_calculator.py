#!/usr/bin/env python3
"""Burn Rate Calculator - gross/net burn, runway, what-if scenarios, 13-week cash forecast.

Reads a JSON file (positional or --input, '-' for stdin) and/or flags.
Exit codes: 0 runway >= 12 months (or not burning), 1 runway below 12 months,
2 unusable input (missing/empty/invalid fields).
"""

import argparse
import json
import os
import sys
from datetime import date, timedelta
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cfo_common import InputError, load_object, money, num, run  # noqa: E402

DEMO = {
    "cash_balance": 5200000, "monthly_revenue": 250000, "monthly_expenses": 600000,
    "monthly_revenue_growth_pct": 5, "monthly_expense_growth_pct": 2,
    "headcount": 35, "avg_fully_loaded_salary": 11000, "non_people_monthly": 215000,
}
# Runway levers are internal heuristics (company-stage dependent), not an external benchmark.
TRIGGERS = [
    (12, "Begin fundraising process"),
    (9, "Hiring freeze on non-critical roles"),
    (6, "Discretionary spend freeze + vendor renegotiation"),
    (4, "Headcount reduction plan + bridge financing"),
    (2, "Emergency cost reduction + wind-down planning"),
]
TARGET_RUNWAY = 18  # heuristic comfort target used for fix values


def simulate(cash, rev, exp, rev_g, exp_g, cut_pct=0.0):
    """Monthly simulation; returns fractional runway months or None when > 36."""
    exp = exp * (1 - cut_pct / 100)
    for m in range(1, 37):
        rev *= 1 + rev_g / 100
        exp *= 1 + exp_g / 100
        burn = exp - rev
        if cash - burn <= 0:
            return (m - 1) + (cash / burn if burn > 0 else 0), exp - rev
        cash -= burn
    return None, exp - rev


def calculate(data):
    cash = num(data, "cash_balance", required=True, minimum=0)
    rev = num(data, "monthly_revenue", required=True, minimum=0)
    exp = num(data, "monthly_expenses", minimum=0)
    headcount = num(data, "headcount", minimum=0)
    salary = num(data, "avg_fully_loaded_salary", minimum=0)
    non_people = num(data, "non_people_monthly", minimum=0)
    people = num(data, "people_cost_monthly", minimum=0)
    rev_g = num(data, "monthly_revenue_growth_pct", minimum=-50, maximum=100)
    exp_g = num(data, "monthly_expense_growth_pct", minimum=-50, maximum=100)
    notes, assumptions = [], []

    derived = None
    if headcount and salary and non_people is not None:
        payroll = Decimal(str(headcount)) * Decimal(str(salary))
        derived = float(payroll + Decimal(str(non_people)))
        if people is None:
            people = float(payroll)
    if exp is None:
        if derived is None:
            raise InputError("need 'monthly_expenses', or 'headcount' + 'avg_fully_loaded_salary' + 'non_people_monthly'")
        exp = derived
        notes.append(f"expenses derived: {headcount:.0f} x {money(salary)} + {money(non_people)} = {money(exp)}")
    elif derived is not None and abs(derived - exp) > 0.1 * exp:
        notes.append(f"monthly_expenses {money(exp)} differs from headcount build {money(derived)} by >10%; used monthly_expenses")
    if exp == 0 and rev == 0:
        raise InputError("monthly_expenses and monthly_revenue are both 0; nothing to analyse")
    if rev_g is None:
        rev_g = 0.0
        assumptions.append("monthly_revenue_growth_pct not given: assumed 0 (flat revenue)")
    if exp_g is None:
        exp_g = 0.0
        assumptions.append("monthly_expense_growth_pct not given: assumed 0 (flat expenses)")
    if people is not None and people > exp:
        raise InputError("people cost exceeds total monthly expenses")

    # Equal cent offsets must cancel before comparing unrounded runway to the triggers.
    net_decimal = Decimal(str(exp)) - Decimal(str(rev))
    runway = Decimal(str(cash)) / net_decimal if net_decimal > 0 else None
    net = float(net_decimal)
    cs = {
        "cash_balance": cash, "monthly_revenue": rev, "gross_burn": round(exp), "net_burn": round(net),
        "people_cost": round(people) if people is not None else None,
        "runway_months": round(float(runway), 1) if runway is not None else None,
        "burning_cash": net > 0,
    }

    today = date.today()
    scen_defs = [("Current trajectory", 0, rev_g, exp_g, 0), ("Hiring freeze (expense growth 0)", 0, rev_g, 0.0, 0),
                 ("10% cost cut", 10, rev_g, exp_g, 0), ("20% cost cut", 20, rev_g, exp_g, 0)]
    if rev_g > 0:
        scen_defs.append(("Revenue growth x1.5", 0, rev_g * 1.5, exp_g, 0))
    scenarios = []
    for name, cut, rg, eg, _ in scen_defs:
        months, final_net = simulate(cash, rev, exp, rg, eg, cut)
        scenarios.append({
            "name": name, "runway_months": round(months, 1) if months is not None else None,
            "runway_label": f"{months:.1f}" if months is not None else ">36",
            "cash_out_date": (today + timedelta(days=round(months * 30.4))).isoformat() if months is not None else ">36 months",
            "net_burn_at_end": round(final_net),
        })
    base = scenarios[0]["runway_months"]
    for s in scenarios:
        if s["runway_months"] is None or base is None:
            s["extension_vs_current"] = None
        else:
            s["extension_vs_current"] = round(s["runway_months"] - base, 1)

    forecast = []
    c = cash
    for w in range(1, 14):
        f = w / 4.33
        inflow = rev / 4.33 * (1 + rev_g / 100) ** f
        out = exp / 4.33 * (1 + exp_g / 100) ** f
        c += inflow - out
        forecast.append({"week": w, "date": (today + timedelta(weeks=w)).isoformat(), "inflow": round(inflow),
                         "outflow": round(out), "net": round(inflow - out), "closing_cash": round(c)})

    levers = []
    if net > 0:
        what_if = [("10% headcount reduction", people * 0.10 if people else None),
                   ("15% vendor renegotiation", non_people * 0.15 if non_people else None),
                   ("5% discretionary cut", exp * 0.05)]
        for name, saving in what_if:
            if saving:
                levers.append({"lever": name, "monthly_savings": round(saving),
                               "runway_added_months": round(cash / (net - saving) - cash / net, 1) if net > saving else None,
                               "basis": "what-if percentage chosen as a heuristic, not a benchmark"})

    findings = []
    if runway is not None and runway < TRIGGERS[0][0]:
        fired = [t for t in TRIGGERS if runway <= t[0]]
        need_burn = cash / TARGET_RUNWAY
        cut = net - need_burn
        findings.append({
            "rule": "runway below 12 months (internal heuristic)",
            "quote": f"runway {runway:.1f} months = {money(cash)} cash / {money(net)} net burn",
            "threshold": "12 months to start fundraising; triggers fired: " + ", ".join(f"<= {t[0]} mo: {t[1]}" for t in fired),
            "fix": f"cut net burn by {money(cut)}/month to {money(need_burn)}/month for {TARGET_RUNWAY} months of runway, "
                   f"or raise at least {money(net * TARGET_RUNWAY - cash)} at current burn",
        })
        cut20 = scenarios[3]["runway_months"]
        if cut20 is not None and cut20 < 12:
            findings.append({
                "rule": "cost cuts alone do not restore 12 months",
                "quote": f"20% cost cut gives {cut20:.1f} months",
                "threshold": "12 months",
                "fix": "plan financing (bridge or round) alongside cuts; cuts alone will not cover the gap",
            })
    if not findings and net <= 0:
        notes.append("monthly revenue covers expenses: not burning cash")

    actions = [f["fix"] for f in findings][:3]
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {
        "verdict": verdict,
        "read": {"fields_used": sorted(k for k in data if data[k] is not None)},
        "assumptions": assumptions, "notes": notes,
        "current_state": cs, "scenarios": scenarios,
        "action_triggers": [{"runway_threshold": t, "action": a, "triggered": runway is not None and runway <= t}
                            for t, a in TRIGGERS],
        "preservation_levers": levers, "cash_forecast_13_week": forecast,
        "findings": findings, "next_actions": actions,
    }


def format_text(r, demo=False):
    cs = r["current_state"]
    L = ["BURN RATE & RUNWAY" + ("  [DEMO DATA]" if demo else ""), "=" * 60]
    L += [f"Cash          {money(cs['cash_balance']):>14}", f"Revenue/mo    {money(cs['monthly_revenue']):>14}",
          f"Gross burn    {money(cs['gross_burn']):>14}", f"Net burn      {money(cs['net_burn']):>14}"]
    L.append("Runway        " + (f"{cs['runway_months']:>11.1f} mo" if cs["runway_months"] is not None else "   not burning"))
    for a in r["assumptions"]:
        L.append(f"Assumption: {a}")
    for n in r["notes"]:
        L.append(f"Note: {n}")
    L += ["", "SCENARIOS (what-if, same inputs)", f"{'Scenario':<34}{'Runway':>9}{'vs now':>9}  Cash-out"]
    for s in r["scenarios"]:
        ext = "" if s["extension_vs_current"] is None else f"{s['extension_vs_current']:+.1f}"
        L.append(f"{s['name']:<34}{s['runway_label']:>9}{ext:>9}  {s['cash_out_date']}")
    L += ["", "ACTION TRIGGERS (internal heuristic)"]
    for t in r["action_triggers"]:
        L.append(f"  [{'!!' if t['triggered'] else '  '}] <= {t['runway_threshold']} months: {t['action']}")
    if r["preservation_levers"]:
        L += ["", "PRESERVATION LEVERS (what-if percentages)"]
        for v in r["preservation_levers"]:
            add = f"+{v['runway_added_months']} mo" if v["runway_added_months"] is not None else "covers the burn"
            L.append(f"  {v['lever']:<28} saves {money(v['monthly_savings'])}/mo ({add})")
    L += ["", "13-WEEK CASH (weeks 1, 4, 8, 13)"]
    for w in (0, 3, 7, 12):
        f = r["cash_forecast_13_week"][w]
        L.append(f"  Week {f['week']:>2} {f['date']}: in {money(f['inflow'])}  out {money(f['outflow'])}  cash {money(f['closing_cash'])}")
    if r["findings"]:
        L += ["", "FINDINGS"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. {f['rule']}: {f['quote']} (threshold: {f['threshold']})", f"     Fix: {f['fix']}"]
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Burn rate, runway, what-if scenarios and 13-week cash forecast")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", "-i", dest="input_opt", help="JSON file (same as positional)")
    p.add_argument("--cash", type=float, help="cash balance")
    p.add_argument("--revenue", type=float, help="monthly revenue")
    p.add_argument("--expenses", type=float, help="monthly expenses")
    p.add_argument("--headcount", type=float, help="headcount")
    p.add_argument("--avg-salary", type=float, help="average fully-loaded MONTHLY salary")
    p.add_argument("--non-people", type=float, help="monthly non-people expenses")
    p.add_argument("--revenue-growth", type=float, help="monthly revenue growth %%")
    p.add_argument("--expense-growth", type=float, help="monthly expense growth %%")
    p.add_argument("--demo", action="store_true", help="run on built-in sample data (labelled DEMO DATA)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    flags = {"cash_balance": a.cash, "monthly_revenue": a.revenue, "monthly_expenses": a.expenses,
             "headcount": a.headcount, "avg_fully_loaded_salary": a.avg_salary, "non_people_monthly": a.non_people,
             "monthly_revenue_growth_pct": a.revenue_growth, "monthly_expense_growth_pct": a.expense_growth}
    flags = {k: v for k, v in flags.items() if v is not None}
    if a.demo:
        data = dict(DEMO)
    elif path:
        data = load_object(path)
    elif flags:
        data = {}
    else:
        raise InputError("no input: give a JSON file, flags (--cash --revenue --expenses), or --demo")
    data.update(flags)
    r = calculate(data)
    if a.json or a.format == "json":
        if a.demo:
            r["demo"] = True
        print(json.dumps(r, indent=2))
    else:
        print(format_text(r, a.demo))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    run(main)
