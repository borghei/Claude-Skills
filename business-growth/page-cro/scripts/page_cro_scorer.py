#!/usr/bin/env python3
"""
Page CRO Scorer

Score a marketing page across the 7 CRO dimensions: value proposition
clarity, headline effectiveness, CTA hierarchy, visual hierarchy,
social proof, objection handling, and friction points.

Input is a JSON audit: {"page": {"url": ..., "type": ..., "checks": {key: true|false}}}.
A check may also be {"pass": bool, "evidence": "quote from the page"}. Checks left
out of the file are reported as NOT ASSESSED and excluded from the score (they are
never counted as failures). Weights are an internal heuristic, not a study.

Usage:
    python3 scripts/page_cro_scorer.py assets/sample_audit.json
    python3 scripts/page_cro_scorer.py assets/flawed_audit.json --format json

Exit codes: 0 every assessed check passes, 1 at least one failed check, 2 unusable input.
"""

import argparse
import json
import sys


DIMENSIONS = {
    "value_proposition": {
        "label": "Value Proposition Clarity",
        "weight": 20,
        "checks": [
            ("benefit_stated_explicitly", "Primary benefit is stated explicitly (not jargon)"),
            ("customer_language", "Written in customer language, not product language"),
            ("differentiator_clear", "Differentiator is clear"),
            ("specific_numbers", "Includes specific numbers, timeframes, or outcomes"),
            ("passes_5_second_test", "Passes 5-second test (what, who, why in 5 seconds)"),
        ],
    },
    "headline": {
        "label": "Headline Effectiveness",
        "weight": 15,
        "checks": [
            ("communicates_core_value", "Communicates core value"),
            ("specific_not_generic", "Specific (numbers, outcomes), not generic"),
            ("addresses_target_audience", "Addresses target audience"),
            ("matches_traffic_source", "Matches traffic source messaging"),
        ],
    },
    "cta_hierarchy": {
        "label": "CTA Hierarchy & Placement",
        "weight": 18,
        "checks": [
            ("one_clear_primary_cta", "One clear primary CTA"),
            ("cta_above_fold", "CTA visible above the fold"),
            ("cta_communicates_value", "CTA copy communicates value (not 'Submit')"),
            ("cta_repeated", "CTA repeated at decision points"),
            ("secondary_cta_distinct", "Secondary CTA is visually distinct from primary"),
        ],
    },
    "visual_hierarchy": {
        "label": "Visual Hierarchy & Scannability",
        "weight": 12,
        "checks": [
            ("headline_most_prominent", "Headline is most prominent element"),
            ("scannable_in_10_seconds", "Key points visible in 10-second scan"),
            ("adequate_whitespace", "Adequate white space between sections"),
            ("images_support_message", "Images support the message (product screenshots, not stock)"),
        ],
    },
    "social_proof": {
        "label": "Social Proof & Trust",
        "weight": 15,
        "checks": [
            ("customer_logos", "Customer logos visible"),
            ("testimonials_specific", "Testimonials are specific (include metrics)"),
            ("testimonials_attributed", "Testimonials attributed (name, title, company, photo)"),
            ("trust_badges", "Trust badges present (security, compliance, awards)"),
            ("numbers_based_proof", "Numbers-based proof ('10,000+ teams')"),
        ],
    },
    "objection_handling": {
        "label": "Objection Handling",
        "weight": 12,
        "checks": [
            ("price_value_addressed", "Price/value objection addressed"),
            ("fit_addressed", "'Will this work for me?' answered"),
            ("risk_reduction", "Risk reduction offered (trial, guarantee, no CC)"),
            ("setup_complexity_addressed", "Implementation concern addressed"),
            ("faq_present", "FAQ section addresses top objections"),
        ],
    },
    "friction_points": {
        "label": "Friction Points",
        "weight": 8,
        "checks": [
            ("form_optimized", "Form is optimized (minimal fields)"),
            ("next_step_clear", "Next step is clear from every section"),
            ("mobile_responsive", "Mobile experience is fully responsive"),
            ("load_time_acceptable", "Load time < 3 seconds"),
        ],
    },
}


FIXES = {
    "benefit_stated_explicitly": "Rewrite the headline as verb + result + timeframe, e.g. \"Cut weekly reporting from 10 hours to 1\".",
    "customer_language": "Replace product terms with the words customers use in reviews or support tickets.",
    "differentiator_clear": "Add one sentence: \"The only [category] that [unique capability]\" and back it with a proof point.",
    "specific_numbers": "Add one measured number with a timeframe to the headline or subheadline.",
    "passes_5_second_test": "Show a stranger the hero for 5 seconds; if they cannot say what it is, who for and why, rewrite headline + subheadline.",
    "communicates_core_value": "Put the outcome in the headline, not the product category.",
    "specific_not_generic": "Swap vague words (powerful, seamless) for a number or named result.",
    "addresses_target_audience": "Name the audience in the headline or the line under it (\"for [role]\").",
    "matches_traffic_source": "Reuse the ad/email/keyword wording and offer in the headline.",
    "one_clear_primary_cta": "Keep one primary button style; demote the others to text links.",
    "cta_above_fold": "Move the primary CTA into the first viewport (about 600px on desktop, 500px on mobile).",
    "cta_communicates_value": "Change generic labels (Submit, Learn more) to verb + value, e.g. \"Start free trial\".",
    "cta_repeated": "Repeat the same CTA after the benefits and after the proof section.",
    "secondary_cta_distinct": "Style the secondary action as a text link or outline button, never the primary colour.",
    "headline_most_prominent": "Make the headline the largest text on the page; shrink nav and hero image competition.",
    "scannable_in_10_seconds": "Add subheadings and bullets so each section's point is visible without reading paragraphs.",
    "adequate_whitespace": "Add at least 48px vertical spacing between sections and cap text width near 70 characters.",
    "images_support_message": "Replace stock imagery with a product screenshot showing the promised outcome.",
    "customer_logos": "Add a logo strip of real customers under the hero CTA (only with permission).",
    "testimonials_specific": "Replace generic praise with a quote containing a number or concrete result.",
    "testimonials_attributed": "Attribute every testimonial: name, title, company, photo.",
    "trust_badges": "Add the security/compliance badges you actually hold next to the CTA or form.",
    "numbers_based_proof": "State a true scale figure (customers, users, reviews) near the headline.",
    "price_value_addressed": "State the price or starting price and what it replaces (time or cost saved).",
    "fit_addressed": "Add a \"Who it's for\" section with 2-3 use cases or industries.",
    "risk_reduction": "Offer and state a risk reversal: free trial, guarantee or no card required.",
    "setup_complexity_addressed": "State setup time or steps (\"live in 3 steps\") near the CTA.",
    "faq_present": "Add an FAQ answering setup time, cancellation, trial contents, integrations, alternatives.",
    "form_optimized": "Cut the form to the fields needed for the first conversion; label each clearly.",
    "next_step_clear": "End every section with the same next-step CTA or link.",
    "mobile_responsive": "Test at 375px width: no horizontal scroll, tap targets at least 44px.",
    "load_time_acceptable": "Measure with a lab tool and bring largest-contentful-paint under 2.5s (web.dev guidance).",
}


def _read_check(value):
    """Return (passed, evidence) or raise ValueError."""
    if isinstance(value, bool):
        return value, ""
    if isinstance(value, dict) and isinstance(value.get("pass"), bool):
        return value["pass"], str(value.get("evidence", ""))
    raise ValueError("must be true/false or {\"pass\": bool, \"evidence\": str}")


def score_page(data: dict) -> dict:
    """Score assessed checks across the 7 CRO dimensions."""
    page = data["page"]
    checks = page["checks"]
    known = {k for d in DIMENSIONS.values() for k, _ in d["checks"]}
    unknown = sorted(k for k in checks if k not in known)

    dimension_results = []
    earned = possible = 0.0
    failed, not_assessed = [], []
    for dim_key, cfg in DIMENSIONS.items():
        weight = cfg["weight"]
        per = weight / len(cfg["checks"])
        rows, passed, assessed = [], 0, 0
        for key, label in cfg["checks"]:
            if key not in checks:
                not_assessed.append(key)
                rows.append({"check": label, "key": key, "passed": None, "evidence": ""})
                continue
            ok, ev = _read_check(checks[key])
            assessed += 1
            passed += ok
            rows.append({"check": label, "key": key, "passed": ok, "evidence": ev})
            if not ok:
                failed.append({"dimension": cfg["label"], "check": label, "key": key,
                               "evidence": ev, "weight": round(per, 1), "fix": FIXES[key]})
        pts = passed * per
        pos = assessed * per
        earned += pts
        possible += pos
        pct = round(pts / pos * 100, 1) if pos else None
        sev = None if pct is None else ("OK" if pct >= 80 else "WARNING" if pct >= 50 else "CRITICAL")
        dimension_results.append({
            "dimension": dim_key, "label": cfg["label"], "weight": weight,
            "checks_assessed": assessed, "checks_passed": passed, "checks_total": len(cfg["checks"]),
            "percentage": pct, "severity": sev, "checks": rows,
        })
    failed.sort(key=lambda f: -f["weight"])
    pct = round(earned / possible * 100, 1) if possible else None
    return {
        "page_url": page.get("url", "not given"),
        "page_type": page.get("type", "not given"),
        "read": {"checks_given": len(checks) - len(unknown), "checks_known": len(known),
                 "unknown_keys": unknown},
        "not_assessed": not_assessed,
        "assessed_percentage": pct,
        "score_basis": "weights are an internal heuristic; score covers assessed checks only",
        "dimensions": dimension_results,
        "failed_checks": failed,
        "next_actions": [f"{f['fix']} ({f['dimension']})" for f in failed[:3]],
        "pass": not failed,
    }


def format_text(r: dict) -> str:
    L = [f"Page: {r['page_url']}  Type: {r['page_type']}",
         f"Read {r['read']['checks_given']} of {r['read']['checks_known']} checks; "
         f"{len(r['not_assessed'])} not assessed (excluded from the score)."]
    if r["read"]["unknown_keys"]:
        L.append("Ignored unknown keys: " + ", ".join(r["read"]["unknown_keys"]))
    L.append(f"Assessed score: {r['assessed_percentage']}% ({r['score_basis']})")
    L.append("")
    for d in r["dimensions"]:
        if d["percentage"] is None:
            L.append(f"  {d['label']:<32} not assessed")
        else:
            L.append(f"  {d['label']:<32} {d['checks_passed']}/{d['checks_assessed']} passed  [{d['severity']}]")
    for i, f in enumerate(r["failed_checks"], 1):
        L.append(f"\nFINDING {i} [{f['dimension']}] failed: {f['check']}")
        if f["evidence"]:
            L.append(f"  evidence: \"{f['evidence']}\"")
        L.append(f"  fix: {f['fix']}")
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    if r["not_assessed"]:
        L.append("\nNot assessed: " + ", ".join(r["not_assessed"]))
    L.append("")
    L.append("PASS" if r["pass"] else f"FIX {len(r['failed_checks'])} failed checks")
    return "\n".join(L)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise SystemExit(_die(f"cannot read {path}: {e.strerror}"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise SystemExit(_die(f"{path} is not valid JSON: {e}"))
    page = data.get("page") if isinstance(data, dict) else None
    if not isinstance(page, dict) or not isinstance(page.get("checks"), dict) or not page["checks"]:
        raise SystemExit(_die('expected {"page": {"checks": {...}}} with at least one check'))
    known = {k for d in DIMENSIONS.values() for k, _ in d["checks"]}
    if not (set(page["checks"]) & known):
        raise SystemExit(_die("no recognised check keys; see DIMENSIONS in this script or SKILL.md"))
    for k, v in page["checks"].items():
        if k in known:
            try:
                _read_check(v)
            except ValueError as e:
                raise SystemExit(_die(f"check {k}: {e}"))
    return data


def _die(msg):
    print(f"Error: {msg}", file=sys.stderr)
    return 2


def _one_line_error(message):
    print("Error: " + message.splitlines()[0], file=sys.stderr)
    sys.exit(2)


def main():
    p = argparse.ArgumentParser(description="Score a marketing page across 7 CRO dimensions from an audit JSON.")
    p.error = _one_line_error
    p.add_argument("input_file", help="JSON audit file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    result = score_page(load(a.input_file))
    print(json.dumps(result, indent=2) if (a.json or a.format == "json") else format_text(result))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
