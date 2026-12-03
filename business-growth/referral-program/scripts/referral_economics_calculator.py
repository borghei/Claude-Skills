#!/usr/bin/env python3
"""Referral Economics Calculator - K-factor, reward sizing and ROI from your own numbers.

Reads a JSON file with `business` and `program` sections. Every figure is computed from the
input; fields you leave out are reported as not assessed (no defaults are filled in).
Assumption stated in the output: referral CAC equals the reward paid per converted referral.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 referral_economics_calculator.py program.json
    python3 referral_economics_calculator.py program.json --format json
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refcommon as rc  # noqa: E402

MAX_REWARD_PCT_LTV = 15      # internal heuristic: total reward <= 15% of customer LTV
MAX_REWARD_PCT_FIRST = 30    # internal heuristic: total reward <= 30% of the first payment
K_WEAK = 0.1                 # internal heuristic rating bands for K


def k_rating(k: float) -> str:
    if k >= 1.0:
        return "viral (K >= 1)"
    if k >= 0.7:
        return "strong contribution"
    if k >= 0.3:
        return "moderate contribution"
    if k >= K_WEAK:
        return "weak"
    return "negligible"


def analyze(data: dict) -> dict:
    biz, prog = rc.section(data, "business"), rc.section(data, "program")
    if not biz and not prog:
        raise rc.BadInput("need 'business' and 'program' objects (see assets/sample_program.json)")
    m = []
    ltv = rc.number(biz, "avg_customer_ltv", "business.avg_customer_ltv", 0, None, True, m)
    first = rc.number(biz, "avg_first_payment", "business.avg_first_payment", 0, None, False)
    other_cac = rc.number(biz, "other_channel_cac", "business.other_channel_cac", 0, None, False)
    users = rc.number(biz, "active_users", "business.active_users", 0, None, False)
    mrr = rc.number(biz, "avg_monthly_revenue_per_customer", "business.avg_monthly_revenue_per_customer", 0, None, False)
    r_ref = rc.number(prog, "referrer_reward", "program.referrer_reward", 0, None, True, m)
    r_new = rc.number(prog, "referred_reward", "program.referred_reward", 0, None, False) or 0.0
    inv = rc.number(prog, "avg_invitations_per_user", "program.avg_invitations_per_user", 0, None, True, m)
    conv = rc.number(prog, "invitation_conversion_rate", "program.invitation_conversion_rate (0-1)", 0, 1, True, m)
    pct = rc.number(prog, "active_referrer_pct", "program.active_referrer_pct", 0, 100, False)
    if m:
        raise rc.BadInput("missing required field(s): " + ", ".join(m))

    findings, missing = [], []
    k = inv * conv
    total = r_ref + r_new
    max_reward = ltv * MAX_REWARD_PCT_LTV / 100
    ltv_cac = None if total == 0 else ltv / total
    unit = {"referral_cac": round(total, 2), "cac_basis": "assumed equal to total reward paid per converted referral",
            "ltv_cac_ratio": round(ltv_cac, 1) if ltv_cac else None, "max_total_reward_15pct_ltv": round(max_reward, 2)}

    if total > max_reward:
        findings.append(rc.finding("reward too large vs LTV",
            f"referrer ${r_ref:g} + referred ${r_new:g} = ${total:g} per referral, LTV ${ltv:g}",
            f"total reward <= {MAX_REWARD_PCT_LTV}% of LTV = ${max_reward:.2f}",
            f"Cut the total reward to ${max_reward:.2f} or less (e.g. referrer ${max_reward*0.6:.2f}, referred ${max_reward*0.4:.2f})."))
    if first:
        cap = first * MAX_REWARD_PCT_FIRST / 100
        if total > cap:
            findings.append(rc.finding("reward too large vs first payment",
                f"total reward ${total:g}, first payment ${first:g}", f"total reward <= {MAX_REWARD_PCT_FIRST}% of first payment = ${cap:.2f}",
                f"Lower the total reward to ${cap:.2f} or pay it as credit released after the second payment."))
    else:
        missing.append("business.avg_first_payment (first-payment cap check)")
    if other_cac is not None:
        unit["other_channel_cac"] = other_cac
        if other_cac > 0:
            unit["cac_savings_pct"] = round((other_cac - total) / other_cac * 100, 1)
        if total >= other_cac > 0:
            findings.append(rc.finding("referral costs more than other channels",
                f"referral CAC ${total:g} vs other channels ${other_cac:g}", "referral CAC < other-channel CAC",
                f"Reduce the total reward below ${other_cac:g} or stop the program until it beats paid acquisition."))
    else:
        missing.append("business.other_channel_cac (channel comparison)")
    if k < K_WEAK:
        findings.append(rc.finding("K-factor negligible",
            f"K = {inv:g} invitations x {conv*100:g}% conversion = {k:.3f}", f"K >= {K_WEAK} (internal heuristic band)",
            "Raise invitations per user first (earlier trigger, one-click share); a larger reward alone rarely moves K."))

    proj = None
    if users is not None and mrr is not None and pct is not None:
        referrers = users * pct / 100
        new = referrers * inv * conv
        rev, cost = new * mrr * 12, new * total * 12
        proj = {"active_referrers": round(referrers), "new_customers_per_month": round(new, 1),
                "annual_referral_revenue_first_year_only": round(rev, 2), "annual_reward_cost": round(cost, 2),
                "annual_net": round(rev - cost, 2), "roi_pct": round((rev - cost) / cost * 100, 1) if cost else None,
                "basis": "each monthly cohort billed for 12 months; no churn, margin or ramp modelled"}
        if cost and rev < cost:
            findings.append(rc.finding("program loses money",
                f"annual revenue ${rev:,.0f} < annual reward cost ${cost:,.0f}", "revenue >= reward cost",
                "Lower the reward or raise avg_invitations_per_user / invitation_conversion_rate until revenue exceeds cost."))
    else:
        missing.append("projection (needs business.active_users, avg_monthly_revenue_per_customer, program.active_referrer_pct)")

    single = rc.number(prog, "single_sided_conversion_rate", "program.single_sided_conversion_rate", 0, 1, False)
    cmp_ = None
    if r_new > 0 and single is not None and users is not None and pct is not None:
        sent = users * pct / 100 * inv
        cmp_ = {"double_sided_customers_per_month": round(sent * conv, 1), "single_sided_customers_per_month": round(sent * single, 1),
                "single_sided_cost_per_month": round(sent * single * r_ref, 2), "double_sided_cost_per_month": round(sent * conv * total, 2),
                "basis": "single-sided conversion rate supplied by you"}

    return {
        "verdict": rc.verdict_for(findings, []),
        "read": {"fields_read": sorted(set(list(biz) + list(prog)))},
        "k_factor": {"value": round(k, 3), "rating": k_rating(k), "formula": "invitations per user x invitation conversion"},
        "unit_economics": unit, "projections": proj, "reward_structure": {
            "type": "double_sided" if r_new > 0 else "single_sided", "referrer": r_ref, "referred": r_new, "total": total},
        "double_vs_single": cmp_, "findings": findings,
        "next_actions": [f"{f['rule']}: {f['fix']}" for f in findings[:3]], "missing": missing,
    }


def format_text(r: dict) -> str:
    k, u = r["k_factor"], r["unit_economics"]
    out = [r["verdict"], "", f"K-factor: {k['value']} ({k['rating']}) = {k['formula']}",
           f"Referral CAC: ${u['referral_cac']:,.2f} ({u['cac_basis']})"]
    if u.get("other_channel_cac") is not None and "cac_savings_pct" in u:
        out.append(f"Other-channel CAC: ${u['other_channel_cac']:,.2f}  savings: {u['cac_savings_pct']}%")
    if u["ltv_cac_ratio"]:
        out.append(f"LTV:CAC: {u['ltv_cac_ratio']}:1   max total reward (15% of LTV): ${u['max_total_reward_15pct_ltv']:,.2f}")
    p = r["projections"]
    if p:
        out += ["", f"Projection ({p['basis']}):", f"  referrers {p['active_referrers']:,}, new customers/month {p['new_customers_per_month']}",
                f"  revenue ${p['annual_referral_revenue_first_year_only']:,.0f}  reward cost ${p['annual_reward_cost']:,.0f}  net ${p['annual_net']:,.0f}  ROI {p['roi_pct']}%"]
    c = r["double_vs_single"]
    if c:
        out += ["", f"Double vs single-sided ({c['basis']}): {c['double_sided_customers_per_month']} vs {c['single_sided_customers_per_month']} customers/month; "
                f"cost ${c['double_sided_cost_per_month']:,.0f} vs ${c['single_sided_cost_per_month']:,.0f}"]
    out.append("")
    return "\n".join(out + rc.render_findings(r))


def main() -> int:
    p = argparse.ArgumentParser(description="Model referral program economics from your own numbers.", epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input_file", nargs="?", help="JSON file ('-' reads stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    return rc.run(args.input_opt or args.input_file, fmt, analyze, format_text)


if __name__ == "__main__":
    sys.exit(main())
