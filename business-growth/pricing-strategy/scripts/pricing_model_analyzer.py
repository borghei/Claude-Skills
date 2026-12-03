#!/usr/bin/env python3
"""Pricing Model Analyzer - check a SaaS pricing model's structure.

Reads a JSON description of the value metric, tiers and (optionally) health signals
and reports concrete findings. There is no overall score: a composite could not
separate a sound model from a poor one. Optional fields that are absent are reported
as "not provided", never assumed.

Usage:
    python3 pricing_model_analyzer.py pricing.json
    python3 pricing_model_analyzer.py pricing.json --format json

Input (JSON):
    value_metric        required: per_seat | per_usage | per_feature | flat_fee | per_outcome | hybrid
    tiers               required non-empty list of {name, price_monthly (number or null = contact sales),
                        features [str], is_recommended (bool, optional)}
    scales_with_customer_value, metric_easy_to_understand, metric_gameable,
    single_power_user_common, usage_varies_10x   optional booleans
    signals             optional {trial_to_paid_pct, monthly_churn_pct, years_since_price_change,
                        annual_plan_adoption_pct}

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import re
import sys

from pricing_io import InputError, finding, is_num, load_json_object, render_findings

VALID_METRICS = ["per_seat", "per_usage", "per_feature", "flat_fee", "per_outcome", "hybrid"]
ENTERPRISE = ["sso", "scim", "audit_log", "sla", "dedicated_support", "custom_integration", "api_access", "advanced_security"]
MIN_JUMP, MAX_JUMP = 1.5, 5.0  # heuristics from this skill's tier guidance


def norm(s):
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


def opt_bool(data, key):
    if key not in data:
        return None
    if not isinstance(data[key], bool):
        raise InputError(f"{key} must be true or false, got {data[key]!r}")
    return data[key]


def analyze(data):
    metric = data.get("value_metric")
    tiers = data.get("tiers")
    if not isinstance(metric, str) or not metric.strip():
        raise InputError("missing required field value_metric")
    if not isinstance(tiers, list) or not tiers:
        raise InputError("missing required field tiers (a non-empty list)")
    clean = []
    for i, t in enumerate(tiers, 1):
        if not isinstance(t, dict) or not isinstance(t.get("name"), str) or not t["name"].strip():
            raise InputError(f"tiers[{i}] needs a name")
        pm = t.get("price_monthly")
        if pm is not None and (not is_num(pm) or pm < 0):
            raise InputError(f"tiers[{i}].price_monthly must be a number >= 0 or null, got {pm!r}")
        feats = t.get("features", [])
        if not isinstance(feats, list) or not all(isinstance(f, str) for f in feats):
            raise InputError(f"tiers[{i}].features must be a list of strings")
        clean.append({"name": t["name"], "price": pm, "features": feats, "rec": bool(t.get("is_recommended", False))})

    flags = {k: opt_bool(data, k) for k in ("scales_with_customer_value", "metric_easy_to_understand", "metric_gameable",
                                             "single_power_user_common", "usage_varies_10x")}
    sig = data.get("signals", {})
    if not isinstance(sig, dict):
        raise InputError("signals must be an object")
    for k in ("trial_to_paid_pct", "monthly_churn_pct", "annual_plan_adoption_pct"):
        if k in sig and not (is_num(sig[k]) and 0 <= sig[k] <= 100):
            raise InputError(f"signals.{k} must be a number 0-100, got {sig[k]!r}")
    if "years_since_price_change" in sig and not (is_num(sig["years_since_price_change"]) and sig["years_since_price_change"] >= 0):
        raise InputError("signals.years_since_price_change must be a number >= 0")

    F, not_provided = [], []
    # value metric
    if metric not in VALID_METRICS:
        F.append(finding("unknown-value-metric", f"value_metric: {metric!r}", f"one of {', '.join(VALID_METRICS)}",
                         "Pick the closest standard metric (e.g. per_seat if price scales with users)."))
    if flags["scales_with_customer_value"] is False:
        F.append(finding("metric-not-scaling", "scales_with_customer_value: false",
                         "price should rise as customer value rises",
                         "Choose a metric tied to the outcome customers care about (usage, volume, outcomes) or add a usage band."))
    elif flags["scales_with_customer_value"] is None:
        not_provided.append("scales_with_customer_value")
    if flags["metric_easy_to_understand"] is False:
        F.append(finding("metric-hard-to-understand", "metric_easy_to_understand: false",
                         "a buyer should predict their bill from the pricing page",
                         "Add a calculator or reduce the metric to one unit shown on the pricing page."))
    if flags["metric_gameable"]:
        F.append(finding("metric-gameable", "metric_gameable: true", "customers must not cut cost without cutting value",
                         "Add a fair-use clause or switch to a metric that is harder to share or suppress."))
    if metric == "per_seat" and flags["single_power_user_common"]:
        F.append(finding("seat-single-power-user", "per_seat with single_power_user_common: true",
                         "seats should track value", "Move to per_usage or hybrid (base seats plus usage)."))
    if metric == "flat_fee" and flags["usage_varies_10x"]:
        F.append(finding("flat-fee-usage-spread", "flat_fee with usage_varies_10x: true",
                         "heavy users should not be subsidised", "Add usage tiers or a hybrid model with an included allowance."))

    # tiers
    n = len(clean)
    if n == 1:
        F.append(finding("single-tier", "1 tier defined", "2-4 tiers give an upgrade path",
                         "Add a higher tier with the features large customers need, so there is an upsell path."))
    elif n == 2:
        F.append(finding("two-tiers", "2 tiers defined", "3 tiers allow a recommended middle option",
                         "Consider adding a third tier above the second as an anchor."))
    elif n > 4:
        F.append(finding("too-many-tiers", f"{n} tiers: {', '.join(t['name'] for t in clean)}",
                         "3-4 tiers ", "Merge adjacent tiers whose feature sets differ by one or two items."))
    for i, t in enumerate(clean):
        if not t["features"]:
            F.append(finding("tier-without-features", f"tier {t['name']!r} lists no features", "each tier needs a differentiator",
                             f"List what {t['name']} includes that the previous tier lacks."))
        if i == 0:
            continue
        prev = clean[i - 1]
        if prev["price"] and t["price"] is not None:
            m = t["price"] / prev["price"]
            if t["price"] <= prev["price"]:
                F.append(finding("price-not-increasing", f"{t['name']} ${t['price']:g} <= {prev['name']} ${prev['price']:g}",
                                 "each tier costs more than the one below", f"Set {t['name']} above ${prev['price']:g}."))
            elif m < MIN_JUMP:
                F.append(finding("small-price-jump", f"{t['name']} ${t['price']:g} is {m:.1f}x {prev['name']} ${prev['price']:g}",
                                 f"jump of at least {MIN_JUMP}x (2-3x typical)",
                                 f"Raise {t['name']} to about ${prev['price'] * 2:,.0f} or move more features into it."))
            elif m > MAX_JUMP:
                F.append(finding("large-price-jump", f"{t['name']} ${t['price']:g} is {m:.1f}x {prev['name']} ${prev['price']:g}",
                                 f"jump of at most {MAX_JUMP:g}x",
                                 f"Add an intermediate tier near ${prev['price'] * 2.5:,.0f} or lower {t['name']}."))
        missing = [f for f in prev["features"] if norm(f) not in {norm(x) for x in t["features"]}]
        if missing and t["features"]:
            F.append(finding("feature-dropped-upward", f"{prev['name']} has {missing[:3]} but {t['name']} does not",
                             "higher tiers include everything below",
                             f"Add {', '.join(repr(m) for m in missing[:3])} to {t['name']} or state the exclusion."))
    if n >= 3:
        top = clean[-1]
        have = [norm(f) for f in top["features"]]
        gap = [e for e in ENTERPRISE if not any(e.rstrip("s") in h for h in have)]
        if gap:
            F.append(finding("top-tier-lacks-enterprise-features", f"top tier {top['name']!r} features: {top['features']}; none matching {gap[:4]}",
                             "top tier carries enterprise features such as SSO, audit logs, SLA",
                             f"Add {', '.join(gap[:3])} to {top['name']} to justify its price."))
        if not any(t["rec"] for t in clean):
            F.append(finding("no-recommended-tier", f"{n} tiers, none with is_recommended: true",
                             "highlight one tier (usually the middle) as recommended",
                             f"Set is_recommended: true on {clean[n // 2]['name']!r}."))

    # signals (heuristic thresholds)
    t2p = sig.get("trial_to_paid_pct")
    if t2p is not None and t2p > 40:
        F.append(finding("possible-underpricing", f"trial_to_paid_pct: {t2p}", "> 40% suggests price is below perceived value",
                         "Test a 20-30% increase on new customers only."))
    elif t2p is not None and t2p < 10:
        F.append(finding("low-trial-conversion", f"trial_to_paid_pct: {t2p}", "< 10% means price or activation is a problem",
                         "Check activation first (does the trial reach first value?); test a lower entry tier if activation is fine."))
    if sig.get("monthly_churn_pct") is not None and sig["monthly_churn_pct"] > 5:
        F.append(finding("churn-before-price", f"monthly_churn_pct: {sig['monthly_churn_pct']}", "> 5% monthly",
                         "Fix retention before changing prices."))
    if sig.get("years_since_price_change") is not None and sig["years_since_price_change"] >= 2:
        F.append(finding("stale-pricing", f"years_since_price_change: {sig['years_since_price_change']}", ">= 2 years",
                         "Plan an increase for new customers; model it with price_increase_modeler.py."))
    if sig.get("annual_plan_adoption_pct") is not None and sig["annual_plan_adoption_pct"] < 40:
        F.append(finding("low-annual-adoption", f"annual_plan_adoption_pct: {sig['annual_plan_adoption_pct']}", "< 40%",
                         "Default the billing toggle to annual and show the saving ('2 months free')."))

    verdict = f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}" if F else "PASS: no structural findings"
    nxt = []
    if F:
        nxt.append(f"Start with: {F[0]['fix']}")
    if not_provided:
        nxt.append(f"Provide {', '.join(not_provided)} so those checks can run.")
    nxt.append("Validate any change with price_sensitivity_calculator.py on survey data.")
    return {"verdict": verdict,
            "read": {"value_metric": metric, "tiers": [{"name": t["name"], "price_monthly": t["price"], "feature_count": len(t["features"])} for t in clean],
                     "signals_read": sorted(sig.keys()), "not_provided": not_provided},
            "findings": F, "next_actions": nxt[:3]}


def to_text(r):
    rd = r["read"]
    out = [r["verdict"], "", f"Read: value metric {rd['value_metric']}; {len(rd['tiers'])} tiers: " +
           ", ".join(f"{t['name']} ({'contact' if t['price_monthly'] is None else '$%g' % t['price_monthly']}, {t['feature_count']} feature(s))" for t in rd["tiers"])]
    out.append("Signals read: " + (", ".join(rd["signals_read"]) or "none"))
    if rd["not_provided"]:
        out.append("Not provided (check skipped): " + ", ".join(rd["not_provided"]))
    out.append("")
    if r["findings"]:
        out.append("Findings:")
        out += render_findings(r["findings"])
        out.append("")
    out.append("Next actions:")
    out += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Check a SaaS pricing model's value metric, tiers and health signals.")
    p.add_argument("input", nargs="?", help="JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    try:
        if not path:
            raise InputError("no input file given (pass a JSON file or - for stdin)")
        res = analyze(load_json_object(path))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else to_text(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
