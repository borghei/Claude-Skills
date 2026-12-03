#!/usr/bin/env python3
"""Popup A/B Test Calculator - two-proportion z-test for popup experiments.

Input: JSON {"name": ..., "control": {"impressions": N, "conversions": N},
"variant": {...}} or {"tests": [ ... ]}. Optional "bounce_rate_pct" on each arm.

Usage:
    python popup_ab_test_calculator.py test.json
    python popup_ab_test_calculator.py test.json --format json

Exit codes: 0 conclusive (ship variant / keep control), 1 inconclusive or needs
investigation, 2 unusable input.
"""

import argparse
import json
import math
import sys

ALPHA_Z = 1.959964   # two-sided 95%
POWER_Z = 0.841621   # 80% power
MIN_PER_ARM = 1000   # heuristic floor, not a statistical law
BOUNCE_PP = 5.0      # heuristic


class InputError(Exception):
    pass


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def required_n(p1: float, p2: float):
    """Per-arm n to detect p1 vs p2 at 95% confidence, 80% power. None if p1 == p2."""
    if p1 == p2:
        return None
    pbar = (p1 + p2) / 2
    num = (ALPHA_Z * math.sqrt(2 * pbar * (1 - pbar)) +
           POWER_Z * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2
    return math.ceil(num / (p1 - p2) ** 2)


def arm(test: dict, key: str, label: str) -> tuple:
    a = test.get(key)
    if not isinstance(a, dict):
        raise InputError(f"{label}: missing '{key}' object")
    out = []
    for field in ("impressions", "conversions"):
        v = a.get(field)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise InputError(f"{label}: {key}.{field} missing or not a number")
        if v < 0 or v != int(v):
            raise InputError(f"{label}: {key}.{field} must be a non-negative integer, got {v}")
        out.append(int(v))
    n, c = out
    if n == 0:
        raise InputError(f"{label}: {key}.impressions is 0, nothing to test")
    if c > n:
        raise InputError(f"{label}: {key}.conversions ({c}) exceeds impressions ({n})")
    return n, c, a.get("bounce_rate_pct")


def analyze(test: dict, idx: int) -> dict:
    name = str(test.get("name", f"test_{idx + 1}"))
    label = f"test '{name}'"
    n1, c1, b1 = arm(test, "control", label)
    n2, c2, b2 = arm(test, "variant", label)
    p1, p2 = c1 / n1, c2 / n2
    pool = (c1 + c2) / (n1 + n2)
    se = math.sqrt(pool * (1 - pool) * (1 / n1 + 1 / n2))
    z = (p2 - p1) / se if se > 0 else 0.0
    p = 2 * (1 - normal_cdf(abs(z)))
    abs_lift = (p2 - p1) * 100
    rel_lift = ((p2 - p1) / p1 * 100) if p1 > 0 else None
    significant = p < 0.05
    enough = n1 >= MIN_PER_ARM and n2 >= MIN_PER_ARM
    need = required_n(p1, p2)

    if significant and enough and p2 > p1:
        rec = "Ship Variant"
        reason = f"variant {p2*100:.2f}% vs control {p1*100:.2f}% (p={p:.4f}, 95% two-sided)"
        fix = "Roll the variant out to 100% and keep the control config archived."
    elif significant and enough and p2 < p1:
        rec = "Keep Control"
        reason = f"control {p1*100:.2f}% beats variant {p2*100:.2f}% (p={p:.4f})"
        fix = "Stop the variant; log the losing hypothesis."
    elif not enough:
        rec = "Continue Testing"
        reason = (f"control has {n1:,} and variant {n2:,} impressions; floor is {MIN_PER_ARM:,} per arm (heuristic)")
        fix = f"Keep running until both arms reach {max(MIN_PER_ARM, need or 0):,} impressions."
    else:
        rec = "Continue Testing"
        if need is None:
            reason = f"identical rates ({p1*100:.2f}%), p={p:.4f}; no effect to size"
            fix = "Stop: no difference observed. Test a bolder change, not more traffic on this one."
        else:
            more = max(need - min(n1, n2), 0)
            reason = f"p={p:.4f} is above 0.05; to confirm the observed {abs_lift:+.2f}pp lift needs ~{need:,} impressions per arm (95% confidence, 80% power)"
            fix = (f"Collect ~{more:,} more impressions per arm, then re-run this command." if more
                   else "Sample already meets the observed-effect size; the effect is likely smaller than observed. Stop or test a bolder change.")

    warning = None
    if b1 is not None and b2 is not None:
        for v, nm in ((b1, "control"), (b2, "variant")):
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise InputError(f"{label}: {nm}.bounce_rate_pct must be a number")
        diff = b2 - b1
        if diff > BOUNCE_PP:
            warning = (f"variant bounce rate {b2}% vs control {b1}% (+{diff:.1f}pp, threshold {BOUNCE_PP}pp, heuristic)")
            if rec == "Ship Variant":
                rec = "Investigate Further"
                fix = "Segment bounce by device and trigger before shipping; try a later trigger or slide-in format."

    return {
        "test_name": name,
        "control": {"impressions": n1, "conversions": c1, "conversion_rate_pct": round(p1 * 100, 3)},
        "variant": {"impressions": n2, "conversions": c2, "conversion_rate_pct": round(p2 * 100, 3)},
        "analysis": {
            "absolute_lift_pp": round(abs_lift, 3),
            "relative_lift_pct": None if rel_lift is None else round(rel_lift, 2),
            "z_score": round(z, 4), "p_value": round(p, 6),
            "significant_at_95": significant,
            "min_per_arm_floor_met": enough,
            "required_per_arm_for_observed_effect": need,
        },
        "recommendation": rec,
        "reason": reason,
        "fix": fix,
        "bounce_warning": warning,
    }


def analyze_tests(data) -> dict:
    if not isinstance(data, dict):
        raise InputError("expected a JSON object")
    tests = data["tests"] if "tests" in data else [data]
    if not isinstance(tests, list) or not tests:
        raise InputError('"tests" must be a non-empty list')
    res = []
    for i, t in enumerate(tests):
        if not isinstance(t, dict):
            raise InputError(f"tests[{i}] must be an object")
        res.append(analyze(t, i))
    open_ = [r for r in res if r["recommendation"] not in ("Ship Variant", "Keep Control")]
    verdict = ("DONE: all tests conclusive" if not open_ else
               f"FIX {len(open_)} of {len(res)} tests not ready to ship: " + "; ".join(
                   f"{r['test_name']} -> {r['recommendation']}" for r in open_))
    return {"read": {"tests": len(res)}, "verdict": verdict, "test_results": res,
            "next_actions": [f"{r['test_name']}: {r['fix']}" for r in open_][:3]}


def format_text(r: dict) -> str:
    L = [f"A/B analysis: read {r['read']['tests']} test(s)"]
    for t in r["test_results"]:
        c, v, a = t["control"], t["variant"], t["analysis"]
        rel = "n/a (control rate 0)" if a["relative_lift_pct"] is None else f"{a['relative_lift_pct']:+.2f}%"
        L += ["", f"Test: {t['test_name']}",
              f"  control: {c['conversions']:,}/{c['impressions']:,} = {c['conversion_rate_pct']:.3f}%",
              f"  variant: {v['conversions']:,}/{v['impressions']:,} = {v['conversion_rate_pct']:.3f}%",
              f"  lift: {a['absolute_lift_pp']:+.3f}pp absolute, {rel} relative; z={a['z_score']}, p={a['p_value']:.6f}",
              f"  decision: {t['recommendation']} - {t['reason']}",
              f"  fix: {t['fix']}"]
        if t["bounce_warning"]:
            L.append(f"  warning: {t['bounce_warning']}")
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description="Two-proportion z-test for popup A/B tests (JSON input).")
    ap.add_argument("input_file", nargs="?", help="JSON file with control/variant impressions and conversions")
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
        result = analyze_tests(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, indent=2) if (a.format == "json" or a.as_json) else format_text(result))
    sys.exit(0 if not result["next_actions"] else 1)


if __name__ == "__main__":
    main()
