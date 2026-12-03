#!/usr/bin/env python3
"""INVEST Validator - Validate backlog items against INVEST criteria.

Reads stories/items and evaluates each against the 6 INVEST criteria
(Independent, Negotiable, Valuable, Estimable, Small, Testable).

Usage:
    python invest_validator.py --items items.json
    python invest_validator.py --items items.json --format json
    python invest_validator.py --example
"""

import argparse
import json
import re
import sys


def fail(msg: str) -> None:
    """Print a one-line input error and exit 2."""
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_data(path: str, key: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as exc:
        fail(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        fail(f"{path} is not valid JSON: {exc}")
    items = data.get(key) if isinstance(data, dict) else None
    if not isinstance(items, list) or not items or not all(isinstance(i, dict) for i in items):
        fail(f"{path} must be a JSON object with a non-empty '{key}' list of objects")
    for item in items:
        for field in ("acceptance_criteria", "dependencies"):
            if not isinstance(item.get(field, []), list):
                fail(f"{path}: '{field}' in '{item.get('title', 'Untitled')}' must be a list")
    return data


def validate_invest(item: dict) -> dict:
    title = item.get("title") if isinstance(item.get("title"), str) and item.get("title").strip() else "Untitled"
    description = item.get("description") if isinstance(item.get("description"), str) else ""
    acceptance_criteria = [a for a in item.get("acceptance_criteria", []) if isinstance(a, str) and a.strip()]
    dependencies = [str(d) for d in item.get("dependencies", [])]
    story_points = item.get("story_points")
    if isinstance(story_points, bool) or not isinstance(story_points, (int, float)):
        story_points = None
    sprint_fit = item.get("fits_in_sprint") if isinstance(item.get("fits_in_sprint"), bool) else None

    checks = {}

    # Independent
    has_deps = len(dependencies) > 0
    checks["independent"] = {
        "passed": not has_deps,
        "detail": f"Has {len(dependencies)} dependency(ies): {', '.join(dependencies[:3])}" if has_deps else "No blocking dependencies",
        "fix": "Reorder the backlog so '%s' ships first, or merge it into this item" % dependencies[0] if has_deps else None,
    }

    # Negotiable
    impl_words = [r"\buse React\b", r"\buse API\b", r"\buse SQL\b", r"\bimplement with\b", r"\bmust use\b", r"\brequires \w+ library\b"]
    hit = next((m.group(0) for p in impl_words if (m := re.search(p, description, re.IGNORECASE))), None)
    checks["negotiable"] = {
        "passed": hit is None,
        "detail": f"Description prescribes the implementation: '{hit}'" if hit else "Implementation approach is negotiable",
        "fix": f"Delete '{hit}' from the description and state the capability instead (the What, not the How)" if hit else None,
    }

    # Valuable
    has_outcome = any(isinstance(item.get(k), str) and item.get(k).strip() for k in ("outcome", "so_that", "why"))
    value_words = [r"\breduce\b", r"\bincrease\b", r"\bimprove\b", r"\benable\b", r"\bsave\b", r"\beliminate\b"]
    has_value_language = any(re.search(p, description, re.IGNORECASE) for p in value_words)
    ok = has_outcome or has_value_language
    checks["valuable"] = {
        "passed": ok,
        "detail": "Clear value proposition" if ok else "No 'outcome'/'so_that'/'why' field and no value verb (reduce, increase, improve, enable, save, eliminate) in the description",
        "fix": None if ok else "Add an 'outcome' field, e.g. 'Reduce weekly budget review from 30 to 5 minutes'",
    }

    # Estimable (internal heuristic: 50+ characters of description and 2+ criteria)
    desc_length = len(description)
    est_ok = desc_length >= 50 and len(acceptance_criteria) >= 2
    checks["estimable"] = {
        "passed": est_ok,
        "detail": f"Description: {desc_length} chars, {len(acceptance_criteria)} AC" if est_ok
        else f"Description is {desc_length} chars with {len(acceptance_criteria)} AC (heuristic minimum: 50 chars and 2 AC)",
        "fix": None if est_ok else "Expand the description to 50+ characters and add at least 2 acceptance criteria",
    }

    # Small: points <= 8 (internal heuristic), else an explicit fits_in_sprint, else unknown
    if sprint_fit is not None:
        small, detail = sprint_fit, "Marked as fitting in a sprint" if sprint_fit else "Marked as not fitting in a sprint"
    elif story_points is not None:
        small, detail = story_points <= 8, f"Story points: {story_points:g} (heuristic limit: 8)"
    else:
        small, detail = False, "Not assessed: no 'story_points' or 'fits_in_sprint' given"
    checks["small"] = {
        "passed": small,
        "detail": detail,
        "fix": None if small else ("Estimate the item and add 'story_points'" if story_points is None and sprint_fit is None
                                   else "Split by user segment, scenario or outcome until each piece is 8 points or fewer"),
    }

    # Testable: criteria that name an observable behaviour
    markers = [r"\bshows\b", r"\bdisplays\b", r"\benables\b", r"\bprevents\b", r"\bwithin\b", r"\bwhen\b", r"\bif\b"]
    testable_ac = sum(1 for ac in acceptance_criteria if any(re.search(p, ac.lower()) for p in markers))
    has_testable_ac = testable_ac >= 2
    untestable = [ac for ac in acceptance_criteria if not any(re.search(p, ac.lower()) for p in markers)]
    if not acceptance_criteria:
        t_detail = "No acceptance criteria"
    elif has_testable_ac:
        t_detail = f"{testable_ac}/{len(acceptance_criteria)} criteria are clearly testable"
    else:
        t_detail = f"{testable_ac}/{len(acceptance_criteria)} criteria are clearly testable; e.g. '{untestable[0]}'"
    checks["testable"] = {
        "passed": has_testable_ac,
        "detail": t_detail,
        "fix": None if has_testable_ac else (
            f"Rewrite '{untestable[0]}' as '[Thing] [shows/enables/prevents ...] [under condition or within N seconds]'"
            if untestable else "Write at least 2 criteria, each observable under a stated condition"),
    }

    passed = sum(1 for c in checks.values() if c["passed"])
    total = len(checks)
    score = round(passed / total * 100)

    if passed == 6:
        rating = "Sprint Ready"
    elif passed >= 4:
        rating = "Needs Refinement"
    else:
        rating = "Not Ready"

    fixes = [{"criterion": k, "action": v["fix"]} for k, v in checks.items() if v.get("fix")]

    return {
        "title": title,
        "score": score,
        "rating": rating,
        "passed": passed,
        "total": total,
        "checks": checks,
        "fixes": fixes,
    }


def analyze_items(data: dict) -> dict:
    items = data.get("items", [])
    results = [validate_invest(item) for item in items]

    ready = sum(1 for r in results if r["rating"] == "Sprint Ready")
    needs_work = sum(1 for r in results if r["rating"] == "Needs Refinement")
    not_ready = sum(1 for r in results if r["rating"] == "Not Ready")

    return {
        "total_items": len(results),
        "sprint_ready": ready,
        "needs_refinement": needs_work,
        "not_ready": not_ready,
        "items": results,
    }


def print_report(result: dict) -> None:
    print("INVEST Validation")
    print(f"Items: {result['total_items']}")
    print("=" * 60)
    print(f"Sprint Ready: {result['sprint_ready']}  |  Needs Refinement: {result['needs_refinement']}  |  Not Ready: {result['not_ready']}")

    for item in result["items"]:
        print(f"\n  [{item['rating']}] {item['title']} ({item['passed']}/{item['total']} INVEST)")
        for criterion, check in item["checks"].items():
            status = "PASS" if check["passed"] else "FAIL"
            print(f"    [{status}] {criterion.upper()}: {check['detail']}")
        if item["fixes"]:
            print(f"    Fixes needed:")
            for fix in item["fixes"]:
                print(f"      - {fix['criterion'].upper()}: {fix['action']}")
    flagged = result["total_items"] - result["sprint_ready"]
    print()
    print("PASS: all items sprint ready" if not flagged else f"FIX {flagged} of {result['total_items']} items")


def print_example() -> None:
    example = {
        "items": [
            {
                "title": "Weekly Budget Summary",
                "description": "When preparing my weekly budget, I want to see spending by category so I can adjust before overspending. The view should group transactions and highlight over-budget categories.",
                "outcome": "Reduce time spent on budget review from 30 minutes to 5 minutes",
                "acceptance_criteria": [
                    "Shows current month transactions grouped by category",
                    "Displays total spent and remaining budget per category",
                    "Over-budget categories are visually highlighted",
                    "Tapping a category shows individual transactions",
                    "Loads within 2 seconds on mobile",
                ],
                "dependencies": [],
                "story_points": 5,
            },
            {
                "title": "Complete Platform Redesign",
                "description": "Redesign the entire platform. Use React and implement with a new API.",
                "acceptance_criteria": ["It works"],
                "dependencies": ["Database migration", "API v2 release"],
                "story_points": 40,
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Validate backlog items against the six INVEST criteria. Exit 0 all sprint-ready, 1 at least one is not, 2 bad input.")
    parser.add_argument("--items", type=str, help="Path to JSON file: {'items': [...]} (see --example)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Shorthand for --format json")
    parser.add_argument("--example", action="store_true", help="Print an example input file and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    if not args.items:
        parser.error("--items is required (or --example)")

    result = analyze_items(load_data(args.items, "items"))
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    return 0 if result["sprint_ready"] == result["total_items"] else 1


if __name__ == "__main__":
    sys.exit(main())
