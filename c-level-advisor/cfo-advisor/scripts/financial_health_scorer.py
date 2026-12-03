#!/usr/bin/env python3
"""Financial Health Scorer - SaaS efficiency metrics scored against heuristic thresholds.

Reads a JSON file (positional or --input, '-' for stdin) and/or flags. A metric whose
inputs are missing is reported as not computed, never defaulted. The composite score is
shown only when at least 6 of 9 metrics could be computed.
Exit codes: 0 no metric rated Poor/Below Average, 1 findings, 2 unusable input.
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cfo_common import InputError, load_object, money, num, run  # noqa: E402

# Thresholds are widely repeated SaaS rules of thumb; they are internal heuristics here,
# not a sourced benchmark study. Treat them as conversation starters for non-SaaS models.
BENCHMARKS = {
    "rule_of_40": (60, 40, 20, 0), "burn_multiple": (1.0, 1.5, 2.0, 3.0),
    "ltv_cac_ratio": (5.0, 3.0, 2.0, 1.0), "cac_payback_months": (6, 12, 18, 24),
    "nrr_pct": (130, 115, 100, 90), "gross_margin_pct": (85, 75, 65, 50),
    "magic_number": (1.5, 1.0, 0.75, 0.5), "arr_per_employee": (250000, 180000, 120000, 80000),
    "runway_months": (24, 18, 12, 6),
}
WEIGHTS = {"rule_of_40": .15, "burn_multiple": .15, "ltv_cac_ratio": .12, "cac_payback_months": .10,
           "nrr_pct": .15, "gross_margin_pct": .10, "magic_number": .08, "arr_per_employee": .07,
           "runway_months": .08}
LOWER_BETTER = {"burn_multiple", "cac_payback_months"}
DEMO = {"company": "SaaSCo", "arr": 3000000, "prev_quarter_arr": 2700000, "revenue_growth_pct": 95,
        "profit_margin_pct": -40, "net_burn_monthly": 350000, "net_new_arr_quarterly": 540000,
        "sales_marketing_spend_quarterly": 450000, "new_customers_quarterly": 20, "arpu_monthly": 2500,
        "gross_margin_pct": 78, "customer_lifetime_months": 36, "nrr_pct": 115, "headcount": 35,
        "cash_balance": 5200000}


def score_metric(v, name):
    ex, good, acc, poor = BENCHMARKS[name]
    if name in LOWER_BETTER:
        if v <= ex: s, r = 100, "Excellent"
        elif v <= good: s, r = 75 + (good - v) / (good - ex) * 25, "Good"
        elif v <= acc: s, r = 50 + (acc - v) / (acc - good) * 25, "Acceptable"
        elif v <= poor: s, r = 25 + (poor - v) / (poor - acc) * 25, "Below Average"
        else: s, r = 25 * poor / v, "Poor"
    else:
        if v >= ex: s, r = 100, "Excellent"
        elif v >= good: s, r = 75 + (v - good) / (ex - good) * 25, "Good"
        elif v >= acc: s, r = 50 + (v - acc) / (good - acc) * 25, "Acceptable"
        elif v >= poor: s, r = 25 + (v - poor) / (acc - poor) * 25, "Below Average"
        else: s, r = (max(0, 25 * v / poor) if poor else 0), "Poor"
    return {"score": round(min(100, max(0, s)), 1), "rating": r, "target_good": good}


def fix_for(name, v, d, ctx):
    """Concrete corrected value for a weak metric."""
    good = BENCHMARKS[name][1]
    if name == "burn_multiple":
        return f"cut net burn to <= {money(good * ctx['nna_q'] / 3)}/month at the current {money(ctx['nna_q'])} quarterly net new ARR, or raise net new ARR to >= {money(ctx['burn_q'] / good)}/quarter"
    if name == "cac_payback_months":
        return f"CAC must fall from {money(ctx['cac'])} to <= {money(good * ctx['contrib'])} (or monthly gross profit per customer rise to >= {money(ctx['cac'] / good)})"
    if name == "ltv_cac_ratio":
        return f"raise LTV to >= {money(good * ctx['cac'])} (longer lifetime, higher ARPU) or cut CAC to <= {money(ctx['ltv'] / good)}"
    if name == "rule_of_40":
        return f"add {good - v:.0f} points: growth + margin must reach {good}% (e.g. margin {ctx['margin'] + good - v:.0f}% at current growth)"
    if name == "nrr_pct":
        return f"lift NRR from {v:.0f}% to >= {good}% via expansion and churn reduction on existing accounts"
    if name == "gross_margin_pct":
        return f"raise gross margin from {v:.0f}% to >= {good}% (cost of revenue per {money(ctx['arr'])} ARR must fall by {(good - v) / 100 * ctx['arr']:,.0f})" if ctx.get("arr") else f"raise gross margin to >= {good}%"
    if name == "magic_number":
        return f"S&M of {money(ctx['sm_q'])}/quarter must yield >= {money(good * ctx['sm_q'])} new ARR/quarter (now {money(ctx['nna_q'])})"
    if name == "arr_per_employee":
        return f"reach {money(good)} ARR per employee: at {money(ctx['arr'])} ARR that is <= {ctx['arr'] / good:.0f} staff (now {ctx['headcount']:.0f})"
    if name == "runway_months":
        return f"hold >= {good} months: net burn <= {money(ctx['cash'] / good)}/month at {money(ctx['cash'])} cash, or raise {money(good * ctx['burn'] - ctx['cash'])}"
    return "n/a"


def calculate(data):
    g = lambda k, **kw: num(data, k, **kw)  # noqa: E731
    arr, growth, margin = g("arr", minimum=0), g("revenue_growth_pct", minimum=-100), g("profit_margin_pct", minimum=-1000, maximum=100)
    burn, nna_q = g("net_burn_monthly"), g("net_new_arr_quarterly")
    sm_q, new_c = g("sales_marketing_spend_quarterly", minimum=0), g("new_customers_quarterly", minimum=0)
    arpu, gm = g("arpu_monthly", minimum=0), g("gross_margin_pct", minimum=-100, maximum=100)
    life, nrr = g("customer_lifetime_months", minimum=0), g("nrr_pct", minimum=0)
    hc, cash, prev = g("headcount", minimum=0), g("cash_balance", minimum=0), g("prev_quarter_arr", minimum=0)
    known = ("arr", "revenue_growth_pct", "profit_margin_pct", "net_burn_monthly", "net_new_arr_quarterly",
             "sales_marketing_spend_quarterly", "new_customers_quarterly", "arpu_monthly", "gross_margin_pct",
             "customer_lifetime_months", "nrr_pct", "headcount", "cash_balance", "prev_quarter_arr")
    if not any(data.get(k) is not None for k in known):
        raise InputError("no recognised financial fields; expected e.g. arr, revenue_growth_pct, net_burn_monthly, cash_balance")

    if nna_q is None and arr is not None and prev:
        nna_q = arr - prev
    cac = sm_q / new_c if sm_q is not None and new_c else None
    contrib = arpu * gm / 100 if arpu is not None and gm is not None else None
    ltv = contrib * life if contrib is not None and life is not None else None

    raw, missing = {}, {}
    def put(name, val, formula, need):
        if val is None:
            missing[name] = need
        else:
            raw[name] = (val, formula)
    put("rule_of_40", growth + margin if growth is not None and margin is not None else None,
        f"{growth}% growth + {margin}% margin", "revenue_growth_pct, profit_margin_pct")
    if burn is not None and burn <= 0:
        missing["burn_multiple"] = "n/a: net burn <= 0 (cash generative)"
        missing["runway_months"] = "n/a: net burn <= 0 (cash generative)"
    else:
        put("burn_multiple", burn * 3 / nna_q if burn and nna_q and nna_q > 0 else None,
            f"{money(burn or 0)}*3 quarterly burn / {money(nna_q or 0)} net new ARR", "net_burn_monthly, net_new_arr_quarterly (> 0)")
        put("runway_months", cash / burn if cash is not None and burn else None,
            f"{money(cash or 0)} cash / {money(burn or 0)} monthly burn", "cash_balance, net_burn_monthly")
    put("ltv_cac_ratio", ltv / cac if ltv is not None and cac else None, f"{money(ltv or 0)} LTV / {money(cac or 0)} CAC",
        "arpu_monthly, gross_margin_pct, customer_lifetime_months, sales_marketing_spend_quarterly, new_customers_quarterly (> 0)")
    put("cac_payback_months", cac / contrib if cac and contrib else None, f"{money(cac or 0)} CAC / {money(contrib or 0)} monthly gross profit",
        "sales_marketing_spend_quarterly, new_customers_quarterly, arpu_monthly, gross_margin_pct")
    put("nrr_pct", nrr, "reported", "nrr_pct")
    put("gross_margin_pct", gm, "reported", "gross_margin_pct")
    put("magic_number", nna_q / sm_q if nna_q is not None and sm_q else None,
        f"{money(nna_q or 0)} net new ARR / {money(sm_q or 0)} S&M (same quarter)", "net_new_arr_quarterly (or arr + prev_quarter_arr), sales_marketing_spend_quarterly (> 0)")
    put("arr_per_employee", arr / hc if arr is not None and hc else None, f"{money(arr or 0)} ARR / {hc or 0:.0f} staff", "arr, headcount (> 0)")

    metrics = {}
    for name, (val, formula) in raw.items():
        metrics[name] = {"value": round(val, 2), "formula": formula, **score_metric(val, name)}
    if len(metrics) < 3:
        raise InputError(f"only {len(metrics)} metric(s) computable; need at least 3 (missing inputs listed: {sorted(missing)})")

    ctx = {"nna_q": nna_q or 0, "burn_q": (burn or 0) * 3, "cac": cac or 0, "contrib": contrib or 0, "ltv": ltv or 0,
           "margin": margin or 0, "arr": arr or 0, "sm_q": sm_q or 0, "headcount": hc or 0, "cash": cash or 0, "burn": burn or 0}
    findings = []
    for name, m in metrics.items():
        if m["rating"] in ("Poor", "Below Average"):
            findings.append({"metric": name, "rule": f"{m['rating']} vs heuristic target {m['target_good']}",
                             "quote": f"{name} = {m['value']} ({m['formula']})", "threshold": f"good >= {m['target_good']}" if name not in LOWER_BETTER else f"good <= {m['target_good']}",
                             "fix": fix_for(name, m["value"], data, ctx), "weight": WEIGHTS[name], "rating": m["rating"]})
    findings.sort(key=lambda f: (f["rating"] != "Poor", -f["weight"]))
    for f in findings:
        f.pop("weight"), f.pop("rating")

    res = {"company": data.get("company", "unnamed"), "stage": data.get("stage", "not given"),
           "read": {"metrics_computed": len(metrics), "metrics_total": len(BENCHMARKS), "fields_used": sorted(k for k in known if data.get(k) is not None)},
           "not_computed": missing, "metrics": metrics, "findings": findings}
    if len(metrics) >= 6:
        w = sum(WEIGHTS[n] for n in metrics)
        comp = sum(m["score"] * WEIGHTS[n] for n, m in metrics.items()) / w
        res["composite_score"] = round(comp, 1)
        res["composite_rating"] = ("Strong" if comp >= 80 else "Healthy" if comp >= 65 else "Acceptable" if comp >= 50
                                   else "Needs Attention" if comp >= 35 else "Critical")
    else:
        res["composite_score"] = None
        res["composite_rating"] = f"not shown: only {len(metrics)} of {len(BENCHMARKS)} metrics computable (need 6)"
    at = sum(1 for m in metrics.values() if m["rating"] in ("Excellent", "Good"))
    res["investor_readiness"] = {"metrics_at_good_or_better": at, "of": len(metrics)}
    res["next_actions"] = [f["fix"] for f in findings[:3]]
    res["verdict"] = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return res


def format_text(r, demo=False):
    L = ["FINANCIAL HEALTH SCORECARD" + ("  [DEMO DATA]" if demo else ""), "=" * 66,
         f"Company: {r['company']}  |  Stage: {r['stage']}",
         f"Read {r['read']['metrics_computed']} of {r['read']['metrics_total']} metrics",
         "COMPOSITE: " + (f"{r['composite_score']}/100 ({r['composite_rating']})" if r["composite_score"] is not None else r["composite_rating"]),
         "", f"{'Metric':<22}{'Value':>12}{'Score':>9}  Rating", "-" * 66]
    for n, m in r["metrics"].items():
        L.append(f"{n:<22}{m['value']:>12,.2f}{m['score']:>7.0f}/100  {m['rating']}")
    for n, why in r["not_computed"].items():
        L.append(f"{n:<22}{'not computed':>12}   needs: {why}")
    if r["findings"]:
        L += ["", "FINDINGS (thresholds are internal heuristics)"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"  {i}. {f['quote']} [{f['rule']}]", f"     Fix: {f['fix']}"]
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", f"{r['investor_readiness']['metrics_at_good_or_better']}/{r['investor_readiness']['of']} computed metrics at Good or better", r["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="SaaS financial health scorecard")
    p.add_argument("input", nargs="?", help="JSON file ('-' for stdin)")
    p.add_argument("--input", "-i", dest="input_opt", help="JSON file (same as positional)")
    for flag, key, h in [("--arr", "arr", "ARR"), ("--revenue-growth", "revenue_growth_pct", "growth %%"),
                         ("--profit-margin", "profit_margin_pct", "profit margin %%"), ("--burn", "net_burn_monthly", "monthly net burn"),
                         ("--cash", "cash_balance", "cash"), ("--nrr", "nrr_pct", "NRR %%"),
                         ("--gross-margin", "gross_margin_pct", "gross margin %%"), ("--headcount", "headcount", "headcount")]:
        p.add_argument(flag, type=float, dest=key, help=h)
    p.add_argument("--demo", action="store_true", help="built-in sample (labelled DEMO DATA)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    keys = ["arr", "revenue_growth_pct", "profit_margin_pct", "net_burn_monthly", "cash_balance", "nrr_pct", "gross_margin_pct", "headcount"]
    flags = {k: getattr(a, k) for k in keys if getattr(a, k) is not None}
    if a.demo:
        data = dict(DEMO)
    elif path:
        data = load_object(path)
    elif flags:
        data = {}
    else:
        raise InputError("no input: give a JSON file, flags (--arr ...), or --demo")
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
