#!/usr/bin/env python3
"""Unit Economics Calculator.

LTV (simple, gross-margin adjusted, discounted), CAC, LTV:CAC and CAC payback
from a JSON file of your own figures. Nothing is assumed: gross margin and
churn must be supplied (churn may be derived from churned_customers).

Input JSON fields:
  required: total_customers, new_customers, total_mrr, sales_marketing_spend,
            gross_margin (0-1)
  churn:    monthly_churn_rate (0-1) OR churned_customers (churn is then
            churned_customers / total_customers; pass total_customers as the
            customers at the START of the period for a true rate)
  optional: arpu (default total_mrr / total_customers), period, net_new_mrr
            (adds the magic number), churned_customers

All money is per month for ARPU and per period for sales_marketing_spend,
so CAC = spend / new_customers must cover the same period as new_customers.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 unit_economics.py metrics.json
    python3 unit_economics.py metrics.json --format json --discount-rate 0.10
    python3 unit_economics.py --interactive
"""

import argparse
import json
import sys
from typing import Any, Dict, List


class InputError(Exception):
    pass


def num(d: Dict[str, Any], k: str, lo=None, hi=None, hi_inc=True) -> float:
    v = d[k]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{k} must be a number, got {v!r}")
    if lo is not None and v < lo:
        raise InputError(f"{k}={v} is below the allowed minimum {lo}")
    if hi is not None and (v > hi if hi_inc else v >= hi):
        raise InputError(f"{k}={v} is above the allowed maximum {hi}")
    return float(v)


def validate(d: Any) -> Dict[str, Any]:
    if not isinstance(d, dict) or not d:
        raise InputError("input must be a non-empty JSON object")
    miss = [k for k in ("total_customers", "new_customers", "total_mrr", "sales_marketing_spend", "gross_margin") if k not in d]
    if "monthly_churn_rate" not in d and "churned_customers" not in d:
        miss.append("monthly_churn_rate (or churned_customers)")
    if miss:
        raise InputError("missing required field(s): " + ", ".join(miss) + ". No defaults are assumed for margin or churn; supply your own.")
    v = {}
    v["total_customers"] = num(d, "total_customers", 0)
    if v["total_customers"] <= 0:
        raise InputError("total_customers must be positive")
    v["new_customers"] = num(d, "new_customers", 0)
    v["total_mrr"] = num(d, "total_mrr", 0)
    v["sales_marketing_spend"] = num(d, "sales_marketing_spend", 0)
    v["gross_margin"] = num(d, "gross_margin", 0, 1)
    if "monthly_churn_rate" in d:
        v["monthly_churn_rate"] = num(d, "monthly_churn_rate", 0, 1)
        v["churn_source"] = "monthly_churn_rate as supplied"
    else:
        ch = num(d, "churned_customers", 0)
        if ch > v["total_customers"]:
            raise InputError(f"churned_customers={ch:g} exceeds total_customers={v['total_customers']:g}")
        v["monthly_churn_rate"] = ch / v["total_customers"]
        v["churn_source"] = f"churned_customers {ch:g} / total_customers {v['total_customers']:g}"
    if "churned_customers" in d:
        v["churned_customers"] = num(d, "churned_customers", 0)
    v["arpu"] = num(d, "arpu", 0) if "arpu" in d else v["total_mrr"] / v["total_customers"]
    if "net_new_mrr" in d:
        v["net_new_mrr"] = num(d, "net_new_mrr")
    v["period"] = str(d.get("period", "unspecified"))
    return v


def compute(v: Dict[str, Any], annual_dr: float) -> Dict[str, Any]:
    arpu, gm, churn = v["arpu"], v["gross_margin"], v["monthly_churn_rate"]
    mdr = (1 + annual_dr) ** (1 / 12) - 1
    cac = v["sales_marketing_spend"] / v["new_customers"] if v["new_customers"] > 0 else None
    contrib = arpu * gm
    ltv_simple = arpu / churn if churn > 0 else None
    ltv_gm = contrib / churn if churn > 0 else None
    ltv_dcf = None
    if churn > 0:
        s, ltv_dcf = 1.0, 0.0
        for mth in range(1, 61):
            s *= (1 - churn)
            ltv_dcf += contrib * s / (1 + mdr) ** mth
    r = lambda x, k=2: None if x is None else round(x, k)
    ratio = lambda l: None if (l is None or not cac) else round(l / cac, 2)
    payback = cac / contrib if (cac is not None and contrib > 0) else None
    magic = None
    if "net_new_mrr" in v and v["sales_marketing_spend"] > 0:
        magic = (v["net_new_mrr"] * 12) / v["sales_marketing_spend"]
    return {
        "period": v["period"],
        "inputs": {"total_customers": v["total_customers"], "new_customers": v["new_customers"],
                   "total_mrr": v["total_mrr"], "arpu": r(arpu), "gross_margin": gm,
                   "monthly_churn_rate": round(churn, 4), "churn_source": v["churn_source"],
                   "sales_marketing_spend": v["sales_marketing_spend"], "annual_discount_rate": annual_dr},
        "ltv": {"simple": r(ltv_simple), "gross_margin_adjusted": r(ltv_gm), "dcf_60_months": r(ltv_dcf)},
        "cac": r(cac),
        "ltv_cac_ratio": {"simple": ratio(ltv_simple), "gross_margin_adjusted": ratio(ltv_gm), "dcf_60_months": ratio(ltv_dcf)},
        "payback_months": r(payback, 1),
        "avg_customer_lifetime_months": r(1 / churn, 1) if churn > 0 else None,
        "monthly_contribution_margin": r(contrib),
        "magic_number": r(magic),
    }


def findings(res: Dict[str, Any]) -> List[Dict[str, str]]:
    f = []
    i = res["inputs"]
    cac, ltv, ratio = res["cac"], res["ltv"]["gross_margin_adjusted"], res["ltv_cac_ratio"]["gross_margin_adjusted"]
    gm, churn, arpu = i["gross_margin"], i["monthly_churn_rate"], i["arpu"]
    if cac is None:
        f.append({"rule": "no-new-customers", "quote": "new_customers = 0", "threshold": "CAC needs at least 1 new customer in the period",
                  "fix": "Use a period with new customers, or sum S&M spend and new customers over a longer window."})
    if churn == 0:
        f.append({"rule": "zero-churn", "quote": f"monthly churn 0 ({i['churn_source']})",
                  "threshold": "LTV = margin x ARPU / churn is undefined at 0 churn",
                  "fix": "LTV and LTV:CAC are reported as n/a. Measure churn over 6-12 months of history instead of one month, or cap lifetime yourself (e.g. 36 months: LTV = ARPU x margin x 36)."})
    if ratio is not None and ratio < 3:
        need_cac = ltv / 3
        need_churn = arpu * gm / (3 * cac)
        sev = "loses money on each customer (below 1)" if ratio < 1 else "below 3"
        f.append({"rule": "ltv-cac", "quote": f"LTV:CAC {ratio}x = LTV {ltv:,.2f} / CAC {cac:,.2f} ({sev})",
                  "threshold": "3x (common rule of thumb, heuristic, varies by stage and segment)",
                  "fix": f"Reach 3x by cutting CAC to {need_cac:,.2f} (now {cac:,.2f}) or cutting monthly churn to {need_churn*100:.2f}% (now {churn*100:.2f}%)."})
    pb = res["payback_months"]
    if pb is not None and pb > 18:
        f.append({"rule": "payback", "quote": f"CAC payback {pb:.1f} months = CAC {cac:,.2f} / (ARPU {arpu:,.2f} x margin {gm:.2f})",
                  "threshold": "18 months (heuristic; many teams target 12)",
                  "fix": f"Get under 18 months with CAC at most {18*res['monthly_contribution_margin']:,.2f} (now {cac:,.2f}) or ARPU at least {cac/(18*gm):,.2f} (now {arpu:,.2f})."})
    if churn > 0.05:
        f.append({"rule": "churn", "quote": f"monthly churn {churn*100:.1f}% ({i['churn_source']})",
                  "threshold": "5% a month (heuristic for SMB-priced SaaS)",
                  "fix": f"Cutting churn to 3% lifts gross-margin LTV from {ltv:,.2f} to {arpu*gm/0.03:,.2f}; start with the first 90 days of customer life." if ltv is not None else "Reduce churn before scaling spend."})
    return f


def n(v, suffix=""):
    return "n/a" if v is None else f"{v:,.2f}{suffix}"


def render(res, fnd, actions, verdict):
    i, l, rt = res["inputs"], res["ltv"], res["ltv_cac_ratio"]
    L = [f"Unit economics, period {res['period']}",
         f"Read: customers {i['total_customers']:g}, new {i['new_customers']:g}, MRR {i['total_mrr']:,.2f}, ARPU {i['arpu']:,.2f}, "
         f"gross margin {i['gross_margin']*100:.1f}%, S&M {i['sales_marketing_spend']:,.2f}",
         f"Churn used: {i['monthly_churn_rate']*100:.2f}% ({i['churn_source']})", "",
         f"CAC                    {n(res['cac'])}",
         f"LTV simple             {n(l['simple'])}   (LTV:CAC {n(rt['simple'], 'x')})",
         f"LTV gross-margin adj.  {n(l['gross_margin_adjusted'])}   (LTV:CAC {n(rt['gross_margin_adjusted'], 'x')})",
         f"LTV discounted 60 mo   {n(l['dcf_60_months'])}   (LTV:CAC {n(rt['dcf_60_months'], 'x')}, {i['annual_discount_rate']*100:.0f}% a year)",
         f"CAC payback            {n(res['payback_months'], ' months')}",
         f"Avg lifetime           {n(res['avg_customer_lifetime_months'], ' months')}",
         f"Monthly contribution   {n(res['monthly_contribution_margin'])}"]
    if res["magic_number"] is not None:
        L.append(f"Magic number           {res['magic_number']} (annualised net new MRR / S&M spend for the period)")
    L.append("")
    for k, x in enumerate(fnd, 1):
        L.append(f"{k}. [{x['rule']}] {x['quote']}\n   threshold: {x['threshold']}\n   fix: {x['fix']}")
    if actions:
        L.append("\nNext actions:")
        L += [f"  {k}. {a}" for k, a in enumerate(actions, 1)]
    L.append(verdict)
    return "\n".join(L)


def interactive() -> Dict[str, Any]:
    ask = lambda q: input(q)
    try:
        return {"total_customers": float(ask("Customers at start of period: ")),
                "new_customers": float(ask("New customers this period: ")),
                "churned_customers": float(ask("Churned customers this period: ")),
                "total_mrr": float(ask("Total MRR: ")), "gross_margin": float(ask("Gross margin (0-1): ")),
                "sales_marketing_spend": float(ask("Sales & marketing spend for the period: ")),
                "period": ask("Period label: ") or "unspecified"}
    except (ValueError, EOFError):
        raise InputError("interactive answers must be numbers")


def main() -> int:
    ap = argparse.ArgumentParser(description="LTV, CAC, LTV:CAC and payback from your own figures. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("file", nargs="?", help="JSON file (see module docstring for fields)")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--discount-rate", type=float, default=0.10, help="annual discount rate for discounted LTV (default 0.10, an assumption you should set)")
    ap.add_argument("--interactive", action="store_true", help="type the figures in instead of passing a file")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    try:
        if a.interactive:
            raw = interactive()
        elif a.file:
            try:
                with open(a.file, encoding="utf-8") as fh:
                    raw = json.load(fh)
            except (OSError, UnicodeDecodeError) as e:
                raise InputError(f"cannot read {a.file}: {e}")
            except json.JSONDecodeError as e:
                raise InputError(f"{a.file} is not valid JSON: {e}")
        else:
            raise InputError("give a JSON file or --interactive")
        if not -0.99 < a.discount_rate < 5:
            raise InputError("--discount-rate must be a fraction such as 0.10")
        res = compute(validate(raw), a.discount_rate)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    fnd = findings(res)
    order = ["no-new-customers", "zero-churn", "ltv-cac", "payback", "churn"]
    actions = [x["fix"] for r in order for x in fnd if x["rule"] == r][:3]
    verdict = f"FIX {len(fnd)} issue{'s' if len(fnd) != 1 else ''}" if fnd else "PASS"
    if fmt == "json":
        print(json.dumps({"unit_economics": res, "findings": fnd, "next_actions": actions, "verdict": verdict}, indent=2))
    else:
        print(render(res, fnd, actions, verdict))
    return 1 if fnd else 0


if __name__ == "__main__":
    sys.exit(main())
