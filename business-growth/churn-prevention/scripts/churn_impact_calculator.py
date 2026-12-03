#!/usr/bin/env python3
"""
Churn Impact Calculator

Models the annual revenue effect of moving monthly churn to a target and of a
cancel-flow save rate. Every input is required: nothing is assumed for you.

Usage:
    python3 churn_impact_calculator.py --mrr 500000 --churn-rate 4.0 --target-churn 3.0 --save-rate 20
    python3 churn_impact_calculator.py --mrr 500000 --churn-rate 4.0 --target-churn 3.0 --save-rate 20 \
        --involuntary-share 30 --format json

Model (linear, no compounding, MRR held constant; a planning estimate):
    annual MRR at risk         = MRR x churn% x 12
    savings from reduction     = MRR x (churn% - target%) x 12
    savings from save offers   = MRR x target% x save% x 12
      (assumes the save rate is incremental to the churn figure you pass in,
       i.e. that churn is measured before save offers; if your churn already
       reflects saves, set --save-rate 0 to avoid double counting)

Exit codes: 0 no findings, 1 findings to act on, 2 invalid input.
"""

import argparse
import json
import sys

# Internal heuristics, not published benchmarks.
CHURN_CRITICAL = 5.0
CHURN_HIGH = 3.0
SAVE_FLOOR = 10.0
SAVE_TARGET = 20.0
MRR_MAX = 1e12  # guard against overflow; no real business reports more per month


def calculate_impact(mrr, churn, target, save, involuntary_share):
    lost_m = mrr * churn / 100
    reduction_m = mrr * (churn - target) / 100
    saves_m = mrr * target / 100 * save / 100
    scenarios = []
    for d in (0.5, 1.0, 1.5, 2.0):
        new = churn - d
        if new <= 0:
            continue
        scenarios.append({"churn_reduction_pts": d, "new_churn_rate_pct": round(new, 2),
                          "annual_mrr_saved": round(mrr * d / 100 * 12, 2)})
    save_sc = []
    for sr in sorted({min(100.0, save + x) for x in (0, 5, 10, 15)}):
        m = lost_m * sr / 100
        save_sc.append({"save_rate_pct": sr, "monthly_mrr_saved": round(m, 2), "annual_mrr_saved": round(m * 12, 2)})
    retention = (mrr - lost_m + reduction_m + saves_m) / mrr * 100

    findings = []
    if churn > CHURN_CRITICAL:
        findings.append({"severity": "CRITICAL", "rule": "churn_rate",
                         "evidence": f"monthly churn {churn}% (above {CHURN_CRITICAL}%, internal heuristic) = {lost_m:,.0f} MRR lost per month",
                         "fix": "Cancel-flow work will not close this gap. Pull exit reasons for the last 90 days and fix the top one (pricing, ICP or onboarding) first."})
    elif churn > CHURN_HIGH:
        findings.append({"severity": "HIGH", "rule": "churn_rate",
                         "evidence": f"monthly churn {churn}% (above {CHURN_HIGH}%, internal heuristic)",
                         "fix": "Ship a cancel flow with a required one-question exit survey and a reason-specific save offer."})
    if save < SAVE_FLOOR:
        findings.append({"severity": "HIGH", "rule": "save_rate",
                         "evidence": f"save rate {save}% (floor {SAVE_FLOOR:.0f}%, internal heuristic)",
                         "fix": "Rebuild the reason-to-offer mapping: pause for LOW_USAGE, 30-50% discount for PRICE, free onboarding for COMPLEXITY."})
    elif save < SAVE_TARGET:
        findings.append({"severity": "MEDIUM", "rule": "save_rate",
                         "evidence": f"save rate {save}% (target {SAVE_TARGET:.0f}%, internal heuristic)",
                         "fix": "A/B test a stronger offer on the largest exit reason."})
    inv = None
    if involuntary_share is not None:
        inv = round(lost_m * involuntary_share / 100 * 0.30 * 12, 2)
        findings.append({"severity": "INFO", "rule": "involuntary_churn",
                         "evidence": f"you stated {involuntary_share}% of churn is involuntary: {lost_m * involuntary_share / 100:,.0f} MRR/month",
                         "fix": f"Recovering 30% of failed payments (your assumption to change) would save {inv:,.0f}/year; enable the card updater and a 4-retry dunning schedule."})
    actionable = [f for f in findings if f["severity"] != "INFO"]
    return {
        "inputs": {"mrr": mrr, "churn_rate_pct": churn, "target_churn_pct": target, "save_rate_pct": save,
                   "involuntary_share_pct": involuntary_share},
        "current_state": {"monthly_mrr_at_risk": round(lost_m, 2), "annual_mrr_at_risk": round(lost_m * 12, 2),
                          "arr": round(mrr * 12, 2)},
        "projected_impact": {"annual_savings_from_churn_reduction": round(reduction_m * 12, 2),
                             "annual_savings_from_save_offers": round(saves_m * 12, 2),
                             "total_annual_impact": round((reduction_m + saves_m) * 12, 2),
                             "projected_monthly_gross_retention_pct": round(retention, 2),
                             "involuntary_recovery_annual": inv},
        "churn_reduction_scenarios": scenarios, "save_rate_scenarios": save_sc,
        "findings": findings, "actionable_count": len(actionable),
        "next_actions": [f["fix"] for f in actionable[:3]],
        "model_notes": ["Linear model: monthly figures x 12, no compounding, MRR held constant.",
                        "Save offers are treated as incremental to the churn rate supplied.",
                        "Gross retention excludes expansion revenue; it is not NRR.",
                        "Thresholds are internal heuristics, not published benchmarks."],
    }


def format_text(r):
    n = r["actionable_count"]
    L = ["PASS: no findings" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"]
    i, c, p = r["inputs"], r["current_state"], r["projected_impact"]
    L.append(f"MRR {i['mrr']:,.2f} | churn {i['churn_rate_pct']}% -> target {i['target_churn_pct']}% | save rate {i['save_rate_pct']}%")
    L.append(f"\nAt risk: {c['monthly_mrr_at_risk']:,.2f}/month, {c['annual_mrr_at_risk']:,.2f}/year (ARR {c['arr']:,.2f})")
    L.append(f"From churn reduction: {p['annual_savings_from_churn_reduction']:,.2f}/year")
    L.append(f"From save offers:     {p['annual_savings_from_save_offers']:,.2f}/year")
    L.append(f"Total annual impact:  {p['total_annual_impact']:,.2f}/year")
    L.append(f"Projected monthly gross retention: {p['projected_monthly_gross_retention_pct']}%")
    L.append("\nChurn reduction scenarios (points off current churn)")
    for s in r["churn_reduction_scenarios"]:
        L.append(f"  -{s['churn_reduction_pts']} -> {s['new_churn_rate_pct']}%: {s['annual_mrr_saved']:,.2f}/year")
    L.append("Save rate scenarios")
    for s in r["save_rate_scenarios"]:
        L.append(f"  {s['save_rate_pct']:g}%: {s['monthly_mrr_saved']:,.2f}/month, {s['annual_mrr_saved']:,.2f}/year")
    if r["findings"]:
        L.append("\nFindings")
        for f in r["findings"]:
            L.append(f"[{f['severity']}] {f['rule']}: {f['evidence']}\n    Fix: {f['fix']}")
    if r["next_actions"]:
        L.append("\nNext actions")
        for k, a in enumerate(r["next_actions"], 1):
            L.append(f"  {k}. {a}")
    L.append("\nModel notes")
    L += [f"  - {x}" for x in r["model_notes"]]
    return "\n".join(L)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    p = _Parser(description="Revenue impact of churn reduction and save rate. All inputs required. Exit 0 clean, 1 findings, 2 invalid input.")
    p.add_argument("--mrr", type=float, required=True, help="current monthly recurring revenue")
    p.add_argument("--churn-rate", type=float, required=True, help="current monthly churn, percent (4.0 = 4%%)")
    p.add_argument("--target-churn", type=float, required=True, help="target monthly churn, percent; must be below --churn-rate")
    p.add_argument("--save-rate", type=float, required=True, help="cancel-flow save rate, percent (0 if churn already reflects saves)")
    p.add_argument("--involuntary-share", type=float, default=None, help="optional: percent of churn that is failed payments")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()

    def bad(msg):
        print(f"error: {msg}", file=sys.stderr)
        sys.exit(2)

    for name, v in (("--mrr", a.mrr), ("--churn-rate", a.churn_rate), ("--target-churn", a.target_churn),
                    ("--save-rate", a.save_rate)):
        if v != v or v in (float("inf"), float("-inf")):
            bad(f"{name} must be a finite number")
    if a.mrr <= 0:
        bad("--mrr must be positive")
    if a.mrr > MRR_MAX:
        bad(f"--mrr must be at most {MRR_MAX:,.0f}")
    if not 0 < a.churn_rate <= 100:
        bad("--churn-rate must be above 0 and at most 100")
    if not 0 <= a.target_churn < a.churn_rate:
        bad(f"--target-churn must be at least 0 and below --churn-rate ({a.churn_rate})")
    if not 0 <= a.save_rate <= 100:
        bad("--save-rate must be between 0 and 100")
    if a.involuntary_share is not None and not 0 <= a.involuntary_share <= 100:
        bad("--involuntary-share must be between 0 and 100")

    res = calculate_impact(a.mrr, a.churn_rate, a.target_churn, a.save_rate, a.involuntary_share)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else format_text(res))
    sys.exit(1 if res["actionable_count"] else 0)


if __name__ == "__main__":
    main()
