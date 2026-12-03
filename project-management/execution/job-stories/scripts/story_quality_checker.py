#!/usr/bin/env python3
"""Story Quality Checker - Validate job stories against JTBD and INVEST criteria.

Reads job stories and checks each for format compliance, specificity,
and quality against best practices.

Usage:
    python story_quality_checker.py --stories stories.json
    python story_quality_checker.py --stories stories.json --format json
    python story_quality_checker.py --example
"""

import argparse
import json
import re
import sys


# Patterns match the clause body; the "When" / "so I can" prefix is stripped first,
# because the input fields hold only the body ("I use the app", "be productive").
VAGUE_SITUATIONS = [
    r"^i use\b",
    r"^i need\b",
    r"^i am an? \w+$",
    r"^i want\b",
    r"^using the\b",
    r"^i open the (app|tool|product)\b",
]

SOLUTION_WORDS = [
    r"\bdropdown\b", r"\bbutton\b", r"\bmodal\b", r"\bpopup\b",
    r"\bcheckbox\b", r"\btextbox\b", r"\bAPI\b", r"\bendpoint\b",
    r"\bdatabase\b", r"\bCSS\b", r"\bReact\b", r"\bcomponent\b",
]

VAGUE_OUTCOMES = [
    r"^use it$",
    r"^be (more )?productive$",
    r"^do my job$",
    r"^be happy$",
    r"^feel\b",
    r"^it works$",
    r"^save time$",
]


# Internal heuristic minimum word counts: a one- or two-word clause cannot describe a moment.
MIN_WORDS = {"situation": 4, "motivation": 3, "outcome": 3}

IMPL_PATTERNS = [r"\bAPI\b", r"\b200\b", r"\brenders?\b", r"\bcomponent\b", r"\bendpoint\b",
                 r"\bunit test\b", r"\bdatabase\b"]


def _body(text: str, prefix: str) -> str:
    """Lowercase clause with a leading prefix (e.g. 'when', 'so i can') and final period removed."""
    text = text.strip().rstrip(".").lower()
    return re.sub(rf"^{prefix}\s+", "", text)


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


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def check_story(story: dict) -> dict:
    title = _text(story.get("title")) or "Untitled"
    situation = _text(story.get("situation"))
    motivation = _text(story.get("motivation"))
    outcome = _text(story.get("outcome"))
    raw_ac = story.get("acceptance_criteria", [])
    acceptance_criteria = [a.strip() for a in raw_ac if isinstance(a, str) and a.strip()]

    checks = []
    score = 100

    def add(name: str, passed: bool, detail: str, fix: str = "", cost: int = 0) -> None:
        nonlocal score
        checks.append({"check": name, "passed": passed, "detail": detail, "fix": fix if not passed else ""})
        if not passed:
            score -= cost

    # Format: has all three parts
    add("has_situation", bool(situation), "Missing 'When [situation]'",
        "Add the observed moment, e.g. 'I am reconciling invoices at month end'", 20)
    add("has_motivation", bool(motivation), "Missing 'I want to [motivation]'",
        "Add the capability the user needs, e.g. 'see unpaid invoices by customer'", 20)
    add("has_outcome", bool(outcome), "Missing 'So I can [outcome]'",
        "Add the progress the user makes, e.g. 'chase overdue payers the same day'", 20)

    # Situation quality: vague openers, or too short to describe a moment
    if situation:
        body = _body(situation, "when")
        vague = any(re.search(p, body) for p in VAGUE_SITUATIONS)
        short = len(body.split()) < MIN_WORDS["situation"]
        if vague:
            detail = f"Situation '{situation}' is generic (heuristic: matches a known vague opener)"
        else:
            detail = f"Situation '{situation}' is {len(body.split())} words (heuristic minimum: {MIN_WORDS['situation']})"
        add("specific_situation", not (vague or short), detail if (vague or short) else "Situation is specific",
            "Rewrite as an observable moment: who is doing what, where and why now", 10)

    # Motivation: not solution-prescriptive, and long enough to state a capability
    if motivation:
        hit = next((m.group(0) for p in SOLUTION_WORDS if (m := re.search(p, motivation, re.IGNORECASE))), None)
        short = len(motivation.split()) < MIN_WORDS["motivation"]
        if hit:
            add("solution_agnostic", False, f"Motivation '{motivation}' names a solution ('{hit}')",
                f"Describe the capability without '{hit}', e.g. 'select a report' instead of 'click the {hit}'", 10)
        elif short:
            add("solution_agnostic", False,
                f"Motivation '{motivation}' is {len(motivation.split())} words (heuristic minimum: {MIN_WORDS['motivation']})",
                "State the capability as a verb phrase with its object", 10)
        else:
            add("solution_agnostic", True, "Motivation is solution-agnostic")

    # Outcome quality
    if outcome:
        body = _body(outcome, r"so (that )?(i can )?")
        vague = any(re.search(p, body) for p in VAGUE_OUTCOMES)
        short = len(body.split()) < MIN_WORDS["outcome"]
        if vague or short:
            why = "is vague (matches a known empty outcome)" if vague else f"is {len(body.split())} words (heuristic minimum: {MIN_WORDS['outcome']})"
            add("measurable_outcome", False, f"Outcome '{outcome}' {why}",
                "Name the decision or result that changes, ideally with a number or deadline", 10)
        else:
            add("measurable_outcome", True, "Outcome is measurable")

    # Acceptance criteria
    n = len(acceptance_criteria)
    add("acceptance_criteria_count", n >= 4, f"{n} criteria (minimum: 4)" if n < 4 else f"{n} criteria",
        f"Add {4 - n} more observable criteria: include an empty state, an error and a limit", 10)

    # AC quality: implementation details
    impl = [ac for ac in acceptance_criteria if any(re.search(p, ac, re.IGNORECASE) for p in IMPL_PATTERNS)]
    if impl:
        quoted = "; ".join(f"'{a}'" for a in impl[:3])
        add("ac_outcome_focused", False, f"{len(impl)} criteria reference implementation details: {quoted}",
            "Rewrite each as what a user sees, e.g. 'the saved search appears in the list within 1 second'", 5 * len(impl))
    else:
        add("ac_outcome_focused", True, "Criteria are outcome-focused")

    score = max(0, score)
    if score >= 85:
        rating = "Ready"
    elif score >= 65:
        rating = "Needs Refinement"
    else:
        rating = "Not Ready"

    return {
        "title": title,
        "score": score,
        "rating": rating,
        "checks_passed": sum(1 for c in checks if c["passed"]),
        "checks_total": len(checks),
        "checks": checks,
        "full_story": f"When {situation}, I want to {motivation}, so I can {outcome}." if all([situation, motivation, outcome]) else "Incomplete",
    }


def analyze_stories(data: dict) -> dict:
    stories = data.get("stories", [])
    results = [check_story(s) for s in stories]
    scores = [r["score"] for r in results]
    avg = round(sum(scores) / len(scores), 1) if scores else 0

    ready = sum(1 for r in results if r["rating"] == "Ready")
    needs_work = sum(1 for r in results if r["rating"] == "Needs Refinement")
    not_ready = sum(1 for r in results if r["rating"] == "Not Ready")

    return {
        "total_stories": len(results),
        "average_score": avg,
        "ready": ready,
        "needs_refinement": needs_work,
        "not_ready": not_ready,
        "stories": results,
    }


def print_report(result: dict) -> None:
    print("Job Story Quality Check")
    print(f"Stories: {result['total_stories']}  |  Avg Score: {result['average_score']:.0f}/100")
    print(f"Ready: {result['ready']}  |  Needs Refinement: {result['needs_refinement']}  |  Not Ready: {result['not_ready']}")

    for s in sorted(result["stories"], key=lambda x: x["score"]):
        print(f"\n  [{s['rating']}] {s['title']} (Score: {s['score']})")
        if s["full_story"] != "Incomplete":
            print(f"    {s['full_story']}")
        for c in s["checks"]:
            if not c["passed"]:
                print(f"    ! {c['detail']}")
                print(f"      Fix: {c['fix']}")
    flagged = result["total_stories"] - result["ready"]
    print()
    print("PASS: all stories ready" if not flagged else f"FIX {flagged} of {result['total_stories']} stories")


def print_example() -> None:
    example = {
        "stories": [
            {
                "title": "Weekly Budget Check",
                "situation": "I am preparing my weekly budget on Sunday evening",
                "motivation": "see how much I have spent so far this month by category",
                "outcome": "decide where to cut back before the month ends",
                "acceptance_criteria": [
                    "Spending view shows current month transactions grouped by category",
                    "Each category displays total spent and remaining budget",
                    "Categories exceeding budget are visually distinguished",
                    "Tapping a category shows individual transactions",
                    "View loads within 2 seconds on mobile",
                    "Date range is fixed to current calendar month",
                ],
            },
            {
                "title": "Bad Example Story",
                "situation": "I use the app",
                "motivation": "click the dropdown to select a report",
                "outcome": "be productive",
                "acceptance_criteria": ["API returns 200", "Component renders"],
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Check job stories for format, specificity and outcome-focused acceptance criteria. Exit 0 all ready, 1 at least one is not, 2 bad input.")
    parser.add_argument("--stories", type=str, help="Path to JSON file: {'stories': [...]} (see --example)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Shorthand for --format json")
    parser.add_argument("--example", action="store_true", help="Print an example input file and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    if not args.stories:
        parser.error("--stories is required (or --example)")

    result = analyze_stories(load_data(args.stories, "stories"))
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    return 0 if result["ready"] == result["total_stories"] else 1


if __name__ == "__main__":
    sys.exit(main())
