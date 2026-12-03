#!/usr/bin/env python3
"""A/B test sample size calculator (two-proportion z-test, normal approximation).

Reads --baseline and --mde (and optionally --daily-traffic), computes the visitors
needed per variant and the run time, and reports findings with a concrete fix.

Exit codes: 0 plan is feasible, 1 findings to act on, 2 unusable input.

Usage:
    python3 scripts/sample_size_calculator.py --baseline 0.05 --mde 0.10 --daily-traffic 5000
    python3 scripts/sample_size_calculator.py --baseline 0.05 --mde 0.10 --format json
"""
import argparse
import json
import math
import sys
from statistics import NormalDist

MIN_DAYS = 14  # heuristic: cover at least two full weekly cycles
MAX_DAYS = 42  # heuristic: beyond six weeks, contamination and seasonality risk grows
ND = NormalDist()


class InputError(Exception):
    pass


def sample_size(baseline, mde, alpha=0.05, power=0.80, two_tailed=True):
    """Visitors per variant for a relative lift `mde` over `baseline`."""
    p1 = baseline
    p2 = baseline * (1 + mde)
    if p2 >= 1:
        raise InputError(f"baseline {baseline} with relative lift {mde} gives a rate of {p2:.3f} >= 1; lower --mde")
    z_a = ND.inv_cdf(1 - (alpha / 2 if two_tailed else alpha))
    z_b = ND.inv_cdf(power)
    p_bar = (p1 + p2) / 2
    num = (z_a * math.sqrt(2 * p_bar * (1 - p_bar)) + z_b * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p2 - p1) ** 2)


def duration(n_per_variant, variants, daily):
    total = n_per_variant * variants
    raw = math.ceil(total / daily)
    return {"total_sample_needed": total, "raw_days": raw, "recommended_days": max(raw, MIN_DAYS),
            "minimum_days": MIN_DAYS, "maximum_recommended_days": MAX_DAYS, "feasible": raw <= MAX_DAYS}


def feasible_mde(a, mde):
    """Smallest relative lift (>= mde) that fits MAX_DAYS, searched by bisection; None if none."""
    budget = MAX_DAYS * a.daily_traffic
    hi = min(10.0, (1 - 1e-6) / a.baseline - 1)

    def fits(m):
        return sample_size(a.baseline, m, a.adj_alpha, a.power, a.two_tailed) * a.variants <= budget
    if hi <= mde or not fits(hi):
        return None
    lo = mde
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if fits(mid) else (mid, hi)
    return math.ceil(hi * 100) / 100


def build(a):
    n = sample_size(a.baseline, a.mde, a.adj_alpha, a.power, a.two_tailed)
    res = {"baseline_rate": a.baseline, "mde_relative": a.mde, "mde_absolute": round(a.baseline * a.mde, 6),
           "target_rate": round(a.baseline * (1 + a.mde), 6), "alpha": a.alpha,
           "adjusted_alpha": round(a.adj_alpha, 6), "power": a.power, "variants": a.variants,
           "two_tailed": a.two_tailed, "sample_per_variant": n, "total_sample": n * a.variants}
    findings = []
    dur = None
    if a.daily_traffic > 0:
        dur = duration(n, a.variants, a.daily_traffic)
        if not dur["feasible"]:
            m = feasible_mde(a, a.mde)
            if m:
                n2 = sample_size(a.baseline, m, a.adj_alpha, a.power, a.two_tailed)
                d2 = duration(n2, a.variants, a.daily_traffic)["recommended_days"]
                fix = f"Rerun with --mde {m} ({n2:,}/variant, about {d2} days), or test a bolder change."
            else:
                fix = f"Raise eligible traffic or use a different method; no lift up to 10x fits {MAX_DAYS} days."
            findings.append({"rule": "duration",
                             "input": f"--daily-traffic {a.daily_traffic} --baseline {a.baseline} --mde {a.mde}",
                             "message": f"needs {dur['raw_days']} days; limit is {MAX_DAYS} days (heuristic: contamination and seasonality risk)",
                             "fix": fix})
    if a.power < 0.80:
        findings.append({"rule": "power", "input": f"--power {a.power}",
                         "message": "below the 0.80 convention, so real effects are missed more than 1 time in 5",
                         "fix": "Use --power 0.8 or higher."})
    return res, dur, findings


def render(a, res, dur, findings):
    L = [f"Sample size: baseline {res['baseline_rate']:.2%} -> {res['target_rate']:.2%} "
         f"({res['mde_relative']:.0%} relative lift, {res['mde_absolute']:.4f} absolute)",
         f"  alpha {res['alpha']} ({'two' if a.two_tailed else 'one'}-tailed"
         + (f", Bonferroni-adjusted to {res['adjusted_alpha']} for {a.variants} variants" if a.variants > 2 else "")
         + f"), power {res['power']}, variants {a.variants}",
         f"  PER VARIANT: {res['sample_per_variant']:,} visitors   TOTAL: {res['total_sample']:,}"]
    if dur:
        L.append(f"  Duration at {a.daily_traffic:,}/day: {dur['raw_days']} days needed, run at least {dur['recommended_days']} "
                 f"(min {MIN_DAYS} / max {MAX_DAYS} are heuristics)")
    else:
        L.append("  Duration: not estimated (pass --daily-traffic)")
    if a.table:
        L += ["", "Reference grid, visitors per variant (relative lift across, baseline down):"]
        mdes = [0.05, 0.10, 0.20, 0.50]
        L.append("  baseline " + "".join(f"{m:>11.0%}" for m in mdes))
        for b in [0.01, 0.02, 0.05, 0.10, 0.20]:
            L.append(f"  {b:>8.0%} " + "".join(
                f"{sample_size(b, m, a.adj_alpha, a.power, a.two_tailed):>11,}" for m in mdes))
    for f in findings:
        L += ["", f"FINDING [{f['rule']}] {f['input']}: {f['message']}", f"  Fix: {f['fix']}"]
    L.append("")
    L.append(f"FIX {len(findings)} issue(s)" if findings else "PASS: plan is feasible")
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description="Required visitors per variant and run time for an A/B test.",
                                epilog="Exit codes: 0 feasible, 1 findings, 2 unusable input.")
    p.add_argument("--baseline", "-b", type=float, required=True, help="baseline conversion rate, 0-1 exclusive (0.05 = 5%%)")
    p.add_argument("--mde", "-m", type=float, required=True, help="minimum detectable effect, relative lift (0.10 = +10%%)")
    p.add_argument("--alpha", "-a", type=float, default=0.05, help="significance level (default 0.05)")
    p.add_argument("--power", "-p", type=float, default=0.80, help="statistical power (default 0.80)")
    p.add_argument("--variants", "-v", type=int, default=2, help="variants including control (default 2)")
    p.add_argument("--daily-traffic", "-d", type=int, default=0, help="daily eligible visitors, enables duration check")
    p.add_argument("--one-tailed", action="store_true", help="one-tailed test (default two-tailed)")
    p.add_argument("--table", action="store_true", help="also print a reference grid")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    fmt = "json" if a.json else a.format
    try:
        if not 0 < a.baseline < 1:
            raise InputError(f"--baseline must be between 0 and 1 exclusive, got {a.baseline}")
        if a.mde <= 0:
            raise InputError(f"--mde must be positive, got {a.mde}")
        if not 0 < a.alpha < 1 or not 0 < a.power < 1:
            raise InputError("--alpha and --power must be between 0 and 1 exclusive")
        if a.variants < 2:
            raise InputError("--variants must be at least 2 (control plus one variant)")
        if a.daily_traffic < 0:
            raise InputError("--daily-traffic must not be negative")
        a.two_tailed = not a.one_tailed
        a.adj_alpha = a.alpha / (a.variants - 1) if a.variants > 2 else a.alpha
        res, dur, findings = build(a)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if fmt == "json":
        out = {"verdict": "FIX" if findings else "PASS", "inputs_read": res, "duration": dur, "findings": findings,
               "next_actions": [f["fix"] for f in findings][:3]}
        print(json.dumps(out, indent=2))
    else:
        print(render(a, res, dur, findings))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
