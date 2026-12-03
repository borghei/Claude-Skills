#!/usr/bin/env python3
"""Affiliate Commission Modeler - tier economics and partner payouts from your own numbers.

Reads a JSON file with `business`, `program` (tiers required, no default tiers) and optional
`partners`. Flags tiers that eat too much gross margin or lose money per customer, and tiers that do not escalate. Missing fields are rejected or reported, never defaulted.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 affiliate_commission_modeler.py affiliate.json
    python3 affiliate_commission_modeler.py affiliate.json --format json
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refcommon as rc  # noqa: E402

MAX_SHARE_OF_MARGIN = 50  # internal heuristic: commission <= 50% of gross margin per customer


def analyze(data: dict) -> dict:
    biz, prog = rc.section(data, "business"), rc.section(data, "program")
    m = []
    mrr = rc.number(biz, "avg_monthly_revenue_per_customer", "business.avg_monthly_revenue_per_customer", 0, None, True, m)
    life = rc.number(biz, "avg_customer_lifetime_months", "business.avg_customer_lifetime_months", 0, None, True, m)
    gm = rc.number(biz, "gross_margin_pct", "business.gross_margin_pct", 0, 100, True, m)
    ctype = prog.get("commission_type")
    if ctype not in ("recurring", "flat"):
        m.append("program.commission_type ('recurring' or 'flat')")
    tiers = prog.get("tiers")
    if not isinstance(tiers, list) or not tiers:
        m.append("program.tiers (list of {name, min_conversions, commission_pct})")
    flat = rc.number(prog, "flat_fee_per_conversion", "program.flat_fee_per_conversion", 0, None, ctype == "flat", m)
    if m:
        raise rc.BadInput("missing required field(s): " + ", ".join(m))
    if not mrr or not life:
        raise rc.BadInput("avg_monthly_revenue_per_customer and avg_customer_lifetime_months must be above 0")
    clean = []
    for i, t in enumerate(tiers):
        if not isinstance(t, dict):
            raise rc.BadInput(f"program.tiers[{i}] must be an object")
        mm = []
        pct = rc.number(t, "commission_pct", f"program.tiers[{i}].commission_pct", 0, 100, True, mm)
        mn = rc.number(t, "min_conversions", f"program.tiers[{i}].min_conversions", 0, None, True, mm)
        if mm:
            raise rc.BadInput("missing required field(s): " + ", ".join(mm))
        clean.append({"name": str(t.get("name", f"Tier {i+1}")), "min": mn, "pct": pct})
    clean.sort(key=lambda t: t["min"])

    gm_f = gm / 100
    ltv = mrr * life
    margin_ltv = ltv * gm_f
    findings, rows = [], []
    for t in clean:
        life_comm = mrr * t["pct"] / 100 * life if ctype == "recurring" else flat
        net = margin_ltv - life_comm
        share = life_comm / margin_ltv * 100 if margin_ltv else 0
        rows.append({"tier": t["name"], "min_conversions": t["min"], "commission_pct": t["pct"],
                     "lifetime_commission_per_customer": round(life_comm, 2), "gross_margin_after_commission": round(net, 2),
                     "commission_share_of_margin_pct": round(share, 1),
                     "ltv_cac_ratio": round(margin_ltv / life_comm, 1) if life_comm else None})
        if net <= 0:
            findings.append(rc.finding("tier loses money per customer",
                f"{t['name']}: {t['pct']:g}% commission = ${life_comm:,.2f} over {life:g} months vs gross margin ${margin_ltv:,.2f}",
                "commission < gross margin per customer",
                f"Cap {t['name']} at {gm * 0.5:.0f}% commission or switch to a flat fee under ${margin_ltv * 0.5:,.0f}."))
        elif share > MAX_SHARE_OF_MARGIN:
            findings.append(rc.finding("tier takes too much margin",
                f"{t['name']}: commission is {share:.0f}% of gross margin ({t['pct']:g}% of revenue, margin {gm:g}%)",
                f"commission <= {MAX_SHARE_OF_MARGIN}% of gross margin",
                f"Lower {t['name']} to {gm * MAX_SHARE_OF_MARGIN / 100:.0f}% of revenue or less."))
    for a, b in zip(clean, clean[1:]):
        if b["pct"] <= a["pct"]:
            findings.append(rc.finding("tiers do not escalate", f"{b['name']} ({b['min']:g}+ conversions) pays {b['pct']:g}%, {a['name']} pays {a['pct']:g}%",
                "higher tier pays a higher rate", f"Set {b['name']} above {a['pct']:g}% or remove the tier."))

    partners = data.get("partners", [])
    if not isinstance(partners, list):
        raise rc.BadInput("'partners' must be a list")
    prow, rev_t, cost_t = [], 0.0, 0.0
    for i, p in enumerate(partners):
        if not isinstance(p, dict):
            raise rc.BadInput(f"partners[{i}] must be an object")
        name = str(p.get("name", f"partner {i+1}"))
        mc = rc.number(p, "monthly_conversions", f"partners[{i}].monthly_conversions", 0, None, True, [])
        if mc is None:
            raise rc.BadInput(f"partners[{i}] ({name}) needs monthly_conversions")
        tc = rc.number(p, "total_conversions", "total_conversions", 0, None, False)
        tc = mc if tc is None else tc
        tier = clean[0]
        for t in clean:
            if tc >= t["min"]:
                tier = t
        if ctype == "recurring":
            act = rc.number(p, "active_customers", "active_customers", 0, None, False)
            act = mc if act is None else act
            payout, rev = act * mrr * tier["pct"] / 100, act * mrr
        else:
            payout, rev = mc * flat, mc * mrr
        rev_t, cost_t = rev_t + rev * 12, cost_t + payout * 12
        prow.append({"name": name, "tier": tier["name"], "monthly_payout": round(payout, 2), "monthly_revenue": round(rev, 2),
                     "revenue_to_payout": round(rev / payout, 2) if payout else None})

    comp = None
    if ctype == "recurring":
        base = mrr * clean[0]["pct"] / 100 * life
        comp = {"lowest_tier_recurring_lifetime_cost": round(base, 2),
                "equivalent_flat_fee": round(base, 2), "note": f"A flat ${base:,.0f} per conversion costs the same as the {clean[0]['name']} rate over {life:g} months"}
    return {
        "verdict": rc.verdict_for(findings, []),
        "read": {"tiers": len(clean), "partners": len(prow), "commission_type": ctype, "avg_ltv": round(ltv, 2)},
        "tiers": rows, "partners": prow,
        "totals": {"annual_partner_revenue": round(rev_t, 2), "annual_partner_payout": round(cost_t, 2)},
        "model_comparison": comp, "findings": findings,
        "next_actions": [f"{f['rule']}: {f['fix']}" for f in findings[:3]], "missing": [],
    }


def format_text(r: dict) -> str:
    rd = r["read"]
    out = [r["verdict"], "", f"{rd['commission_type']} commissions, {rd['tiers']} tiers, {rd['partners']} partners, avg LTV ${rd['avg_ltv']:,.2f}", ""]
    for t in r["tiers"]:
        out.append(f"  {t['tier']:<10} {t['commission_pct']:g}% from {t['min_conversions']:g}+ conv  lifetime ${t['lifetime_commission_per_customer']:,.2f}  "
                   f"{t['commission_share_of_margin_pct']}% of margin  LTV:CAC {t['ltv_cac_ratio']}")
    for p in r["partners"]:
        out.append(f"  partner {p['name']} [{p['tier']}] payout ${p['monthly_payout']:,.0f}/mo on revenue ${p['monthly_revenue']:,.0f}/mo")
    if r["model_comparison"]:
        out += ["", r["model_comparison"]["note"]]
    out.append("")
    return "\n".join(out + rc.render_findings(r))


def main() -> int:
    p = argparse.ArgumentParser(description="Model affiliate commission tiers and partner payouts.", epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input_file", nargs="?", help="JSON file ('-' reads stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    return rc.run(args.input_opt or args.input_file, fmt, analyze, format_text)


if __name__ == "__main__":
    sys.exit(main())
