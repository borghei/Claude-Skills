#!/usr/bin/env python3
"""
Experiment Designer CLI Tool

Suggests experiment designs for product hypotheses. For each hypothesis,
recommends 2-3 experiment methods with metrics, success thresholds,
effort levels, and duration estimates.

Usage:
    python3 experiment_designer.py input.json [--format json|text]  (exit 0 clean, 1 findings, 2 bad input)
    python3 experiment_designer.py --demo [--format json|text]

Input JSON format:
    {
        "hypotheses": [
            {
                "hypothesis_text": "At least 20% of trial users will click Upgrade within 7 days",
                "target_segment": "trial users on free plan",
                "product_type": "existing"
            }
        ]
    }

Requires: Python 3.7+ (standard library only)
"""

import argparse
import json
import re
import sys
from typing import Any

# Experiment catalog: method -> details
EXPERIMENTS_NEW = {
    "landing_page": {
        "name": "Landing Page Test",
        "description": "Single-page site describing the product with a sign-up or pre-order CTA. Drive traffic via paid ads or targeted outreach.",
        "default_metric": "Visitor-to-signup conversion rate",
        "default_threshold": "5-10% conversion",
        "effort": "Low",
        "duration": "1-2 weeks",
        "best_for": ["demand", "value_proposition", "willingness_to_pay"],
        "sitg_level": "Medium",
    },
    "explainer_video": {
        "name": "Explainer Video Test",
        "description": "Short (60-90s) video explaining the product concept, distributed via landing page or social media with a CTA.",
        "default_metric": "Video completion rate + CTA conversion",
        "default_threshold": "40% completion, 3-5% CTA conversion",
        "effort": "Low-Medium",
        "duration": "1-2 weeks",
        "best_for": ["comprehension", "interest", "value_proposition"],
        "sitg_level": "Low",
    },
    "pre_order_waitlist": {
        "name": "Pre-Order / Waitlist",
        "description": "Accept payment or email registration for a product that does not yet exist. Strongest demand signal.",
        "default_metric": "Pre-order count or waitlist sign-up rate",
        "default_threshold": "2-5% of visitors pre-order, or 100+ waitlist sign-ups",
        "effort": "Low",
        "duration": "2-4 weeks",
        "best_for": ["willingness_to_pay", "demand"],
        "sitg_level": "High",
    },
    "concierge_mvp": {
        "name": "Concierge MVP",
        "description": "Deliver the service manually to a small group of users as if it were automated. Observe real usage and satisfaction.",
        "default_metric": "Retention rate and willingness to pay after manual service",
        "default_threshold": "70%+ satisfaction, 50%+ would pay",
        "effort": "Medium",
        "duration": "2-4 weeks",
        "best_for": ["solution_fit", "retention", "willingness_to_pay"],
        "sitg_level": "High",
    },
}

EXPERIMENTS_EXISTING = {
    "fake_door": {
        "name": "Fake Door Test",
        "description": "Add a button or link for a feature that does not exist yet. Measure click-through rate. Show a 'coming soon' message on click.",
        "default_metric": "Click-through rate on the fake door element",
        "default_threshold": "3-8% CTR",
        "effort": "Low",
        "duration": "1-2 weeks",
        "best_for": ["demand", "feature_interest"],
        "sitg_level": "Medium",
    },
    "feature_stub": {
        "name": "Feature Stub",
        "description": "Build a minimal, mostly static version of the feature behind a feature flag. Measure adoption and engagement.",
        "default_metric": "Feature adoption rate or engagement rate",
        "default_threshold": "10-20% of exposed users engage",
        "effort": "Low-Medium",
        "duration": "1-2 weeks",
        "best_for": ["engagement", "usability"],
        "sitg_level": "Medium",
    },
    "ab_test": {
        "name": "A/B Test",
        "description": "Randomly assign users to control or variant. Measure a primary metric with statistical significance.",
        "default_metric": "Conversion rate or engagement metric",
        "default_threshold": "Statistically significant improvement (p < 0.05)",
        "effort": "Medium",
        "duration": "2-4 weeks",
        "best_for": ["conversion", "engagement", "retention"],
        "sitg_level": "High",
    },
    "wizard_of_oz": {
        "name": "Wizard of Oz",
        "description": "Feature appears automated to users but is manually operated behind the scenes. Tests complex features before building automation.",
        "default_metric": "Same as if the feature were real (engagement, satisfaction)",
        "default_threshold": "Comparable to automated version targets",
        "effort": "Medium-High",
        "duration": "2-4 weeks",
        "best_for": ["solution_fit", "engagement", "willingness_to_pay"],
        "sitg_level": "High",
    },
    "survey_in_app": {
        "name": "In-App Survey",
        "description": "Targeted survey shown to users matching specific behavioral criteria. Use when behavioral experiments are impractical.",
        "default_metric": "Response rate and preference distribution",
        "default_threshold": "20%+ response rate, clear preference signal",
        "effort": "Low",
        "duration": "1 week",
        "best_for": ["preference", "satisfaction"],
        "sitg_level": "Low",
    },
}

# Keywords in hypothesis text mapped to experiment suitability
KEYWORD_SIGNALS = {
    "pay": ["willingness_to_pay"],
    "purchase": ["willingness_to_pay"],
    "buy": ["willingness_to_pay"],
    "upgrade": ["willingness_to_pay", "conversion"],
    "sign up": ["demand", "conversion"],
    "signup": ["demand", "conversion"],
    "register": ["demand", "conversion"],
    "click": ["feature_interest", "engagement"],
    "use": ["engagement", "retention"],
    "return": ["retention"],
    "retain": ["retention"],
    "adopt": ["engagement", "feature_interest"],
    "prefer": ["preference"],
    "understand": ["comprehension", "usability"],
    "complete": ["usability", "engagement"],
    "share": ["demand", "interest"],
    "recommend": ["satisfaction", "demand"],
    "switch": ["demand", "value_proposition"],
    "engage": ["engagement"],
    "convert": ["conversion"],
}


EFFORT_ORDER = {"Low": 0, "Low-Medium": 1, "Medium": 2, "Medium-High": 3}


def detect_signals(hypothesis_text: str) -> list[str]:
    """Extract intent signals from hypothesis text."""
    text_lower = hypothesis_text.lower()
    signals = set()
    for keyword, tags in KEYWORD_SIGNALS.items():
        # whole word or word prefix (click -> clicks), never inside another word ("because")
        if re.search(r"\b" + re.escape(keyword) + r"(?:s|es|ed|d|ing)?\b", text_lower):
            signals.update(tags)
    return sorted(signals)


def score_experiment(experiment: dict[str, Any], signals: list[str]) -> int:
    """Score how well an experiment matches the detected signals."""
    overlap = set(experiment["best_for"]) & set(signals)
    return len(overlap)


TIMEBOX = re.compile(r"\b(within|in|over|after|by)\b[^.]*\b(\d+\s*(?:day|week|month|hour|minute|session)s?|first session|one session|a week|a day|a month)", re.I)
VALID_TYPES = ("new", "existing")


def check_hypothesis(hypothesis: Any, index: int) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Validate one hypothesis. Returns (normalised fields, findings with quote and fix)."""
    findings: list[dict[str, str]] = []
    if not isinstance(hypothesis, dict):
        raise ValueError(f"hypothesis {index} is not an object")
    text = hypothesis.get("hypothesis_text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"hypothesis {index} has no hypothesis_text")
    text = text.strip()
    ptype = str(hypothesis.get("product_type", "")).strip().lower()
    segment = hypothesis.get("target_segment")
    segment = segment.strip() if isinstance(segment, str) and segment.strip() else None

    if ptype not in VALID_TYPES:
        findings.append({
            "rule": "product_type must be 'new' or 'existing'",
            "quote": f"product_type: {hypothesis.get('product_type')!r}",
            "fix": "Set product_type to \"new\" (no product yet: landing page, pre-order, concierge) or "
                   "\"existing\" (fake door, feature stub, A/B test).",
        })
    if segment is None:
        findings.append({
            "rule": "target_segment (the Y in XYZ) is missing",
            "quote": f"hypothesis: {text}",
            "fix": "Add target_segment naming who is exposed, e.g. \"trial users on the free plan\".",
        })
    bar = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
    pct = float(bar.group(1)) if bar else None
    if pct is None:
        findings.append({
            "rule": "no X% pass bar in the hypothesis",
            "quote": text,
            "fix": "Rewrite as \"At least X% of <segment> will <action> within <time>\" and pick X before launch.",
        })
    elif not 0 < pct <= 100:
        findings.append({
            "rule": "X% must be between 0 and 100",
            "quote": bar.group(0),
            "fix": "Replace with a percentage in (0, 100].",
        })
        pct = None
    signals = detect_signals(text)
    if not signals:
        findings.append({
            "rule": "no recognisable user action (Z) in the hypothesis",
            "quote": text,
            "fix": "State a concrete observable action, e.g. click, sign up, pay, upgrade, complete, return.",
        })
    if not TIMEBOX.search(text):
        findings.append({
            "rule": "no timebox (T) in the hypothesis",
            "quote": text,
            "fix": "Append a window, e.g. \"within 7 days\", so the run has an end.",
        })
    return {"text": text, "ptype": ptype, "segment": segment, "pct": pct, "signals": signals}, findings


def suggest_experiments(hypothesis: dict[str, Any], index: int = 1) -> dict[str, Any]:
    """Check one hypothesis and suggest up to 3 experiment designs when it is testable."""
    info, findings = check_hypothesis(hypothesis, index)
    text, ptype, pct, signals = info["text"], info["ptype"], info["pct"], info["signals"]
    pass_bar = f"Pass at >= {pct:g}% (the hypothesis's X)" if pct is not None else None

    suggestions = []
    # Only suggest when the hypothesis names an action and a valid product type;
    # otherwise any method list would be input-independent.
    if ptype in VALID_TYPES and signals:
        catalog = EXPERIMENTS_NEW if ptype == "new" else EXPERIMENTS_EXISTING
        scored = []
        for key, exp in catalog.items():
            scored.append((score_experiment(exp, signals), key, exp))
        scored.sort(key=lambda x: (-x[0], EFFORT_ORDER.get(x[2]["effort"], 9), x[1]))
        for score, key, exp in scored[:3]:
            if score == 0:
                continue
            suggestions.append({
                "method": exp["name"],
                "method_key": key,
                "description": exp["description"],
                "metric": exp["default_metric"],
                "success_threshold": f"{pass_bar}; typical for this method (heuristic, not a benchmark): {exp['default_threshold']}"
                                     if pass_bar else
                                     f"NOT SET - add an X% to the hypothesis (typical heuristic: {exp['default_threshold']})",
                "effort_level": exp["effort"],
                "duration_estimate": exp["duration"],
                "sitg_level": exp["sitg_level"],
                "matched_signals": sorted(set(exp["best_for"]) & set(signals)),
            })

    return {
        "hypothesis": text,
        "target_segment": info["segment"],
        "product_type": ptype or None,
        "detected_signals": signals,
        "pass_bar_pct": pct,
        "findings": findings,
        "suggested_experiments": suggestions,
    }


def format_text(results: list[dict[str, Any]], demo: bool = False) -> str:
    """Format results as human-readable text."""
    lines = []
    if demo:
        lines.append("DEMO DATA (built-in sample, not your hypotheses)")
    lines.append(f"Read {len(results)} hypothes{'is' if len(results) == 1 else 'es'}")
    n_find = 0
    for i, r in enumerate(results, 1):
        lines.append("")
        lines.append(f"--- Hypothesis {i}: {r['hypothesis']}")
        lines.append(f"  Segment: {r['target_segment'] or 'MISSING'} | Type: {r['product_type'] or 'MISSING'} | "
                     f"Signals: {', '.join(r['detected_signals']) or 'none'}")
        for f in r["findings"]:
            n_find += 1
            lines.append(f"  FINDING: {f['rule']}")
            lines.append(f"    input: {f['quote']}")
            lines.append(f"    fix:   {f['fix']}")
        for j, exp in enumerate(r["suggested_experiments"], 1):
            lines.append(f"  Option {j}: {exp['method']}  (effort {exp['effort_level']}, {exp['duration_estimate']}, SITG {exp['sitg_level']})")
            lines.append(f"    Metric:    {exp['metric']}")
            lines.append(f"    Threshold: {exp['success_threshold']}")
        if r["suggested_experiments"] and not r["findings"]:
            top = r["suggested_experiments"][0]
            lines.append("  Plan row (paste into assets/experiment_plan_template.md):")
            lines.append(f"    | {r['hypothesis']} | {top['method']} | >= {r['pass_bar_pct']:g}% | counter-metric: ___ | min sample: ___ | {top['duration_estimate']} |")
    lines.append("")
    lines.append("Next: " + ("fix the findings above, then rerun." if n_find else
                 "record counter-metric and minimum sample per plan row before launch."))
    lines.append(f"FIX {n_find} issue{'s' if n_find != 1 else ''}" if n_find else "PASS: every hypothesis has an X%, segment, action and timebox")
    return "\n".join(lines)


def get_demo_data() -> dict[str, Any]:
    """Return sample input data for demonstration."""
    return {
        "hypotheses": [
            {
                "hypothesis_text": "At least 20% of trial users will click Upgrade to Pro within 7 days",
                "target_segment": "trial users on free plan",
                "product_type": "existing",
            },
            {
                "hypothesis_text": "At least 10% of visitors will sign up for the waitlist after reading the value proposition",
                "target_segment": "developers building internal tools",
                "product_type": "new",
            },
            {
                "hypothesis_text": "At least 60% of onboarded users will complete the setup wizard without help",
                "target_segment": "new users in first session",
                "product_type": "existing",
            },
        ]
    }


def main():
    parser = argparse.ArgumentParser(
        description="Experiment Designer: suggest experiment designs for product hypotheses.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 experiment_designer.py --demo
  python3 experiment_designer.py --demo --format json
  python3 experiment_designer.py hypotheses.json
  python3 experiment_designer.py hypotheses.json --format json

Input JSON format:
  {
    "hypotheses": [
      {
        "hypothesis_text": "At least 20% of trial users will click Upgrade within 7 days",
        "target_segment": "trial users on free plan",
        "product_type": "existing"
      }
    ]
  }
        """,
    )
    parser.add_argument("input_file", nargs="?", help="JSON file with hypotheses (or use --input / --demo)")
    parser.add_argument("--input", dest="input_opt", help="JSON file with hypotheses")
    parser.add_argument("--demo", action="store_true", help="Run with built-in sample data (labelled DEMO DATA)")
    parser.add_argument("--format", choices=["json", "text"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")

    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input_opt or args.input_file

    if args.demo:
        data = get_demo_data()
    elif path:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            print(f"error: file not found: {path}", file=sys.stderr)
            sys.exit(2)
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
            sys.exit(2)
    else:
        parser.print_usage(sys.stderr)
        print("error: give a JSON file or --demo", file=sys.stderr)
        sys.exit(2)

    if not isinstance(data, dict) or not isinstance(data.get("hypotheses"), list) or not data["hypotheses"]:
        print('error: expected {"hypotheses": [ ... ]} with at least one hypothesis', file=sys.stderr)
        sys.exit(2)

    results = [suggest_experiments(h, i) for i, h in enumerate(data["hypotheses"], 1)]
    n_find = sum(len(r["findings"]) for r in results)

    if fmt == "json":
        print(json.dumps({"demo": bool(args.demo), "hypotheses_read": len(results),
                          "verdict": "PASS" if not n_find else f"FIX {n_find} issues",
                          "findings_count": n_find, "results": results}, indent=2))
    else:
        print(format_text(results, demo=args.demo))
    # Exit 1 when any hypothesis has a finding: the bar must exist, with its segment, action and timebox, before launch.
    sys.exit(1 if n_find else 0)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
