#!/usr/bin/env python3
"""A/B test plan designer: turns a JSON config into a reviewable test plan.

Usage:
    python3 test_designer.py assets/sample_config.json
    python3 test_designer.py assets/sample_config.json --format json

Required config fields: test_name, hypothesis, metric_primary, baseline_rate,
minimum_detectable_effect, variants (list of {name, description}).
Optional: daily_traffic, allocation, significance_level, power, metric_secondary,
guardrail_metrics, concurrent_tests, segments.

Exit codes: 0 plan is launch-ready, 1 plan has gaps (listed with fixes),
2 unusable config (not JSON, required field missing or invalid).
"""
import argparse
import json
import math
import sys
from datetime import datetime, timedelta

from abstats import OneLineParser, InputError, adjusted_alpha, load_json, num, sample_per_variant

MIN_DAYS = 14        # heuristic: two weekly cycles
LONG_DAYS = 30       # heuristic: external events start to contaminate
MAX_SECONDARY = 3    # heuristic: more secondaries inflate false positives


def validate(cfg):
    if not isinstance(cfg, dict):
        raise InputError("config must be a JSON object")
    for k in ("test_name", "metric_primary"):
        if not isinstance(cfg.get(k), str) or not cfg[k].strip():
            raise InputError("missing required field '%s'" % k)
    if not isinstance(cfg.get("hypothesis"), str):
        raise InputError("missing required field 'hypothesis' (string, may be empty only to be flagged)")
    base = num(cfg, "baseline_rate", 0, 1)
    mde = num(cfg, "minimum_detectable_effect", 0)
    alpha = num(cfg, "significance_level", 0, 1, required=False) or 0.05
    power = num(cfg, "power", 0, 1, required=False) or 0.80
    traffic = num(cfg, "daily_traffic", 0, required=False)
    vs = cfg.get("variants")
    if not isinstance(vs, list) or len(vs) < 2 or not all(isinstance(v, dict) and v.get("name") for v in vs):
        raise InputError("'variants' must be a list of at least 2 objects with a 'name'")
    names = [v["name"] for v in vs]
    if len(set(names)) != len(names):
        raise InputError("variant names must be unique")
    sec = cfg.get("metric_secondary", [])
    if not isinstance(sec, list):
        raise InputError("'metric_secondary' must be a list")
    return base, mde, alpha, power, traffic, vs, names, sec


def build(cfg):
    base, mde, alpha, power, traffic, vs, names, sec = validate(cfg)
    findings = []
    alpha_used = adjusted_alpha(alpha, len(vs))
    n, p2, _, _ = sample_per_variant(base, mde, alpha_used, power)
    total = n * len(vs)

    alloc = cfg.get("allocation")
    if alloc is None:
        alloc = {nm: 1.0 / len(vs) for nm in names}
        alloc_src = "equal split (not given in config)"
    else:
        alloc_src = "from config"
        if not isinstance(alloc, dict) or set(alloc) != set(names) or not all(isinstance(x, (int, float)) and x > 0 for x in alloc.values()):
            raise InputError("'allocation' must give a positive share for every variant name: %s" % names)
        if abs(sum(alloc.values()) - 1) > 0.01:
            findings.append({"rule": "allocation must sum to 1", "input": "allocation sums to %.2f" % sum(alloc.values()),
                             "fix": "Set shares that add to 1.0, e.g. %s" % json.dumps({nm: round(1 / len(vs), 2) for nm in names})})

    hyp = cfg["hypothesis"].strip()
    if not hyp:
        findings.append({"rule": "hypothesis is required", "input": "hypothesis: \"\"",
                         "fix": "Write: 'Changing <X> to <Y> will %s <metric_primary> because <reason>.'" % "raise"})
    elif cfg["metric_primary"].lower().replace("_", " ") not in hyp.lower().replace("_", " ") and not any(
            w in hyp.lower() for w in ("increase", "reduce", "raise", "lift", "decrease", "improve")):
        findings.append({"rule": "hypothesis names no direction of change (internal heuristic)", "input": "hypothesis: %r" % hyp,
                         "fix": "State the direction: '... will increase %s because ...'" % cfg["metric_primary"]})

    duration = None
    per_day = None
    if traffic:
        per_day = traffic * min(alloc.values())
        duration = max(math.ceil(n / per_day), MIN_DAYS)
        if duration > LONG_DAYS:
            findings.append({"rule": "test longer than %d days (internal heuristic)" % LONG_DAYS,
                             "input": "needs %d days at %d visitors/day" % (duration, traffic),
                             "fix": "Raise minimum_detectable_effect above %s or add traffic; each doubling of MDE cuts the sample ~4x" % mde})
    else:
        findings.append({"rule": "duration cannot be estimated", "input": "daily_traffic missing",
                         "fix": "Add \"daily_traffic\": <eligible visitors per day, all arms combined>"})

    if base < 0.01:
        findings.append({"rule": "baseline under 1% needs very large samples (internal heuristic)",
                         "input": "baseline_rate=%s -> %s per variant" % (base, format(n, ",")),
                         "fix": "Test an upstream metric with a higher rate, or accept a larger minimum_detectable_effect"})
    if len(sec) > MAX_SECONDARY:
        findings.append({"rule": "more than %d secondary metrics inflate false positives (internal heuristic)" % MAX_SECONDARY,
                         "input": "secondary: %s" % ", ".join(map(str, sec)),
                         "fix": "Keep the top %d or evaluate each at alpha/%d = %.4f" % (MAX_SECONDARY, len(sec), alpha / len(sec))})
    guards = cfg.get("guardrail_metrics")
    if not guards:
        findings.append({"rule": "no guardrail metrics defined", "input": "guardrail_metrics missing",
                         "fix": "Add e.g. \"guardrail_metrics\": [{\"metric\": \"error_rate\", \"threshold\": \"<your limit>\"}]"})
    conc = cfg.get("concurrent_tests") or []
    if conc:
        findings.append({"rule": "overlapping tests can interact", "input": "concurrent: %s" % ", ".join(map(str, conc)),
                         "fix": "Split audiences so no visitor is in both tests, or confirm they share no metric"})

    today = datetime.now()
    start = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    end = start + timedelta(days=duration) if duration else None
    plan = {
        "test_name": cfg["test_name"], "created_date": today.strftime("%Y-%m-%d"),
        "read": {"fields_parsed": sorted(cfg.keys()), "allocation_source": alloc_src},
        "hypothesis": hyp,
        "metrics": {"primary": cfg["metric_primary"], "secondary": sec, "guardrails": guards or []},
        "statistical_design": {"test": "two-proportion z-test, two-sided", "baseline_rate": base,
                               "mde_relative": mde, "expected_treatment_rate": round(p2, 6),
                               "alpha": alpha, "alpha_used": round(alpha_used, 6),
                               "power": power, "sample_per_variant": n, "total_sample": total},
        "variants": [{**v, "allocation_pct": round(alloc[v["name"]] * 100, 1)} for v in vs],
        "timeline": {"daily_traffic": traffic, "days": duration,
                     "start": start.strftime("%Y-%m-%d") if duration else None,
                     "end": end.strftime("%Y-%m-%d") if end else None,
                     "analysis_date": (end + timedelta(days=1)).strftime("%Y-%m-%d") if end else None},
        "decision_rule": {
            "ship": "primary metric p < %s in the positive direction and no guardrail breached" % alpha_used,
            "revert": "primary metric significantly negative or any guardrail breached",
            "extend_or_stop": "neither: report the confidence interval; do not extend past the planned date without a new plan"},
        "pre_launch_checklist": [
            "Hypothesis reviewed", "Primary metric instrumented and validated",
            "Guardrail monitoring live", "Variants QA'd in staging",
            "Random assignment verified (check visitor split after day 1)",
            "Analysis date committed; no peeking before it", "Rollback plan written"],
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }
    return plan


def render(p):
    s, t = p["statistical_design"], p["timeline"]
    L = ["# A/B test plan: %s" % p["test_name"], "",
         "Read: %d config fields; allocation %s." % (len(p["read"]["fields_parsed"]), p["read"]["allocation_source"]), "",
         "## Hypothesis", p["hypothesis"] or "(none)", "",
         "## Metrics", "- Primary: %s" % p["metrics"]["primary"]]
    if p["metrics"]["secondary"]:
        L.append("- Secondary: %s" % ", ".join(p["metrics"]["secondary"]))
    for g in p["metrics"]["guardrails"]:
        L.append("- Guardrail: %s (%s)" % (g.get("metric"), g.get("threshold")))
    L += ["", "## Design",
          "- Baseline %.2f%%, MDE +%.1f%% relative -> expected %.2f%%" % (s["baseline_rate"] * 100, s["mde_relative"] * 100, s["expected_treatment_rate"] * 100),
          "- alpha %s (used %s), power %.0f%%" % (s["alpha"], s["alpha_used"], s["power"] * 100),
          "- Sample: %s per variant, %s total" % (format(s["sample_per_variant"], ","), format(s["total_sample"], ","))]
    for v in p["variants"]:
        L.append("- [%g%%] %s: %s" % (v["allocation_pct"], v["name"], v.get("description", "")))
    L += ["", "## Timeline"]
    L.append("- %s to %s (%d days), analyse on %s" % (t["start"], t["end"], t["days"], t["analysis_date"]) if t["days"] else "- unknown: daily_traffic missing")
    L += ["", "## Decision rule"] + ["- %s: %s" % (k, v) for k, v in p["decision_rule"].items()]
    L += ["", "## Pre-launch checklist"] + ["- [ ] %s" % c for c in p["pre_launch_checklist"]]
    if p["findings"]:
        L += ["", "## Gaps"]
        for f in p["findings"]:
            L.append("- %s: `%s`. Fix: %s" % (f["rule"], f["input"], f["fix"]))
        L += ["", "FIX %d issue(s)" % len(p["findings"])]
    else:
        L += ["", "PASS"]
    return "\n".join(L)


def main():
    ap = OneLineParser(description="Design an A/B test plan from a JSON config")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--input", dest="input")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", dest="format", action="store_const", const="json")
    a = ap.parse_args()
    path = a.input or a.file
    try:
        if not path:
            raise InputError("no config file given")
        plan = build(load_json(path))
    except InputError as exc:
        print("BLOCKED: %s" % exc)
        return 2
    print(json.dumps(plan, indent=2) if a.format == "json" else render(plan))
    return 1 if plan["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
