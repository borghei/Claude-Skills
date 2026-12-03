#!/usr/bin/env python3
"""
Assumption Tracker CLI Tool

Tracks, scores, and prioritizes product assumptions using an Impact x Risk
matrix. Classifies assumptions into quadrants: Test Now, Proceed, Investigate,
or Defer.

Usage:
    python3 assumption_tracker.py input.json [--format json|text]
    python3 assumption_tracker.py --demo [--format json|text]

Input JSON format:
    {
        "assumptions": [
            {
                "description": "Users will prefer AI summaries over manual notes",
                "category": "value",
                "confidence": "low",
                "impact": 9
            }
        ]
    }

Categories: value, usability, viability, feasibility, ethics, gtm, strategy, team
Confidence: high, medium, low
Impact: 1-10

Requires: Python 3.7+ (standard library only)
"""

import argparse
import json
import re
import sys
from typing import Any

VALID_CATEGORIES = {
    "value", "usability", "viability", "feasibility",
    "ethics", "gtm", "strategy", "team",
}

VALID_CONFIDENCE = {"high", "medium", "low"}

CONFIDENCE_NUMERIC = {
    "high": 0.8,
    "medium": 0.5,
    "low": 0.2,
}

CATEGORY_LABELS = {
    "value": "Value",
    "usability": "Usability",
    "viability": "Viability",
    "feasibility": "Feasibility",
    "ethics": "Ethics",
    "gtm": "Go-to-Market",
    "strategy": "Strategy & Objectives",
    "team": "Team",
}

SUGGESTED_TESTS = {
    "value": "Customer interviews, fake door test, landing page test, pre-order experiment",
    "usability": "Usability test (5 users), prototype walkthrough, first-click test",
    "viability": "Financial modeling, pricing experiment, unit economics analysis",
    "feasibility": "Technical spike, proof of concept, architecture review",
    "ethics": "Ethics review board, user consent study, regulatory consultation",
    "gtm": "Channel experiment, SEO keyword test, paid ad test",
    "strategy": "Strategy review with leadership, competitive analysis",
    "team": "Skills assessment, hiring timeline analysis, training feasibility study",
}


WEAK_EVIDENCE = re.compile(
    r"\b(we know|we believe|we feel|we think|i think|i know|obvious|obviously|common sense|"
    r"everyone knows|it is known|well known|trust me|gut feel|tbd|todo|n/a|none|sample)\b", re.I)


def weak_evidence_reason(ev: str) -> str:
    """Return why a piece of evidence is not citable, or '' if it looks like a real citation.

    Heuristic: a citation needs at least three words and a concrete anchor (a number,
    such as a count, date, percentage or quarter), and must not be an assertion
    like "we know" or "obvious".
    """
    text = ev.strip()
    if not text:
        return "empty"
    if WEAK_EVIDENCE.search(text):
        return "an assertion or placeholder, not a source"
    if len(text.split()) < 3:
        return "too short to be a citation"
    if not re.search(r"\d", text):
        return "no concrete anchor (count, date, metric or document id)"
    return ""


def calculate_risk_score(impact: int, confidence: str) -> float:
    """Calculate risk score = impact * (1 - confidence_numeric)."""
    conf_value = CONFIDENCE_NUMERIC.get(confidence.lower(), 0.5)
    return round(impact * (1.0 - conf_value), 2)


def classify_quadrant(impact: int, confidence: str) -> str:
    """Classify assumption into a prioritization quadrant."""
    high_impact = impact >= 7
    low_confidence = confidence.lower() in ("low", "medium")

    if high_impact and low_confidence:
        return "Test Now"
    elif high_impact and not low_confidence:
        return "Proceed"
    elif not high_impact and confidence.lower() == "low":
        return "Investigate"
    else:
        return "Defer"


def validate_assumption(assumption: dict[str, Any], index: int) -> list[str]:
    """Validate a single assumption entry. Returns list of error messages."""
    errors = []
    if not isinstance(assumption, dict):
        return [f"Assumption {index}: expected an object, got {type(assumption).__name__}"]
    if not isinstance(assumption.get("description"), str) or not assumption["description"].strip():
        errors.append(f"Assumption {index}: missing 'description'")

    category = str(assumption.get("category") or "").lower()
    if category not in VALID_CATEGORIES:
        errors.append(
            f"Assumption {index}: invalid category '{category}'. "
            f"Valid: {', '.join(sorted(VALID_CATEGORIES))}"
        )

    confidence = str(assumption.get("confidence") or "").lower()
    if confidence not in VALID_CONFIDENCE:
        errors.append(
            f"Assumption {index}: invalid confidence '{confidence}'. "
            f"Valid: {', '.join(sorted(VALID_CONFIDENCE))}"
        )

    impact = assumption.get("impact")
    if isinstance(impact, bool) or not isinstance(impact, (int, float)) or impact < 1 or impact > 10:
        errors.append(f"Assumption {index}: 'impact' must be a number 1-10")

    ev = assumption.get("evidence")
    if ev is not None and not isinstance(ev, str):
        errors.append(f"Assumption {index}: 'evidence' must be text")
    return errors


def process_assumptions(assumptions: list[dict[str, Any]]) -> dict[str, Any]:
    """Process all assumptions and return analysis results."""
    processed = []
    for assumption in assumptions:
        category = assumption["category"].lower()
        confidence = assumption["confidence"].lower()
        impact = int(assumption["impact"])
        risk_score = calculate_risk_score(impact, confidence)
        quadrant = classify_quadrant(impact, confidence)

        processed.append({
            "description": assumption["description"],
            "category": category,
            "category_label": CATEGORY_LABELS.get(category, category),
            "confidence": confidence,
            "impact": impact,
            "risk_score": risk_score,
            "quadrant": quadrant,
            "suggested_test": SUGGESTED_TESTS.get(category, "Further investigation needed"),
            "evidence": (assumption.get("evidence") or "").strip(),
        })

    # Sort by risk score descending
    processed.sort(key=lambda x: -x["risk_score"])

    # Summary
    quadrant_counts = {"Test Now": 0, "Proceed": 0, "Investigate": 0, "Defer": 0}
    category_counts: dict[str, int] = {}
    for item in processed:
        quadrant_counts[item["quadrant"]] += 1
        cat = item["category_label"]
        category_counts[cat] = category_counts.get(cat, 0) + 1

    # The skill's rule: about 20% of assumptions in Test Now, or the map cannot set an order.
    allowed = max(1, round(0.2 * len(processed)))
    warnings = []
    if quadrant_counts["Test Now"] > allowed:
        warnings.append(f"{quadrant_counts['Test Now']} of {len(processed)} assumptions are Test Now (limit {allowed}, "
                        f"about 20%); re-score impact and confidence against evidence")
    findings = []
    for a in processed:
        reason = weak_evidence_reason(a["evidence"]) if a["confidence"] == "high" else ""
        if reason:
            findings.append({
                "rule": "high confidence needs cited evidence"
                        + (f" (given: \"{a['evidence']}\", {reason})" if a["evidence"] else ""),
                "quote": a["description"],
                "fix": "add a citable \"evidence\" field (interview count, test result, dated metric) "
                       "or set \"confidence\": \"low\"" + (
                           f" (changes risk score {a['risk_score']} -> {calculate_risk_score(a['impact'], 'low')}"
                           f"{', and moves it to Test Now' if a['impact'] >= 7 else ''})"),
            })
    for w in warnings:
        findings.append({
            "rule": "Test Now holds more than about 20% of the map (heuristic from this skill)",
            "quote": w,
            "fix": "re-score impact and confidence against evidence until at most "
                   f"{allowed} remain in Test Now; test the top {min(3, allowed)} first",
        })
    test_now = [a for a in processed if a["quadrant"] == "Test Now"]
    next_actions = [
        f"Test '{a['description']}' ({a['category_label']}, risk {a['risk_score']}): {a['suggested_test']}"
        for a in test_now[:3]
    ]
    table = ["| # | Assumption | Category | Impact | Confidence | Risk | Quadrant | Test |",
             "|---|---|---|---|---|---|---|---|"]
    for i, a in enumerate(processed, 1):
        table.append(f"| {i} | {a['description']} | {a['category_label']} | {a['impact']} | "
                     f"{a['confidence']} | {a['risk_score']} | {a['quadrant']} | {a['suggested_test']} |")
    return {
        "total": len(processed),
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "findings": findings,
        "next_actions": next_actions,
        "assumption_map_markdown": "\n".join(table),
        "warnings": warnings,
        "summary": {
            "test_now_limit": allowed,
            "by_quadrant": quadrant_counts,
            "by_category": category_counts,
        },
        "assumptions": processed,
    }


def format_text(results: dict[str, Any]) -> str:
    """Format results as human-readable text."""
    lines = []
    lines.append("=" * 70)
    lines.append("ASSUMPTION TRACKER - PRIORITIZED ANALYSIS")
    lines.append("=" * 70)

    # Summary
    if results.get("demo"):
        lines.append("DEMO DATA: built-in sample, not your assumptions")
    lines.append("")
    lines.append(f"Read {results['total']} assumptions")
    lines.append("")
    lines.append("By Quadrant:")
    for quadrant, count in results["summary"]["by_quadrant"].items():
        marker = " <<<" if quadrant == "Test Now" and count > 0 else ""
        lines.append(f"  {quadrant:15s} {count}{marker}")

    for w in results["warnings"]:
        lines.append(f"  WARNING: {w}")
    lines.append("")
    lines.append("By Category:")
    for category, count in sorted(results["summary"]["by_category"].items()):
        lines.append(f"  {category:25s} {count}")

    # Detailed list sorted by risk score
    lines.append("")
    lines.append("-" * 70)
    lines.append("ASSUMPTIONS (sorted by risk score, highest first)")
    lines.append("-" * 70)

    for i, a in enumerate(results["assumptions"], 1):
        lines.append("")
        lines.append(f"  #{i}  [{a['quadrant'].upper()}]")
        lines.append(f"  Description:    {a['description']}")
        lines.append(f"  Category:       {a['category_label']}")
        lines.append(f"  Confidence:     {a['confidence'].capitalize()}")
        lines.append(f"  Impact:         {a['impact']}/10")
        lines.append(f"  Risk Score:     {a['risk_score']}")
        if a["evidence"]:
            lines.append(f"  Evidence:       {a['evidence']}")
        lines.append(f"  Suggested Test: {a['suggested_test']}")

    if results["findings"]:
        lines.append("")
        lines.append("FINDINGS")
        for f in results["findings"]:
            lines.append(f"  - {f['rule']}: \"{f['quote']}\"")
            lines.append(f"    Fix: {f['fix']}")
    if results["next_actions"]:
        lines.append("")
        lines.append("NEXT ACTIONS (top 3 by risk score)")
        for i, act in enumerate(results["next_actions"], 1):
            lines.append(f"  {i}. {act}")
    lines.append("")
    lines.append("ASSUMPTION MAP (paste-ready)")
    lines.append(results["assumption_map_markdown"])
    lines.append("")
    lines.append("=" * 70)
    lines.append(results["verdict"])

    return "\n".join(lines)


def get_demo_data() -> dict[str, Any]:
    """Return sample input data for demonstration."""
    return {
        "assumptions": [
            {
                "description": "Users will prefer AI-generated summaries over manual note-taking",
                "category": "value",
                "confidence": "low",
                "impact": 9,
            },
            {
                "description": "Our infrastructure can handle real-time processing for 10K concurrent users",
                "category": "feasibility",
                "confidence": "high",
                "evidence": "load test at 12K concurrent users, Q2 2026",
                "impact": 8,
            },
            {
                "description": "Users will understand the drag-and-drop interface without a tutorial",
                "category": "usability",
                "confidence": "high",
                "evidence": "5 of 5 prototype testers completed the task unaided",
                "impact": 7,
            },
            {
                "description": "The feature will generate enough upgrades to justify the 3-month engineering cost",
                "category": "viability",
                "confidence": "low",
                "impact": 8,
            },
            {
                "description": "Collecting usage data will not create GDPR compliance issues",
                "category": "ethics",
                "confidence": "high",
                "evidence": "DPA and data-flow review signed off by legal, ticket LEG-214",
                "impact": 9,
            },
            {
                "description": "Our target segment actively searches for solutions on Google",
                "category": "gtm",
                "confidence": "low",
                "impact": 6,
            },
            {
                "description": "This feature aligns with the company's Q3 objectives",
                "category": "strategy",
                "confidence": "high",
                "evidence": "Q3 OKR doc lists it under objective 2",
                "impact": 5,
            },
            {
                "description": "The team can learn the required ML skills within the project timeline",
                "category": "team",
                "confidence": "low",
                "impact": 6,
            },
        ]
    }


def main():
    parser = argparse.ArgumentParser(
        description="Assumption Tracker: score and prioritize product assumptions.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 assumption_tracker.py --demo
  python3 assumption_tracker.py --demo --format json
  python3 assumption_tracker.py assumptions.json
  python3 assumption_tracker.py assumptions.json --format json

Optional per-assumption field: "evidence" (required in practice for confidence "high").
Exit codes: 0 sound map, 1 findings (overloaded Test Now, unevidenced high confidence), 2 unusable input.

Categories: value, usability, viability, feasibility, ethics, gtm, strategy, team
Confidence: high, medium, low
Impact: 1-10
        """,
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        help="Path to JSON file with assumptions (omit if using --demo)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run with built-in sample data",
    )
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument(
        "--format",
        choices=["json", "text"],
        default="text",
        help="Output format (default: text)",
    )

    args = parser.parse_args()
    if args.json:
        args.format = "json"

    if args.demo:
        data = get_demo_data()
    elif args.input_file:
        try:
            if args.input_file == "-":
                data = json.load(sys.stdin)
            else:
                with open(args.input_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
        except IsADirectoryError:
            print(f"Error: {args.input_file} is a directory, expected a JSON file", file=sys.stderr)
            sys.exit(2)
        except UnicodeDecodeError:
            print(f"Error: {args.input_file} is not UTF-8 text", file=sys.stderr)
            sys.exit(2)
        except FileNotFoundError:
            print(f"Error: File not found: {args.input_file}", file=sys.stderr)
            sys.exit(2)
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON in {args.input_file}: {e}", file=sys.stderr)
            sys.exit(2)
    else:
        parser.print_help()
        sys.exit(2)

    if not isinstance(data, dict) or not isinstance(data.get("assumptions"), list):
        print('Error: expected a JSON object with an "assumptions" list.', file=sys.stderr)
        sys.exit(2)
    assumptions = data["assumptions"]
    if not assumptions:
        print("Error: No assumptions found in input data.", file=sys.stderr)
        sys.exit(2)

    # Validate
    all_errors = []
    for i, assumption in enumerate(assumptions, 1):
        errors = validate_assumption(assumption, i)
        all_errors.extend(errors)

    if all_errors:
        more = f" (+{len(all_errors) - 1} more)" if len(all_errors) > 1 else ""
        print(f"Error: invalid input: {all_errors[0]}{more}", file=sys.stderr)
        sys.exit(2)

    results = process_assumptions(assumptions)
    results["demo"] = bool(args.demo)

    if args.format == "json":
        print(json.dumps(results, indent=2))
    else:
        print(format_text(results))
    sys.exit(1 if results["findings"] else 0)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
