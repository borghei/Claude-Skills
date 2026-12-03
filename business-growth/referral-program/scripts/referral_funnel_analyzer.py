#!/usr/bin/env python3
"""Referral Funnel Analyzer - check each stage of the referral loop against reference thresholds.

Reads a JSON file of funnel percentages, flags stages below the "good" threshold, and
quotes the value, the threshold and a concrete fix for each. Stages missing from the input
are reported as not assessed, never scored as zero.

Exit codes: 0 no stage below threshold, 1 findings, 2 unusable input.

Usage:
    python3 referral_funnel_analyzer.py funnel.json
    python3 referral_funnel_analyzer.py funnel.json --format json
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import refcommon as rc  # noqa: E402

# Internal heuristics for consumer/prosumer SaaS referral loops. They are rules of thumb, not
# published benchmarks: replace them with your own historical data once you have it.
STAGES = {
    "awareness": (40, 25, "Program awareness (% of active users who know it exists)"),
    "active_referrers": (15, 5, "Active referrers (% of aware users who send referrals)"),
    "share_rate": (40, 20, "Share rate (% of prompted users who share)"),
    "referred_conversion": (25, 15, "Referred conversion (% of referrals that convert)"),
    "reward_redemption": (90, 70, "Reward redemption (% redeemed within 30 days)"),
}

FIXES = {
    "awareness": "Add a persistent referral widget to the dashboard and a referral link in the post-activation email (3-5 days after activation).",
    "active_referrers": "Show the reward inside the prompt and move the trigger to a high-satisfaction moment (after a milestone or a 9-10 NPS answer); go double-sided if single-sided.",
    "share_rate": "Add a one-click copy-link button and a pre-filled first-person share message; use the native share sheet on mobile.",
    "referred_conversion": "Put the referrer's name and the incentive above the fold on the referral landing page and pre-fill the email field.",
    "reward_redemption": "Auto-apply the credit the moment the referral converts and email a reminder after 7 days for anything unredeemed.",
}


def analyze(data: dict) -> dict:
    stages = rc.section(data, "stages")
    if not stages:
        raise rc.BadInput("'stages' object is missing or empty; expected keys: " + ", ".join(STAGES))
    unknown = [k for k in stages if k not in STAGES]
    if unknown and not any(k in STAGES for k in stages):
        raise rc.BadInput("no recognised stage keys (" + ", ".join(unknown) + "); expected: " + ", ".join(STAGES))
    missing, rows, ranked = [], [], []
    for key, (target, good, label) in STAGES.items():
        v = rc.number(stages, key, key, 0, 100, True, missing)
        if v is None:
            continue
        rating = "at or above target" if v >= target else "good" if v >= good else "below good"
        rows.append({"stage": key, "label": label, "value_pct": v, "good_pct": good, "target_pct": target,
                     "gap_to_target_pp": round(target - v, 1), "rating": rating})
        if v < good:
            ranked.append((v / good, rc.finding(
                f"{key} below threshold", f"{key} = {v:g}%",
                f">= {good}% (target {target}%)", FIXES[key])))
    findings = [f for _, f in sorted(ranked, key=lambda t: t[0])]
    weakest = min(rows, key=lambda r: r["value_pct"] / r["target_pct"])["stage"] if rows else None

    # Impact estimate: only when every input is supplied; no defaults.
    impact = None
    active = rc.number(data, "active_users", "active_users", 0)
    inv = rc.number(data, "avg_invitations_per_referrer", "avg_invitations_per_referrer", 0)
    need = ["awareness", "active_referrers", "referred_conversion"]
    if active and inv is not None and all(k in stages for k in need) and weakest in need:
        def monthly(s):
            return active * s["awareness"] / 100 * s["active_referrers"] / 100 * inv * s["referred_conversion"] / 100
        fixed = {k: float(stages[k]) for k in need}
        fixed[weakest] = float(STAGES[weakest][0])
        cur, new = monthly({k: float(stages[k]) for k in need}), monthly(fixed)
        impact = {"weakest_stage": weakest, "current_monthly_referred_customers": round(cur),
                  "projected_after_fix": round(new), "incremental": round(new - cur),
                  "basis": "active_users x awareness x active_referrers x invitations x conversion (model, not a forecast)"}
    else:
        missing.append("impact estimate (needs active_users, avg_invitations_per_referrer, awareness, "
                       "active_referrers, referred_conversion, and a weakest stage inside that chain)")

    return {
        "verdict": rc.verdict_for(findings, []),
        "read": {"stages_read": len(rows), "stages_expected": len(STAGES), "unrecognised_keys": unknown},
        "weakest_stage": weakest,
        "stages": rows,
        "findings": findings,
        "next_actions": [f"Fix {f['input'].split(' =')[0]}: {f['fix']}" for f in findings[:3]],
        "impact_estimate": impact,
        "missing": missing,
    }


def format_text(r: dict) -> str:
    out = [r["verdict"], "",
           f"Read {r['read']['stages_read']} of {r['read']['stages_expected']} stages; weakest: {r['weakest_stage']}", ""]
    for s in r["stages"]:
        out.append(f"  {s['stage']:<20} {s['value_pct']:>5g}%  good>={s['good_pct']}%  target {s['target_pct']}%  {s['rating']}")
    out.append("")
    out += rc.render_findings(r)
    if r["impact_estimate"]:
        i = r["impact_estimate"]
        out += ["", f"IMPACT ESTIMATE if {i['weakest_stage']} reaches target (model, not a forecast):",
                f"  referred customers/month: {i['current_monthly_referred_customers']:,} -> {i['projected_after_fix']:,} (+{i['incremental']:,})"]
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Check the referral loop stages against reference thresholds.", epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input_file", nargs="?", help="JSON file ('-' reads stdin)")
    p.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    return rc.run(args.input_opt or args.input_file, fmt, analyze, format_text)


if __name__ == "__main__":
    sys.exit(main())
