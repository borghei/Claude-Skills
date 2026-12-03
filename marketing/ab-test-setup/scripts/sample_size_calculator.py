#!/usr/bin/env python3
"""A/B test sample size calculator (two-proportion z-test).

Usage:
    python3 sample_size_calculator.py --baseline 0.05 --mde 0.10 --daily-traffic 5000
    python3 sample_size_calculator.py --baseline 0.05 --mde 0.10 --format json

Exit codes: 0 plan is feasible (or no traffic given), 1 plan needs attention
(test would run longer than --max-days), 2 unusable arguments.
"""
import argparse
import json
import math
import sys

from abstats import (InputError, OneLineParser, adjusted_alpha, mde_for_sample, sample_per_variant)

MIN_DAYS = 14   # heuristic: cover two full weekly cycles
SOURCE_NOTE = "Sample size: textbook two-proportion z-test formula (normal approximation, unpooled variance under H1)."


def plan(a):
    if not 0 < a.baseline < 1:
        raise InputError("--baseline must be a rate strictly between 0 and 1, got %r" % a.baseline)
    if a.mde <= 0:
        raise InputError("--mde must be a positive relative lift (0.10 = +10%%), got %r" % a.mde)
    if not 0 < a.alpha < 1 or not 0 < a.power < 1:
        raise InputError("--alpha and --power must be strictly between 0 and 1")
    if a.variants < 2:
        raise InputError("--variants must be at least 2 (control + one treatment)")
    if not 0 < a.allocation <= 1:
        raise InputError("--allocation must be in (0, 1]")
    if a.daily_traffic is not None and a.daily_traffic <= 0:
        raise InputError("--daily-traffic must be positive")
    alpha_used = adjusted_alpha(a.alpha, a.variants)
    two_sided = not a.one_sided
    n, p2, za, zb = sample_per_variant(a.baseline, a.mde, alpha_used, a.power, two_sided)
    out = {
        "input": {"baseline": a.baseline, "mde_relative": a.mde, "alpha": a.alpha,
                  "power": a.power, "variants": a.variants, "two_sided": two_sided,
                  "allocation": a.allocation, "daily_traffic": a.daily_traffic},
        "alpha_used": round(alpha_used, 6),
        "alpha_note": ("Bonferroni: alpha / (variants - 1)" if a.variants > 2 else "no correction (2 variants)"),
        "treatment_rate": round(p2, 6),
        "absolute_effect": round(p2 - a.baseline, 6),
        "sample_per_variant": n,
        "total_sample": n * a.variants,
        "source": SOURCE_NOTE,
        "sensitivity_by_mde": [],
        "findings": [],
        "next_actions": [],
    }
    for m in (0.05, 0.10, 0.15, 0.20, 0.30):
        if 0 < a.baseline * (1 + m) < 1:
            s = sample_per_variant(a.baseline, m, alpha_used, a.power, two_sided)[0]
            out["sensitivity_by_mde"].append({"mde_pct": m * 100, "sample_per_variant": s,
                                              "total_sample": s * a.variants})
    if a.daily_traffic:
        eff = a.daily_traffic * a.allocation
        days = math.ceil(n * a.variants / eff)
        rec = max(days, MIN_DAYS)
        out["duration"] = {"effective_daily_visitors": int(eff), "days_needed": days,
                           "recommended_days": rec, "min_days_note": "14-day floor is a heuristic (two weekly cycles)"}
        if rec > a.max_days:
            per_arm_in_window = int(eff * a.max_days / a.variants)
            fit = mde_for_sample(a.baseline, per_arm_in_window, alpha_used, a.power, two_sided)
            fix = ("Detect a %.1f%% relative lift instead of %.1f%% to finish in %d days"
                   % (fit * 100, a.mde * 100, a.max_days)) if fit else \
                  "Raise eligible traffic or pick a higher-baseline metric; no lift below 100%% fits %d days" % a.max_days
            out["findings"].append({
                "rule": "duration over --max-days (%d, internal heuristic)" % a.max_days,
                "input": "baseline=%s mde=%s daily_traffic=%s -> %d days" % (a.baseline, a.mde, a.daily_traffic, rec),
                "fix": fix})
            out["next_actions"].append(fix)
    return out


def render(o):
    i = o["input"]
    L = ["# Sample size plan", "",
         "Read: baseline %.2f%%, MDE +%.1f%% relative (treatment %.2f%%), alpha %s (%s), power %.0f%%, %d variants"
         % (i["baseline"] * 100, i["mde_relative"] * 100, o["treatment_rate"] * 100, o["alpha_used"],
            o["alpha_note"], i["power"] * 100, i["variants"]),
         "", "Per variant: %s visitors" % format(o["sample_per_variant"], ","),
         "Total: %s visitors" % format(o["total_sample"], ",")]
    if "duration" in o:
        d = o["duration"]
        L.append("Duration: %d days needed at %s eligible visitors/day; run %d days (%s)"
                 % (d["days_needed"], format(d["effective_daily_visitors"], ","), d["recommended_days"], d["min_days_note"]))
    else:
        L.append("Duration: not estimated (pass --daily-traffic)")
    L += ["", "| MDE | per variant | total |", "|---|---|---|"]
    for r in o["sensitivity_by_mde"]:
        L.append("| +%.0f%% | %s | %s |" % (r["mde_pct"], format(r["sample_per_variant"], ","), format(r["total_sample"], ",")))
    L += ["", o["source"]]
    if o["findings"]:
        L.append("")
        for f in o["findings"]:
            L.append("- %s: `%s`. Fix: %s" % (f["rule"], f["input"], f["fix"]))
        L += ["", "FIX %d issue(s)" % len(o["findings"])]
    else:
        L += ["", "PASS"]
    return "\n".join(L)


def main():
    p = OneLineParser(description="Sample size and duration for an A/B test on a conversion rate")
    p.add_argument("--baseline", type=float, required=True, help="current conversion rate, e.g. 0.05")
    p.add_argument("--mde", type=float, required=True, help="minimum detectable RELATIVE lift, e.g. 0.10 = +10%%")
    p.add_argument("--alpha", type=float, default=0.05)
    p.add_argument("--power", type=float, default=0.80)
    p.add_argument("--daily-traffic", type=int, help="eligible visitors per day (all arms combined)")
    p.add_argument("--allocation", type=float, default=1.0, help="share of daily traffic put in the test (0-1]")
    p.add_argument("--max-days", type=int, default=56, help="flag plans longer than this (default 56)")
    p.add_argument("--one-sided", action="store_true")
    p.add_argument("--variants", type=int, default=2, help="arms including control")
    p.add_argument("--format", dest="format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", dest="format", action="store_const", const="json", help="alias for --format json")
    try:
        a = p.parse_args()
        o = plan(a)
    except InputError as exc:
        print("BLOCKED: %s" % exc)
        return 2
    print(json.dumps(o, indent=2) if a.format == "json" else render(o))
    return 1 if o["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
