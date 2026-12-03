#!/usr/bin/env python3
"""Forecast Builder.

Monthly revenue forecast by scenario (growth-based, or unit x price drivers),
a 13-week cash projection, and a historical trend check. Assumptions are
compared with your own history and flagged when they disagree. Nothing is
defaulted: a missing assumption is reported and its section is skipped.

Usage:
    python3 forecast_builder.py forecast_data.json
    python3 forecast_builder.py forecast_data.json --format json
    python3 forecast_builder.py forecast_data.json --scenarios base,bear

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import sys
from statistics import mean

from fin_common import InputError, finish, load_json, money, num

WEEKS = 13


def regression(xs, ys):
    n = len(xs)
    if n < 2:
        return None
    mx, my = mean(xs), mean(ys)
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    slope = sxy / sxx
    return {"slope": slope, "r_squared": (sxy ** 2 / (sxx * syy)) if syy > 0 else None}


def history(data):
    h = data.get("historical_periods")
    if not isinstance(h, list) or not h:
        return None, "historical_periods: missing"
    rows = []
    for i, p in enumerate(h, 1):
        probs = []
        r = num(p, "revenue", probs, f"historical_periods[{i}].revenue")
        if r is None:
            return None, "; ".join(probs)
        rows.append({"revenue": r, "gross_profit": p.get("gross_profit"), "operating_income": p.get("operating_income"),
                     "period": p.get("period", i)})
    return rows, None


def forecast(scn, hist, asm, drivers, months_per_hist, adj, n):
    """Returns (periods, notes) for one scenario. Raises InputError if inputs missing."""
    miss = []
    gm = num(asm, "gross_margin", miss, "assumptions.gross_margin")
    opx = num(asm, "opex_pct_revenue", miss, "assumptions.opex_pct_revenue")
    g_ann = num(asm, "revenue_growth_rate", miss, "assumptions.revenue_growth_rate")
    u, pr = drivers.get("units"), drivers.get("pricing")
    driver_mode = isinstance(u, dict) and isinstance(pr, dict) and bool(u) and bool(pr)
    if driver_mode:
        miss = [m for m in miss if "revenue_growth_rate" not in m]
        bu = num(u, "base_units", miss, "drivers.units.base_units")
        ug = num(u, "growth_rate", miss, "drivers.units.growth_rate")
        bp = num(pr, "base_price", miss, "drivers.pricing.base_price")
        pg = num(pr, "annual_increase", miss, "drivers.pricing.annual_increase")
    else:
        if not hist:
            miss.append("historical_periods (needed as the starting revenue when no unit/price drivers)")
        if not months_per_hist:
            miss.append("assumptions.history_period_months (length of one historical period)")
    if miss:
        raise InputError("forecast inputs missing: " + "; ".join(miss))
    g_adj, m_adj = adj
    margin = gm + m_adj
    out = []
    if driver_mode:
        units, price = bu, bp
        for k in range(1, n + 1):
            units *= 1 + (ug + g_adj) / 12
            if k % 12 == 0:
                price *= 1 + pg
            out.append((k, units * price))
        growth = ug + g_adj
    else:
        rev = hist[-1]["revenue"] / months_per_hist  # monthly run-rate
        mg = (1 + g_ann + g_adj) ** (1 / 12) - 1
        for k in range(1, n + 1):
            rev *= 1 + mg
            out.append((k, rev))
        growth = g_ann + g_adj
    periods = [{"period": k, "revenue": r, "gross_profit": r * margin, "opex": r * opx,
                "operating_income": r * (margin - opx)} for k, r in out]
    return {"scenario": scn, "mode": "unit x price drivers" if driver_mode else "growth rate",
            "growth_rate": growth, "gross_margin": margin, "periods": periods,
            "total_revenue": sum(p["revenue"] for p in periods),
            "total_operating_income": sum(p["operating_income"] for p in periods)}


def cash_flow(cfi):
    miss = []
    opening = num(cfi, "opening_cash_balance", miss, "cash_flow_inputs.opening_cash_balance")
    wrev = num(cfi, "weekly_revenue", miss, "cash_flow_inputs.weekly_revenue")
    rate = num(cfi, "collection_rate", miss, "cash_flow_inputs.collection_rate")
    lag = cfi.get("collection_lag_weeks") if isinstance(cfi, dict) else None
    if not isinstance(lag, int) or isinstance(lag, bool) or lag < 0:
        miss.append("cash_flow_inputs.collection_lag_weeks: missing or not a whole number >= 0")
    costs = {k: num(cfi, k, miss, f"cash_flow_inputs.{k}") for k in
             ("weekly_payroll", "weekly_rent", "weekly_operating", "weekly_other")}
    if miss:
        return None, miss
    due = cfi.get("receivables_due")
    if due is not None and (not isinstance(due, list) or len(due) != lag):
        return None, [f"cash_flow_inputs.receivables_due: must be a list of {lag} amounts"]
    pipeline = [float(x) for x in due] if due else [0.0] * lag
    weekly_out = sum(costs.values())
    items = cfi.get("one_time_items") or []
    bal, rows = opening, []
    for w in range(1, WEEKS + 1):
        pipeline.append(wrev * rate)
        coll = pipeline.pop(0)
        ot_in = sum(i.get("amount", 0) for i in items if i.get("week") == w and i.get("amount", 0) > 0)
        ot_out = -sum(i.get("amount", 0) for i in items if i.get("week") == w and i.get("amount", 0) < 0)
        net = coll + ot_in - weekly_out - ot_out
        bal += net
        rows.append({"week": w, "inflows": coll + ot_in, "outflows": weekly_out + ot_out, "net": net, "closing": bal,
                     "notes": ", ".join(str(i.get("description", "")) for i in items if i.get("week") == w)})
    lo = min(rows, key=lambda r: r["closing"])
    avg_net = sum(r["net"] for r in rows) / WEEKS
    return {"opening": opening, "closing": bal, "minimum": lo["closing"], "minimum_week": lo["week"],
            "weekly_outflow": weekly_out, "average_weekly_net": avg_net,
            "runway_weeks": opening / -avg_net if avg_net < 0 else None,
            "assumption": ("receivables_due supplied" if due else
                           f"no opening receivables: collections are 0 for weeks 1-{lag}"),
            "weeks": rows}, []


def checks(hist, asm, months, scen, cf):
    F = []
    if cf:
        neg = [r for r in cf["weeks"] if r["closing"] < 0]
        if neg:
            w = neg[0]
            F.append({"rule": "cash-negative",
                      "evidence": f"closing balance {money(w['closing'])} in week {w['week']}; lowest {money(cf['minimum'])} in week {cf['minimum_week']}",
                      "threshold": "balance must stay >= 0 in every week",
                      "fix": f"arrange {money(-cf['minimum'])} of funding or defer outflows before week {w['week']}",
                      "impact": 100 + -cf["minimum"] / 1e3})
        elif cf["weekly_outflow"] > 0 and cf["minimum"] < 4 * cf["weekly_outflow"]:
            F.append({"rule": "cash-buffer-thin",
                      "evidence": f"lowest balance {money(cf['minimum'])} (week {cf['minimum_week']}) is under 4 weeks of outflows ({money(4 * cf['weekly_outflow'])})",
                      "threshold": "4 weeks of outflows (internal heuristic)",
                      "fix": f"raise the minimum balance by {money(4 * cf['weekly_outflow'] - cf['minimum'])} via a credit line or slower payables",
                      "impact": 50})
    if hist and months and len(hist) >= 3:
        revs = [h["revenue"] for h in hist]
        gr = [(b - a) / a for a, b in zip(revs, revs[1:]) if a > 0]
        if gr:
            annual = (1 + mean(gr)) ** (12 / months) - 1
            g = asm.get("revenue_growth_rate")
            if isinstance(g, (int, float)) and abs(g - annual) > 0.10:
                F.append({"rule": "growth-vs-history",
                          "evidence": f"assumed growth {g:.1%}/yr; history averages {annual:.1%}/yr over {len(hist)} periods",
                          "threshold": "more than 10 points apart (internal heuristic)",
                          "fix": f"set assumptions.revenue_growth_rate near {annual:.1%} or document what changes", "impact": 40})
        gp = [h for h in hist if isinstance(h["gross_profit"], (int, float))]
        if gp and isinstance(asm.get("gross_margin"), (int, float)):
            hm = sum(h["gross_profit"] for h in gp) / sum(h["revenue"] for h in gp)
            if abs(asm["gross_margin"] - hm) > 0.05:
                F.append({"rule": "margin-vs-history",
                          "evidence": f"assumed gross margin {asm['gross_margin']:.1%}; history {hm:.1%}",
                          "threshold": "more than 5 points apart (internal heuristic)",
                          "fix": f"set assumptions.gross_margin to {hm:.1%} or explain the change", "impact": 35})
        ox = [h for h in hist if isinstance(h["gross_profit"], (int, float)) and isinstance(h["operating_income"], (int, float))]
        if ox and isinstance(asm.get("opex_pct_revenue"), (int, float)):
            ho = sum(h["gross_profit"] - h["operating_income"] for h in ox) / sum(h["revenue"] for h in ox)
            if abs(asm["opex_pct_revenue"] - ho) > 0.05:
                F.append({"rule": "opex-vs-history",
                          "evidence": f"assumed opex {asm['opex_pct_revenue']:.1%} of revenue; history {ho:.1%}",
                          "threshold": "more than 5 points apart (internal heuristic)",
                          "fix": f"set assumptions.opex_pct_revenue to {ho:.1%} or explain the change", "impact": 35})
    if hist and months and scen.get("mode") == "unit x price drivers":
        run = hist[-1]["revenue"] / months
        first = scen["periods"][0]["revenue"]
        if run > 0 and abs(first - run) / run > 0.25:
            F.append({"rule": "drivers-vs-run-rate",
                      "evidence": f"unit x price drivers give {money(first)} in month 1; last historical period is {money(run)}/month",
                      "threshold": "more than 25% apart (internal heuristic)",
                      "fix": f"re-base units x price to about {money(run)}/month (e.g. base_units {run / scen['_price']:,.0f} at your base_price)",
                      "impact": 70})
    return F


def main():
    p = argparse.ArgumentParser(description="Scenario revenue forecast and 13-week cash projection.")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--scenarios", default="base,bull,bear", help="comma list; each must exist in input 'scenarios'")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given")
        data = load_json(path, "forecast")
        hist, herr = history(data)
        asm = data.get("assumptions") if isinstance(data.get("assumptions"), dict) else {}
        drivers = data.get("drivers") if isinstance(data.get("drivers"), dict) else {}
        n = data.get("forecast_periods")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            raise InputError("forecast_periods: missing or not a positive integer")
        months = asm.get("history_period_months")
        if months is not None and (isinstance(months, bool) or not isinstance(months, (int, float)) or months <= 0):
            raise InputError("assumptions.history_period_months must be a positive number")
        sc_cfg = data.get("scenarios")
        if not isinstance(sc_cfg, dict) or not sc_cfg:
            raise InputError("scenarios: missing (define base/bull/bear adjustments)")
        names = [s.strip() for s in a.scenarios.split(",") if s.strip()]
        unknown = [s for s in names if s not in sc_cfg]
        if unknown or not names:
            raise InputError(f"unknown scenario(s) {unknown}; input defines {sorted(sc_cfg)}")
        results = {}
        for s in names:
            probs = []
            ga = num(sc_cfg[s], "growth_adjustment", probs, f"scenarios.{s}.growth_adjustment")
            ma = num(sc_cfg[s], "margin_adjustment", probs, f"scenarios.{s}.margin_adjustment")
            if probs:
                raise InputError("; ".join(probs))
            results[s] = forecast(s, hist, asm, drivers, months, (ga, ma), n)
            results[s]["_price"] = drivers.get("pricing", {}).get("base_price") or 1
        cfi = data.get("cash_flow_inputs")
        cf, cf_missing = None, []
        if isinstance(cfi, dict) and cfi:
            cf, cf_missing = cash_flow(cfi)
        else:
            cf_missing = ["cash_flow_inputs: missing"]
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    trend = None
    if hist and len(hist) >= 2:
        revs = [h["revenue"] for h in hist]
        trend = regression([float(i) for i in range(1, len(revs) + 1)], revs)
    first = results[names[0]]
    findings = checks(hist, asm, months, results.get("base", first), cf)
    for s in results.values():
        s.pop("_price", None)
    L = ["FORECAST", f"Read: {len(hist) if hist else 0} historical periods, {n} forecast months, scenarios {', '.join(names)}"]
    if trend:
        L.append(f"Trend: revenue slope {money(trend['slope'])} per period, R-squared "
                 + ("n/a" if trend["r_squared"] is None else f"{trend['r_squared']:.2f}"))
    L.append("\nSCENARIOS (total revenue / operating income over horizon)")
    for s, r in results.items():
        L.append(f"  {s:<6s} {r['mode']:<22s} growth {r['growth_rate']:+.1%}  margin {r['gross_margin']:.1%}  "
                 f"{money(r['total_revenue']):>10s} / {money(r['total_operating_income']):>10s}")
    if cf:
        L.append(f"\n13-WEEK CASH: open {money(cf['opening'])}, close {money(cf['closing'])}, "
                 f"lowest {money(cf['minimum'])} in week {cf['minimum_week']}; runway "
                 + (f"{cf['runway_weeks']:.0f} weeks at current burn" if cf["runway_weeks"] else "n/a (not burning cash)"))
        L.append("  Assumption: " + cf["assumption"])
        for w in cf["weeks"]:
            L.append(f"  wk {w['week']:>2d} net {money(w['net']):>10s} balance {money(w['closing']):>10s}  {w['notes']}")
    else:
        L.append("\n13-WEEK CASH skipped, missing: " + "; ".join(cf_missing))
    result = {"read": {"historical_periods": len(hist) if hist else 0, "forecast_months": n},
              "trend": trend, "scenarios": results, "cash_flow": cf, "cash_flow_missing": cf_missing}
    return finish(result, findings, fmt, "\n".join(L))


if __name__ == "__main__":
    sys.exit(main())
