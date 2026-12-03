#!/usr/bin/env python3
"""
partner_tier_economics.py - check a partner tier ladder against the deal economics.

Reads a tiers YAML (a `tiers:` list with name, threshold_revenue, discount_pct, rebate_pct;
top-level deal_size and vendor_cogs_pct, optionally partner_cost_pct and min_vendor_margin_pct).
deal_size and vendor_cogs_pct are required: nothing is assumed. The command-line flags override
the file. Without partner_cost_pct the partner's net margin is reported as not computed.

Usage:
    python3 partner_tier_economics.py --tiers assets/sample_tiers.yaml
    python3 partner_tier_economics.py --tiers assets/flawed_tiers.yaml --format json
    python3 partner_tier_economics.py --tiers t.yaml --deal-size 40000 --vendor-cogs-pct 0.2

Exit codes: 0 ladder is coherent, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from channel_common import InputError, add_common_args, emit, fmt_of, num, parse_yaml, read_text

MIN_STEP = 0.02  # HEURISTIC: a tier step under 2 points of margin rarely motivates a partner to graduate


def load(args) -> tuple[list[dict], dict]:
    doc = parse_yaml(read_text(args.tiers, "tiers"))
    tiers = doc.get("tiers")
    if not isinstance(tiers, list) or not tiers or not all(isinstance(t, dict) for t in tiers):
        raise InputError("no tiers found: expected a 'tiers:' list of mappings")
    deal = args.deal_size if args.deal_size is not None else doc.get("deal_size")
    cogs = args.vendor_cogs_pct if args.vendor_cogs_pct is not None else doc.get("vendor_cogs_pct")
    pcost = args.partner_cost_pct if args.partner_cost_pct is not None else doc.get("partner_cost_pct")
    if deal is None:
        raise InputError("deal_size missing: set 'deal_size' in the file or pass --deal-size (no default is assumed)")
    if cogs is None:
        raise InputError("vendor_cogs_pct missing: set it in the file or pass --vendor-cogs-pct (no default is assumed)")
    p = {"deal_size": num(deal, "deal_size", "tiers", 0.01),
         "vendor_cogs_pct": num(cogs, "vendor_cogs_pct", "tiers", 0, 1),
         "partner_cost_pct": None if pcost is None else num(pcost, "partner_cost_pct", "tiers", 0, 1),
         "min_vendor_margin_pct": None if doc.get("min_vendor_margin_pct") is None
         else num(doc["min_vendor_margin_pct"], "min_vendor_margin_pct", "tiers", 0, 1)}
    clean = []
    for i, t in enumerate(tiers, 1):
        w = f"tier {i}"
        for k in ("threshold_revenue", "discount_pct"):
            if k not in t:
                raise InputError(f"{w} ({t.get('name', '?')}): missing '{k}'")
        clean.append({"name": str(t.get("name", f"Tier-{i}")),
                      "threshold": num(t["threshold_revenue"], "threshold_revenue", w, 0),
                      "discount": num(t["discount_pct"], "discount_pct", w, 0, 1),
                      "rebate": num(t.get("rebate_pct", 0), "rebate_pct", w, 0, 1)})
    return clean, p


def analyze(tiers: list[dict], p: dict) -> tuple[list[dict], list[dict]]:
    tiers = sorted(tiers, key=lambda t: t["threshold"])
    rows, findings = [], []
    d = p["deal_size"]
    for i, t in enumerate(tiers):
        total = t["discount"] + t["rebate"]
        vendor_rev = d * (1 - total)
        vendor_gm = vendor_rev * (1 - p["vendor_cogs_pct"])
        partner_gross = d * total
        partner_net = None if p["partner_cost_pct"] is None else d * (total - p["partner_cost_pct"])
        row = {"tier": t["name"], "threshold_revenue": t["threshold"], "discount_pct": t["discount"],
               "rebate_pct": t["rebate"], "total_partner_margin_pct": round(total, 4),
               "vendor_net_per_deal": round(vendor_gm, 2), "partner_gross_per_deal": round(partner_gross, 2),
               "partner_net_per_deal": None if partner_net is None else round(partner_net, 2),
               "deals_to_reach_threshold": round(t["threshold"] / d, 1), "graduation": None}
        quote = f"{t['name']}: discount {t['discount']:.0%} + rebate {t['rebate']:.0%} at ${t['threshold']:,.0f}"
        if total >= 1:
            findings.append({"tier": t["name"], "rule": "margin-over-100", "quote": quote,
                             "threshold": "total partner margin < 100%",
                             "fix": f"cut discount+rebate to below 100% (vendor revenue per deal is ${vendor_rev:,.0f})"})
        elif vendor_gm <= 0 or (p["min_vendor_margin_pct"] is not None and (1 - total) * (1 - p["vendor_cogs_pct"]) < p["min_vendor_margin_pct"]):
            floor = p["min_vendor_margin_pct"] or 0
            max_total = 1 - floor / (1 - p["vendor_cogs_pct"]) if p["vendor_cogs_pct"] < 1 else 0
            findings.append({"tier": t["name"], "rule": "vendor-margin-floor", "quote": quote,
                             "threshold": f"vendor gross margin > {floor:.0%} of deal price (yours: {(1 - total) * (1 - p['vendor_cogs_pct']):.1%})",
                             "fix": f"cap discount+rebate at {max_total:.1%} (now {total:.1%})"})
        if partner_net is not None and partner_net <= 0:
            findings.append({"tier": t["name"], "rule": "partner-unprofitable", "quote": quote,
                             "threshold": f"partner margin > partner_cost_pct {p['partner_cost_pct']:.0%}",
                             "fix": f"raise total margin above {p['partner_cost_pct']:.0%} (now {total:.1%}) or lower the partner's cost to serve"})
        if i + 1 < len(tiers):
            n = tiers[i + 1]
            nt = n["discount"] + n["rebate"]
            step = nt - total
            row["graduation"] = {"next_tier": n["name"], "extra_revenue_needed": n["threshold"] - t["threshold"],
                                 "extra_deals_needed": round((n["threshold"] - t["threshold"]) / d, 1),
                                 "margin_step_pct": round(step, 4), "extra_margin_per_deal": round(d * step, 2)}
            gq = f"{t['name']} -> {n['name']}: {total:.0%} -> {nt:.0%} total margin"
            if n["threshold"] == t["threshold"]:
                findings.append({"tier": t["name"], "rule": "duplicate-threshold", "quote": gq,
                                 "threshold": "each tier has a distinct threshold",
                                 "fix": f"give {n['name']} a higher threshold_revenue than ${t['threshold']:,.0f}"})
            elif step <= 0:
                findings.append({"tier": t["name"], "rule": "no-graduation-incentive", "quote": gq,
                                 "threshold": "higher tier pays strictly more",
                                 "fix": f"raise {n['name']} discount+rebate above {total:.0%}, or merge the tiers"})
            elif step < MIN_STEP:
                findings.append({"tier": t["name"], "rule": "weak-graduation-incentive", "quote": gq,
                                 "threshold": f"step >= {MIN_STEP:.0%} (internal heuristic, not a benchmark)",
                                 "fix": f"raise {n['name']} to at least {total + MIN_STEP:.0%} total margin or drop the tier"})
        rows.append(row)
    return rows, findings


def render(rows, findings, p) -> str:
    out = ["# Partner Tier Economics", "",
           f"Read: {len(rows)} tiers; deal size ${p['deal_size']:,.0f}; vendor COGS {p['vendor_cogs_pct']:.0%}; "
           + (f"partner cost to serve {p['partner_cost_pct']:.0%} of deal price" if p["partner_cost_pct"] is not None
              else "partner cost not supplied (partner net not computed)"), "",
           "| Tier | Threshold | Discount | Rebate | Total | Vendor net/deal | Partner net/deal | Deals to threshold |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        pn = "n/a" if r["partner_net_per_deal"] is None else f"${r['partner_net_per_deal']:,.0f}"
        out.append(f"| {r['tier']} | ${r['threshold_revenue']:,.0f} | {r['discount_pct']:.1%} | {r['rebate_pct']:.1%} | "
                   f"{r['total_partner_margin_pct']:.1%} | ${r['vendor_net_per_deal']:,.0f} | {pn} | {r['deals_to_reach_threshold']} |")
    out += ["", "Rebates are counted as margin earned on every deal; if yours is paid only at threshold, the per-deal figures overstate early-year cost.", ""]
    for r in rows:
        g = r["graduation"]
        if g:
            out.append(f"- {r['tier']} -> {g['next_tier']}: +${g['extra_revenue_needed']:,.0f} revenue ({g['extra_deals_needed']} deals) "
                       f"buys +{g['margin_step_pct']:.1%} margin (+${g['extra_margin_per_deal']:,.0f} per deal)")
    out.append("")
    for f in findings:
        out.append(f"- FINDING [{f['rule']}] {f['quote']} (threshold: {f['threshold']}). Fix: {f['fix']}")
    out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(actions(findings), 1)]
    out += ["", f"FIX {len(findings)} issue(s)" if findings else "PASS: tier ladder is coherent at this deal size"]
    return "\n".join(out)


def actions(findings) -> list[str]:
    if not findings:
        return ["Stress-test the ladder at your smallest and largest realistic deal size."]
    return [f"{f['tier']}: {f['fix']}" for f in findings[:3]]


def main() -> int:
    ap = argparse.ArgumentParser(description="Check partner tier economics", epilog=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tiers", required=True, help="Tier definitions YAML")
    ap.add_argument("--deal-size", type=float, help="Typical deal size (overrides file)")
    ap.add_argument("--partner-cost-pct", type=float, help="Partner cost to serve, fraction of deal price (overrides file)")
    ap.add_argument("--vendor-cogs-pct", type=float, help="Vendor COGS, fraction of vendor revenue (overrides file)")
    add_common_args(ap)
    args = ap.parse_args()
    try:
        tiers, p = load(args)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    rows, findings = analyze(tiers, p)
    text = render(rows, findings, p)
    result: dict[str, Any] = {"verdict": "FIX" if findings else "PASS",
              "read": {"tiers": len(rows), **p}, "tiers": rows, "findings": findings,
              "next_actions": actions(findings), "markdown": text}
    return emit(result, text, fmt_of(args), args.output)


if __name__ == "__main__":
    sys.exit(main())
