#!/usr/bin/env python3
"""Scenario Modeler - multi-scenario ARR/cash projection with probability weights and sensitivity.

Input is JSON (positional or --input, '-' for stdin): arr, quarterly_expenses, cash_balance and a
"scenarios" object. Every scenario states its own assumptions; none are invented by the tool.
Quick mode (--arr --expenses --cash --growth --expense-growth --gross-margin --churn) builds one
base scenario from flags.
Model: operating income = gross profit - expenses; cash moves by operating income (no working
capital or capex adjustment). Exit codes: 0 every scenario keeps cash >= 0 and >= 9 months of
runway in the first 4 quarters, 1 findings, 2 unusable input.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cfo_common import InputError, load_object, money, num, run  # noqa: E402

FIELDS = ("quarterly_arr_growth_pct", "quarterly_expense_growth_pct", "gross_margin_pct", "quarterly_churn_pct")
DEMO = {"company": "SaaSCo", "arr": 3000000, "quarterly_expenses": 900000, "cash_balance": 5200000,
        "projection_quarters": 8, "scenarios": {
            "base": {"name": "Base", "probability": 0.5, "quarterly_arr_growth_pct": 10, "quarterly_expense_growth_pct": 5, "gross_margin_pct": 75, "quarterly_churn_pct": 2},
            "upside": {"name": "Upside", "probability": 0.25, "quarterly_arr_growth_pct": 15, "quarterly_expense_growth_pct": 7, "gross_margin_pct": 78, "quarterly_churn_pct": 1.5},
            "downside": {"name": "Downside", "probability": 0.25, "quarterly_arr_growth_pct": 5, "quarterly_expense_growth_pct": 3, "gross_margin_pct": 72, "quarterly_churn_pct": 3}}}


def project(arr, expenses, cash, sc, quarters):
    g, eg, gm, ch = (sc[k] / 100 for k in FIELDS)
    out = []
    for q in range(1, quarters + 1):
        net_new = arr * (g - ch)
        arr += net_new
        rev = arr / 4
        expenses *= 1 + eg
        op = rev * gm - expenses
        cash += op
        out.append({
            "quarter": q, "arr": round(arr), "quarterly_revenue": round(rev), "net_new_arr": round(net_new),
            "quarterly_expenses": round(expenses), "operating_income": round(op),
            "operating_margin_pct": round(op / rev * 100, 1) if rev > 0 else None, "cash_balance": round(cash),
            "burn_multiple": round(-op / net_new, 2) if op < 0 and net_new > 0 else None,
            "rule_of_40": round((g - ch) * 400 + op / rev * 100, 1) if rev > 0 else None,
            "runway_months": round(cash / -op * 3, 1) if op < 0 and cash > 0 else None,
        })
    return out


def validate_scenarios(raw):
    if not isinstance(raw, dict) or not raw:
        raise InputError("'scenarios' must be an object with at least one scenario")
    sc = {}
    for key, cfg in raw.items():
        if not isinstance(cfg, dict):
            raise InputError(f"scenario '{key}' must be an object")
        s = {"name": str(cfg.get("name", key)), "probability": num(cfg, "probability", required=True, minimum=0, maximum=1)}
        for f in FIELDS:
            s[f] = num(cfg, f, required=True, minimum=-100, maximum=1000)
        sc[key] = s
    tot = sum(s["probability"] for s in sc.values())
    if abs(tot - 1) > 0.01:
        raise InputError(f"scenario probabilities sum to {tot:.2f}, must sum to 1.0")
    return sc


def model(data):
    arr = num(data, "arr", required=True, minimum=0.01)
    exp = num(data, "quarterly_expenses", required=True, minimum=0)
    cash = num(data, "cash_balance", required=True, minimum=0)
    quarters = int(num(data, "projection_quarters", minimum=1, maximum=40) or 8)
    scs = validate_scenarios(data.get("scenarios"))
    res = {"company": data.get("company", "unnamed"), "starting_arr": arr, "starting_cash": cash,
           "quarterly_expenses": exp, "projection_quarters": quarters, "scenarios": {}, "findings": []}
    for key, s in scs.items():
        pr = project(arr, exp, cash, s, quarters)
        last = pr[-1]
        res["scenarios"][key] = {
            "name": s["name"], "probability": s["probability"],
            "assumptions": {f: s[f] for f in FIELDS}, "projections": pr,
            "final_arr": last["arr"], "final_cash": last["cash_balance"], "final_operating_margin_pct": last["operating_margin_pct"],
            "final_rule_of_40": last["rule_of_40"],
            "profitability_quarter": next((p["quarter"] for p in pr if p["operating_income"] > 0), None),
            "min_cash": min(p["cash_balance"] for p in pr),
        }
        neg = next((p for p in pr if p["cash_balance"] < 0), None)
        if neg:
            short = -res["scenarios"][key]["min_cash"]
            minq = min(pr, key=lambda p: p["cash_balance"])["quarter"]
            res["findings"].append({
                "scenario": s["name"], "rule": "cash runs out inside the projection window",
                "quote": f"{s['name']}: cash {money(neg['cash_balance'])} in Q{neg['quarter']} (opening cash {money(cash)}, burn ~{money(-neg['operating_income'])}/quarter)",
                "threshold": "cash >= 0 in every quarter",
                "fix": f"raise at least {money(short)} before Q{neg['quarter']}, or cut quarterly expenses by about {money(short / minq)} in every quarter from Q1 (ignores growth effects)"})
        else:
            early = next((p for p in pr if p["quarter"] <= 4 and p["runway_months"] is not None and p["runway_months"] < 9), None)
            if early:
                res["findings"].append({
                    "scenario": s["name"], "rule": "runway under 9 months within 4 quarters (internal heuristic)",
                    "quote": f"{s['name']}: runway {early['runway_months']:.1f} months in Q{early['quarter']} (cash {money(early['cash_balance'])})",
                    "threshold": "9 months", "fix": f"start fundraising or cost action before Q{early['quarter']}; target cash >= {money(-early['operating_income'] / 3 * 12)} (12 months at that quarter's burn)"})
    res["probability_weighted"] = {
        "expected_arr": round(sum(s["final_arr"] * s["probability"] for s in res["scenarios"].values())),
        "expected_cash": round(sum(s["final_cash"] * s["probability"] for s in res["scenarios"].values())),
        "arr_range": [min(s["final_arr"] for s in res["scenarios"].values()), max(s["final_arr"] for s in res["scenarios"].values())]}
    base_key = "base" if "base" in scs else next(iter(scs))
    base_final = res["scenarios"][base_key]["final_arr"]
    sens = {}
    for var, deltas in (("quarterly_arr_growth_pct", (-5, -2, 0, 2, 5)), ("quarterly_churn_pct", (-1, -.5, 0, .5, 1)), ("gross_margin_pct", (-5, -2, 0, 2, 5))):
        rows = []
        for d in deltas:
            adj = dict(scs[base_key]); adj[var] += d
            last = project(arr, exp, cash, adj, quarters)[-1]
            fa = last["arr"]
            rows.append({"delta_points": d, "final_arr": fa, "impact_pct": round((fa - base_final) / base_final * 100, 1) if base_final else None,
                         "final_cash": last["cash_balance"], "cash_impact": last["cash_balance"] - res["scenarios"][base_key]["final_cash"]})
        sens[var] = rows
    res["sensitivity"] = {"around": res["scenarios"][base_key]["name"], "rows": sens}
    res["next_actions"] = [f["fix"] for f in res["findings"]][:3]
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issue{'s' if len(res['findings']) != 1 else ''}"
    return res


def format_text(r, demo=False):
    L = ["SCENARIO MODEL" + ("  [DEMO DATA]" if demo else ""), "=" * 74,
         f"Company: {r['company']}  Starting ARR {money(r['starting_arr'])}  Cash {money(r['starting_cash'])}  Horizon {r['projection_quarters']}Q",
         "", f"{'Scenario':<14}{'Prob':>6}{'Final ARR':>13}{'Op margin':>11}{'Final cash':>14}{'Ro40':>7}{'Profit Q':>9}", "-" * 74]
    for s in r["scenarios"].values():
        pq = f"Q{s['profitability_quarter']}" if s["profitability_quarter"] else "none"
        om = f"{s['final_operating_margin_pct']:.1f}%" if s["final_operating_margin_pct"] is not None else "n/a"
        L.append(f"{s['name']:<14}{s['probability']:>6.0%}{money(s['final_arr']):>13}{om:>11}{money(s['final_cash']):>14}{(s['final_rule_of_40'] or 0):>7.0f}{pq:>9}")
    pw = r["probability_weighted"]
    L += ["", f"Probability-weighted: ARR {money(pw['expected_arr'])}, cash {money(pw['expected_cash'])}; ARR range {money(pw['arr_range'][0])} - {money(pw['arr_range'][1])}",
          "", f"SENSITIVITY around {r['sensitivity']['around']}: change in final ARR % / final cash $ (input moved by points)"]
    for var, rows in r["sensitivity"]["rows"].items():
        L.append(f"  {var:<30}" + " ".join(f"{x['delta_points']:+g}:{x['impact_pct']:+.0f}%/{x['cash_impact']/1000:+,.0f}k" for x in rows))
    L.append("Cash moves by operating income (no working-capital or capex adjustment).")
    if r["findings"]:
        L += ["", "FINDINGS"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. {f['quote']} [{f['rule']}]", f"     Fix: {f['fix']}"]
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Multi-scenario projection with probability weighting and sensitivity")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", "-i", dest="input_opt", help="JSON file (same as positional)")
    for f, h in (("arr", "current ARR"), ("expenses", "quarterly expenses"), ("cash", "cash balance"),
                 ("growth", "base quarterly ARR growth %%"), ("expense-growth", "base quarterly expense growth %%"),
                 ("gross-margin", "base gross margin %%"), ("churn", "base quarterly churn %%")):
        p.add_argument("--" + f, type=float, help=h)
    p.add_argument("--quarters", type=int, help="projection quarters (default 8)")
    p.add_argument("--demo", action="store_true", help="built-in sample (labelled DEMO DATA)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    quick = {"arr": a.arr, "quarterly_expenses": a.expenses, "cash_balance": a.cash}
    base = {"quarterly_arr_growth_pct": a.growth, "quarterly_expense_growth_pct": a.expense_growth,
            "gross_margin_pct": a.gross_margin, "quarterly_churn_pct": a.churn}
    if a.demo:
        data = json.loads(json.dumps(DEMO))
    elif path:
        data = load_object(path)
    elif any(v is not None for v in list(quick.values()) + list(base.values())):
        miss = [k for k, v in {**quick, **base}.items() if v is None]
        if miss:
            raise InputError("quick mode needs all of: arr, expenses, cash, growth, expense-growth, gross-margin, churn (missing: " + ", ".join(miss) + ")")
        data = dict(quick, scenarios={"base": dict(base, name="Base", probability=1.0)})
    else:
        raise InputError("no input: give a JSON file, quick-mode flags, or --demo")
    if a.quarters:
        data["projection_quarters"] = a.quarters
    r = model(data)
    if a.json or a.format == "json":
        if a.demo:
            r["demo"] = True
        print(json.dumps(r, indent=2))
    else:
        print(format_text(r, a.demo))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    run(main)
