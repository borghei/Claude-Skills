#!/usr/bin/env python3
"""
Conversion Benchmark Calculator

Compare a page's conversion rate with rule-of-thumb bands for its page type,
traffic source and industry. The built-in bands and traffic multipliers are
INTERNAL HEURISTICS (starting points, not a published study): pass your own
band with --average / --good (from your history or a source you trust) and the
tool uses it instead and says so.

The rate is given directly (--current-rate) or derived from --visitors and
--conversions.

Usage:
    python3 scripts/conversion_benchmark_calculator.py --page-type landing-page --traffic paid --current-rate 4.2
    python3 scripts/conversion_benchmark_calculator.py --page-type pricing --traffic organic --visitors 8200 --conversions 230 --format json
    python3 scripts/conversion_benchmark_calculator.py --page-type blog --traffic email --current-rate 2.5 --average 3 --good 5

Exit codes: 0 at or above the average band, 1 below it, 2 unusable input.
"""

import argparse
import json
import sys


# Benchmarks: (below_avg, average, good, excellent)
BENCHMARKS = {
    "homepage": {
        "saas": {"below": 2.0, "average": 3.0, "good": 5.0, "excellent": 7.0},
        "ecommerce": {"below": 1.5, "average": 2.5, "good": 4.0, "excellent": 6.0},
        "fintech": {"below": 1.0, "average": 2.0, "good": 3.5, "excellent": 5.0},
        "healthcare": {"below": 1.5, "average": 2.5, "good": 4.0, "excellent": 6.0},
        "education": {"below": 2.0, "average": 3.0, "good": 5.0, "excellent": 7.0},
    },
    "landing-page": {
        "saas": {"below": 5.0, "average": 8.0, "good": 15.0, "excellent": 20.0},
        "ecommerce": {"below": 3.0, "average": 5.0, "good": 10.0, "excellent": 15.0},
        "fintech": {"below": 3.0, "average": 6.0, "good": 12.0, "excellent": 18.0},
        "healthcare": {"below": 3.0, "average": 5.0, "good": 10.0, "excellent": 15.0},
        "education": {"below": 5.0, "average": 8.0, "good": 15.0, "excellent": 22.0},
    },
    "pricing": {
        "saas": {"below": 3.0, "average": 5.0, "good": 8.0, "excellent": 12.0},
        "ecommerce": {"below": 2.0, "average": 3.5, "good": 6.0, "excellent": 10.0},
        "fintech": {"below": 2.0, "average": 4.0, "good": 7.0, "excellent": 10.0},
        "healthcare": {"below": 2.0, "average": 3.5, "good": 6.0, "excellent": 9.0},
        "education": {"below": 3.0, "average": 5.0, "good": 8.0, "excellent": 12.0},
    },
    "feature": {
        "saas": {"below": 2.0, "average": 3.5, "good": 6.0, "excellent": 8.0},
        "ecommerce": {"below": 1.5, "average": 3.0, "good": 5.0, "excellent": 7.0},
        "fintech": {"below": 1.5, "average": 3.0, "good": 5.0, "excellent": 7.0},
        "healthcare": {"below": 1.5, "average": 2.5, "good": 4.5, "excellent": 6.0},
        "education": {"below": 2.0, "average": 3.5, "good": 5.5, "excellent": 7.5},
    },
    "blog": {
        "saas": {"below": 1.0, "average": 2.0, "good": 3.5, "excellent": 5.0},
        "ecommerce": {"below": 0.5, "average": 1.5, "good": 3.0, "excellent": 4.5},
        "fintech": {"below": 0.5, "average": 1.5, "good": 2.5, "excellent": 4.0},
        "healthcare": {"below": 0.5, "average": 1.5, "good": 3.0, "excellent": 4.5},
        "education": {"below": 1.0, "average": 2.0, "good": 3.5, "excellent": 5.0},
    },
}

TRAFFIC_MULTIPLIERS = {
    "paid": 1.3,      # heuristic
    "organic": 1.0,    # Baseline
    "email": 1.5,      # Email traffic is warm
    "social": 0.7,     # Social traffic is cold/interrupted
    "referral": 1.4,   # Referral traffic is pre-sold
}


def pct_gap(cur, target):
    return round((target - cur) / cur * 100, 1) if cur > 0 else None


def calculate_benchmarks(page_type, traffic, current_rate, industry, average=None, good=None,
                         visitors=None):
    base = BENCHMARKS[page_type][industry]
    mult = TRAFFIC_MULTIPLIERS[traffic]
    if average is not None:
        user_good = good if good is not None else round(average * 1.8, 1)
        bands = {"average": average, "good": user_good}
        source = "user-supplied band" + ("" if good is not None else " (good = 1.8 x average, heuristic)")
        mult = 1.0
    else:
        bands = {"average": round(base["average"] * mult, 1), "good": round(base["good"] * mult, 1)}
        source = "internal heuristic band (page type x industry x traffic multiplier); not a published benchmark"
    if current_rate >= bands["good"]:
        level = "AT OR ABOVE GOOD"
    elif current_rate >= bands["average"]:
        level = "AVERAGE"
    else:
        level = "BELOW AVERAGE"
    below = current_rate < bands["average"]
    targets = []
    for name in ("average", "good"):
        if current_rate < bands[name]:
            targets.append({"target": name, "target_rate_pct": bands[name],
                            "relative_lift_needed_pct": pct_gap(current_rate, bands[name])})
    per_1k = {"current": round(current_rate * 10, 1)}
    for t in targets:
        per_1k["at_" + t["target"]] = round(t["target_rate_pct"] * 10, 1)
    extra = None
    if visitors:
        extra = {"visitors": visitors, "extra_conversions_to_average":
                 round(max(bands["average"] - current_rate, 0) / 100 * visitors, 1)}
    fixes = []
    if below:
        fixes.append(f"Current {current_rate}% is under the {bands['average']}% average band: run "
                     "page_cro_scorer.py on the page and fix the top failed checks first.")
        if traffic == "paid":
            fixes.append("Paid traffic: put the ad's exact promise in the headline and remove site navigation.")
        if traffic == "social":
            fixes.append("Social traffic: open with a pain-point hook; visitors were interrupted, not searching.")
        if page_type == "pricing":
            fixes.append("Pricing page: highlight one recommended plan and add a 'Which plan is right for me?' FAQ.")
    else:
        fixes.append("At or above the band: change one element per A/B test instead of redesigning.")
    return {
        "inputs": {"page_type": page_type, "traffic_source": traffic, "industry": industry,
                   "current_rate_pct": current_rate},
        "band_source": source,
        "traffic_multiplier": mult,
        "bands_pct": bands,
        "assessment": level,
        "improvement_targets": targets,
        "conversions_per_1000_visitors": per_1k,
        "volume_impact": extra,
        "findings": ([{"rule": f"rate must reach the {bands['average']}% average band ({source})",
                       "quote": f"current rate {current_rate}%", "fix": fixes[0]}] if below else []),
        "next_actions": fixes[:3],
        "pass": not below,
    }


def format_text(r):
    i = r["inputs"]
    L = [f"Page type {i['page_type']} | traffic {i['traffic_source']} | industry {i['industry']} | "
         f"current rate {i['current_rate_pct']}%",
         f"Band source: {r['band_source']}",
         f"Average band {r['bands_pct']['average']}%, good band {r['bands_pct']['good']}%",
         f"Assessment: {r['assessment']}"]
    for t in r["improvement_targets"]:
        lift = "n/a (rate is 0)" if t["relative_lift_needed_pct"] is None else f"+{t['relative_lift_needed_pct']}% relative"
        L.append(f"  to reach {t['target']}: {t['target_rate_pct']}% ({lift})")
    p = r["conversions_per_1000_visitors"]
    L.append("Conversions per 1,000 visitors: " + ", ".join(f"{k} {v}" for k, v in p.items()))
    if r["volume_impact"]:
        v = r["volume_impact"]
        L.append(f"On {v['visitors']} visitors: {v['extra_conversions_to_average']} extra conversions to reach average")
    for n, a in enumerate(r["next_actions"], 1):
        L.append(f"  {n}. {a}")
    L.append("PASS" if r["pass"] else "FIX 1 issue: conversion rate below the average band")
    return "\n".join(L)


def _one_line_error(message):
    print("Error: " + message.splitlines()[0], file=sys.stderr)
    sys.exit(2)


def main():
    p = argparse.ArgumentParser(description="Compare a conversion rate with rule-of-thumb bands.")
    p.error = _one_line_error
    p.add_argument("--page-type", required=True, choices=list(BENCHMARKS))
    p.add_argument("--traffic", required=True, choices=list(TRAFFIC_MULTIPLIERS))
    p.add_argument("--current-rate", type=float, help="current conversion rate, percent")
    p.add_argument("--visitors", type=int, help="visitors in the period (with --conversions)")
    p.add_argument("--conversions", type=int, help="conversions in the period (with --visitors)")
    p.add_argument("--industry", default="saas", choices=["saas", "ecommerce", "fintech", "healthcare", "education"])
    p.add_argument("--average", type=float, help="your own average-band rate, percent (overrides built-in bands)")
    p.add_argument("--good", type=float, help="your own good-band rate, percent")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()

    def die(m):
        print(f"Error: {m}", file=sys.stderr)
        return 2
    rate = a.current_rate
    if a.visitors is not None or a.conversions is not None:
        if not a.visitors or a.conversions is None or a.visitors <= 0 or a.conversions < 0 or a.conversions > a.visitors:
            return die("--visitors must be > 0 and --conversions between 0 and visitors")
        derived = round(a.conversions / a.visitors * 100, 2)
        if rate is not None and abs(rate - derived) > 0.05:
            return die(f"--current-rate {rate} disagrees with {a.conversions}/{a.visitors} = {derived}%")
        rate = derived
    if rate is None:
        return die("give --current-rate or --visitors with --conversions")
    if not 0 <= rate <= 100:
        return die(f"conversion rate must be between 0 and 100, got {rate}")
    for name, v in (("--average", a.average), ("--good", a.good)):
        if v is not None and not 0 < v <= 100:
            return die(f"{name} must be between 0 and 100")
    if a.good is not None and a.average is None:
        return die("--good needs --average")
    if a.average is not None and a.good is not None and a.good <= a.average:
        return die("--good must be above --average")
    r = calculate_benchmarks(a.page_type, a.traffic, rate, a.industry, a.average, a.good, a.visitors)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    return 0 if r["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
