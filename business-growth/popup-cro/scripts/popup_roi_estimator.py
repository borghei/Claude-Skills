#!/usr/bin/env python3
"""Popup ROI Estimator - model the lead pipeline and revenue of a popup program.

Input: JSON with "popup_performance" (monthly_visitors, popup_view_rate_pct,
popup_conversion_rate_pct, lead_to_customer_rate_pct), "business_metrics"
(avg_customer_ltv or avg_order_value, monthly_popup_tool_cost) and an optional
"other_channels" list. Every required value must be supplied; none is defaulted.

Usage:
    python popup_roi_estimator.py roi_data.json
    python popup_roi_estimator.py roi_data.json --format json

Exit codes: 0 no findings, 1 findings (loss-making, weak LTV:CAC, costlier than
another channel), 2 unusable input.
"""

import argparse
import json
import sys

LTV_CAC_FLOOR = 3.0   # common SaaS rule of thumb; heuristic, not a law
WHATIF_UPLIFTS = [10, 25, 50]  # hypothetical sensitivity steps, not benchmarks


class InputError(Exception):
    pass


def need(section: dict, sec_name: str, key: str, pct=False, optional=False):
    if key not in section or section[key] is None:
        if optional:
            return None
        raise InputError(f"missing {sec_name}.{key}")
    v = section[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"{sec_name}.{key} must be a number, got {v!r}")
    if v < 0 or (pct and v > 100):
        raise InputError(f"{sec_name}.{key} out of range: {v}" + (" (expected 0-100)" if pct else ""))
    return v


def div(a, b):
    return a / b if b else None


def r2(x):
    return None if x is None else round(x, 2)


def estimate(data) -> dict:
    if not isinstance(data, dict):
        raise InputError("expected a JSON object")
    pop = data.get("popup_performance")
    biz = data.get("business_metrics")
    if not isinstance(pop, dict):
        raise InputError("missing popup_performance object")
    if not isinstance(biz, dict):
        raise InputError("missing business_metrics object")
    visitors = need(pop, "popup_performance", "monthly_visitors")
    view = need(pop, "popup_performance", "popup_view_rate_pct", pct=True) / 100
    conv = need(pop, "popup_performance", "popup_conversion_rate_pct", pct=True) / 100
    l2c = need(pop, "popup_performance", "lead_to_customer_rate_pct", pct=True) / 100
    cost = need(biz, "business_metrics", "monthly_popup_tool_cost")
    ltv = need(biz, "business_metrics", "avg_customer_ltv", optional=True)
    aov = need(biz, "business_metrics", "avg_order_value", optional=True)
    if not ltv and not aov:
        raise InputError("need business_metrics.avg_customer_ltv or avg_order_value (> 0); revenue cannot be modelled without one")
    if visitors <= 0:
        raise InputError("popup_performance.monthly_visitors must be > 0")
    value = ltv if ltv else aov
    metric = "avg_customer_ltv" if ltv else "avg_order_value"

    imps = visitors * view
    leads = imps * conv
    custs = leads * l2c
    rev_m = custs * value
    cpl = div(cost, leads)
    cac = div(cost, custs)
    ltv_cac = div(value, cac) if cac else None
    profit_m = rev_m - cost
    roi = div(profit_m, cost)  # monthly == annual ratio
    # break-even conversion rate: revenue == cost
    per_lead = l2c * value * imps
    be_conv = div(cost, per_lead)

    channels = [{"channel": "Popup Lead Capture", "monthly_leads": round(leads, 1),
                 "monthly_customers": round(custs, 2), "cost_per_lead": r2(cpl),
                 "cac": r2(cac), "value_to_cac": r2(ltv_cac)}]
    others = data.get("other_channels") or []
    if not isinstance(others, list):
        raise InputError("other_channels must be a list")
    for i, ch in enumerate(others):
        if not isinstance(ch, dict):
            raise InputError(f"other_channels[{i}] must be an object")
        nm = str(ch.get("name", f"channel_{i+1}"))
        cl = need(ch, nm, "monthly_leads")
        cc = need(ch, nm, "monthly_customers")
        ccost = need(ch, nm, "monthly_cost")
        ccac = div(ccost, cc)
        channels.append({"channel": nm, "monthly_leads": cl, "monthly_customers": cc,
                         "cost_per_lead": r2(div(ccost, cl)), "cac": r2(ccac),
                         "value_to_cac": r2(div(value, ccac))})

    whatif = []
    for up in WHATIF_UPLIFTS:
        nl = imps * conv * (1 + up / 100)
        nc = nl * l2c
        nr = nc * value
        whatif.append({"scenario": f"what-if conversion +{up}% (hypothetical, not a forecast)",
                       "conversion_rate_pct": round(conv * 100 * (1 + up / 100), 3),
                       "monthly_leads": round(nl, 1), "monthly_revenue": round(nr, 2),
                       "incremental_monthly_revenue": round(nr - rev_m, 2)})

    findings = []
    if rev_m < cost:
        be = f"{be_conv*100:.2f}%" if be_conv else "n/a"
        findings.append({"rule": "revenue covers tool cost",
                         "found": f"modelled monthly revenue {rev_m:,.2f} < monthly_popup_tool_cost {cost:,.2f} (ROI {roi*100:.0f}%)",
                         "fix": f"Raise popup_conversion_rate_pct from {conv*100:.2f}% to at least {be} to break even, or move to a plan costing under {rev_m:,.2f}/month",
                         "basis": "arithmetic on your inputs"})
    if ltv_cac is not None and ltv_cac < LTV_CAC_FLOOR:
        findings.append({"rule": f"{metric} : CAC >= {LTV_CAC_FLOOR:g}",
                         "found": f"popup CAC {cac:,.2f} against {metric} {value:,.2f} gives {ltv_cac:.2f}:1",
                         "fix": f"Cut CAC to {value/LTV_CAC_FLOOR:,.2f} or less (raise lead_to_customer_rate_pct, add lead qualification, or lower tool cost)",
                         "basis": "LTV:CAC 3:1 rule of thumb (heuristic)"})
    if cac is not None:
        for ch in channels[1:]:
            if ch["cac"] and ch["cac"] < cac:
                findings.append({"rule": "popup CAC vs other channels",
                                 "found": f"popup CAC {cac:,.2f} is above {ch['channel']} CAC {ch['cac']:,.2f}",
                                 "fix": f"Shift budget toward {ch['channel']} or bring popup CAC below {ch['cac']:,.2f}",
                                 "basis": "your channel inputs"})
    if custs < 1:
        findings.append({"rule": "enough volume to measure",
                         "found": f"model yields {custs:.2f} customers per month from {leads:.1f} leads",
                         "fix": "Judge on leads and lead quality, not revenue, until monthly leads exceed ~1 / lead_to_customer_rate",
                         "basis": "arithmetic on your inputs"})

    next_actions = [x["fix"] for x in findings][:3]
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue(s)"
    return {
        "read": {"revenue_metric": metric, "other_channels": len(others)},
        "verdict": verdict,
        "pipeline": {"monthly_visitors": visitors, "monthly_impressions": round(imps, 1),
                     "monthly_leads": round(leads, 1), "monthly_customers": round(custs, 2)},
        "revenue": {"value_per_customer": value, "monthly_revenue": r2(rev_m),
                    "annual_revenue": r2(rev_m * 12), "monthly_cost": cost,
                    "monthly_profit": r2(profit_m), "annual_profit": r2(profit_m * 12),
                    "roi_pct": None if roi is None else round(roi * 100, 1),
                    "break_even_conversion_pct": None if be_conv is None else round(be_conv * 100, 3)},
        "unit_economics": {"cost_per_lead": r2(cpl), "cac": r2(cac), "value_to_cac": r2(ltv_cac)},
        "channel_comparison": channels,
        "what_if": whatif,
        "findings": findings,
        "next_actions": next_actions,
    }


def fmt(x, money=False):
    if x is None:
        return "n/a (zero denominator)"
    return f"{x:,.2f}" if money else str(x)


def format_text(r: dict) -> str:
    p, v, u = r["pipeline"], r["revenue"], r["unit_economics"]
    L = [f"Popup ROI: read inputs, revenue basis = {r['read']['revenue_metric']}, "
         f"{r['read']['other_channels']} other channel(s)", "",
         "Pipeline (monthly)",
         f"  visitors {p['monthly_visitors']:,.0f} -> impressions {p['monthly_impressions']:,.1f} -> leads {p['monthly_leads']:,.1f} -> customers {p['monthly_customers']:,.2f}",
         "Revenue",
         f"  monthly revenue {fmt(v['monthly_revenue'], True)}, cost {fmt(v['monthly_cost'], True)}, profit {fmt(v['monthly_profit'], True)}; annual profit {fmt(v['annual_profit'], True)}",
         f"  ROI {fmt(v['roi_pct'])}%  | break-even conversion {fmt(v['break_even_conversion_pct'])}%",
         "Unit economics",
         f"  cost/lead {fmt(u['cost_per_lead'], True)}, CAC {fmt(u['cac'], True)}, value:CAC {fmt(u['value_to_cac'])}",
         "Channels"]
    for c in r["channel_comparison"]:
        L.append(f"  {c['channel']:<22} leads {c['monthly_leads']:>8}  CAC {fmt(c['cac'], True)}  value:CAC {fmt(c['value_to_cac'])}")
    L.append("What-if (hypothetical uplifts, not benchmarks)")
    for s in r["what_if"]:
        L.append(f"  {s['scenario']}: leads {s['monthly_leads']:,.1f}, extra revenue {s['incremental_monthly_revenue']:+,.2f}/mo")
    if r["findings"]:
        L += ["", "Findings"]
        for x in r["findings"]:
            L += [f"  - {x['rule']}", f"      found: {x['found']}", f"      fix:   {x['fix']}", f"      basis: {x['basis']}"]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description="Estimate the revenue and ROI of a popup lead-capture program (JSON input; no defaults are assumed).")
    ap.add_argument("input_file", nargs="?", help="JSON file with popup_performance and business_metrics")
    ap.add_argument("--input", dest="input_opt", help="same as the positional path")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", dest="as_json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input_file
    try:
        if not path:
            raise InputError("no input file given")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            raise InputError(f"file not found: {path}")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise InputError(f"invalid JSON in {path}: {e}")
        except OSError as e:
            raise InputError(f"cannot read {path}: {e}")
        result = estimate(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, indent=2) if (a.format == "json" or a.as_json) else format_text(result))
    sys.exit(0 if not result["findings"] else 1)


if __name__ == "__main__":
    main()
