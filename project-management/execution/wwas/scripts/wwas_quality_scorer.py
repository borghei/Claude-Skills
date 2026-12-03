#!/usr/bin/env python3
"""WWAS Quality Scorer - Score WWAS backlog items for completeness and quality.

Reads WWAS items and evaluates the quality of Why, What, and Acceptance
Criteria sections against best practices.

Usage:
    python wwas_quality_scorer.py --items items.json
    python wwas_quality_scorer.py --items items.json --json
    python wwas_quality_scorer.py --example
"""

import argparse
import json
import re
import sys


WEAK_WHY_PATTERNS = [
    r"customer asked",
    r"best practice",
    r"need this for",
    r"we need",
    r"requirement",
    r"it\'s important",
    r"because we should",
]

IMPL_DETAIL_PATTERNS = [
    r"\bAPI\b", r"\b200\b", r"\bJSON\b", r"\brender\b",
    r"\bunit test\b", r"\bdatabase\b", r"\bSQL\b", r"\bCSS\b",
    r"\bcomponent\b", r"\bReact\b", r"\bendpoint\b",
]


def load_data(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (see --example)")
    items = data.get("items")
    if not isinstance(items, list) or not items:
        fail(f"{path}: needs a non-empty items[] list (see --example)")
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            fail(f"{path}: items[{i}] must be an object")
        for key in ("title", "why", "what", "design_link", "okr_ref"):
            if key in it and not isinstance(it[key], str):
                fail(f"{path}: items[{i}].{key} must be a string")
        for key in ("acceptance_criteria", "dependencies"):
            v = it.get(key, [])
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                fail(f"{path}: items[{i}].{key} must be a list of strings")
        sp = it.get("story_points")
        if sp is not None and (isinstance(sp, bool) or not isinstance(sp, (int, float))):
            fail(f"{path}: items[{i}].story_points must be a number")
        it.setdefault("title", f"(untitled item {i + 1})")
        if not it["title"].strip():
            it["title"] = f"(untitled item {i + 1})"
    return data


def fail(msg: str) -> None:
    """Bad input: one line on stderr, exit 2."""
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def score_item(item: dict) -> dict:
    title = item.get("title", "Untitled")
    why = item.get("why", "").strip()
    what = item.get("what", "").strip()
    acceptance_criteria = item.get("acceptance_criteria", [])
    design_link = item.get("design_link", "")

    score = 0
    max_score = 100
    checks = {}

    # WHY quality (35 points)
    why_score = 0
    why_issues = []
    if not why:
        why_issues.append("Why is missing. Fix: write '<OKR or metric>, because <evidence with a number>'")
    elif len(why) < 30:
        why_score = 5
        why_issues.append(f'Why "{why}" is {len(why)} chars (under 30). Fix: name the objective and the evidence, e.g. "Supports Q2 churn target: 60% of churned users never finished setup"')
    else:
        why_score = 10
        # Check for metric reference
        if re.search(r'\d+%|\$\d|#\d|\d+[xX]', why):
            why_score += 10  # Has quantitative reference
        else:
            why_issues.append(f'Why "{why[:70]}" has no number. Fix: add the metric or evidence, e.g. "40% of tickets", "$500K pipeline"')
            why_score += 5

        # Check for weak patterns
        weak = next((m.group(0) for p in WEAK_WHY_PATTERNS if (m := re.search(p, why, re.IGNORECASE))), None)
        if weak:
            why_issues.append(f'Why uses generic rationale "{weak}". Fix: replace it with the objective it serves and the evidence behind it')
            why_score = max(5, why_score - 5)
        else:
            why_score += 5

        # Check for OKR/objective reference
        if re.search(r'Q[1-4]|OKR|objective|target|goal|north star', why, re.IGNORECASE):
            why_score += 10
        else:
            why_issues.append(f'Why "{why[:70]}" names no OKR, quarter or goal. Fix: start with "Supports <OKR id/name>:"')
            why_score += 5

    checks["why"] = {"score": min(35, why_score), "max": 35, "issues": why_issues}
    score += min(35, why_score)

    # WHAT quality (30 points)
    what_score = 0
    what_issues = []
    if not what:
        what_issues.append("What is missing. Fix: 1-2 sentences recalling the refinement discussion")
    elif len(what) < 50:
        what_score = 5
        what_issues.append(f'What "{what}" is {len(what)} chars (under 50). Fix: add who it is for and what changes for them')
    elif len(what) > 1000:
        what_score = 15
        what_issues.append(f"What is {len(what)} chars (over 1000). Fix: keep 1-2 paragraphs and move the specification to a linked design doc")
    else:
        what_score = 20

    if design_link:
        what_score += 10
    elif what and len(what) > 50:
        what_issues.append("No design_link. Fix: add the design URL if one exists (minor: costs 5 points)")
        what_score += 5

    checks["what"] = {"score": min(30, what_score), "max": 30, "issues": what_issues}
    score += min(30, what_score)

    # ACCEPTANCE CRITERIA quality (35 points)
    ac_score = 0
    ac_issues = []
    ac_count = len(acceptance_criteria)

    if ac_count == 0:
        ac_issues.append("No acceptance criteria. Fix: add 4+ observable outcomes")
    elif ac_count < 4:
        ac_score = 10
        ac_issues.append(f"Only {ac_count} criteria (minimum 4, heuristic). Fix: add {4 - ac_count} more, e.g. an error state and a does-not-apply case")
    else:
        ac_score = 15

    # Check for implementation details in AC
    impl = [ac for ac in acceptance_criteria if any(re.search(p, ac, re.IGNORECASE) for p in IMPL_DETAIL_PATTERNS)]
    impl_count = len(impl)
    if impl_count > 0:
        ac_issues.append(f'{impl_count} criteria describe implementation, e.g. "{impl[0]}". Fix: restate as what the user or system observably does')
        ac_score = max(5, ac_score - 5)
    elif ac_count > 0:
        ac_score += 10

    # Check for edge cases
    edge_words = [r"error", r"empty", r"no data", r"invalid", r"fails", r"timeout", r"edge"]
    has_edge_case = any(any(re.search(w, ac, re.IGNORECASE) for w in edge_words) for ac in acceptance_criteria)
    if has_edge_case:
        ac_score += 10
    elif ac_count >= 4:
        ac_issues.append("No criterion covers an error, empty or invalid state. Fix: add one, e.g. 'If the import file is empty, shows \"No rows found\" and saves nothing'")
        ac_score += 5

    checks["acceptance_criteria"] = {"score": min(35, ac_score), "max": 35, "count": ac_count, "issues": ac_issues}
    score += min(35, ac_score)

    score = max(0, min(100, score))
    if score >= 80:
        rating = "Sprint Ready"
    elif score >= 55:
        rating = "Needs Refinement"
    else:
        rating = "Not Ready"

    all_issues = checks["why"]["issues"] + checks["what"]["issues"] + checks["acceptance_criteria"]["issues"]

    return {
        "title": title,
        "score": score,
        "rating": rating,
        "why_score": checks["why"]["score"],
        "what_score": checks["what"]["score"],
        "ac_score": checks["acceptance_criteria"]["score"],
        "ac_count": ac_count,
        "issues": all_issues,
        "checks": checks,
    }


def analyze_items(data: dict) -> dict:
    items = data.get("items", [])
    results = [score_item(item) for item in items]
    scores = [r["score"] for r in results]
    avg = round(sum(scores) / len(scores), 1) if scores else 0

    ready = sum(1 for r in results if r["rating"] == "Sprint Ready")
    needs_work = sum(1 for r in results if r["rating"] == "Needs Refinement")
    not_ready = sum(1 for r in results if r["rating"] == "Not Ready")

    worst = sorted((r for r in results if r["rating"] != "Sprint Ready"), key=lambda r: r["score"])
    next_actions = [f'{r["title"]} ({r["score"]}): {r["issues"][0]}' for r in worst[:3] if r["issues"]]
    return {
        "total_items": len(results),
        "average_score": avg,
        "sprint_ready": ready,
        "needs_refinement": needs_work,
        "not_ready": not_ready,
        "next_actions": next_actions,
        "verdict": "PASS" if ready == len(results) else f"FIX {len(results) - ready} of {len(results)} items below Sprint Ready (80+)",
        "items": results,
    }


def print_report(result: dict) -> None:
    print(f"\nWWAS Quality Report")
    print(f"Read: {result['total_items']} item(s)  |  Avg Score: {result['average_score']:.0f}/100 (internal heuristic, 80+ = Sprint Ready)")
    print("=" * 65)
    print(f"Sprint Ready: {result['sprint_ready']}  |  Needs Refinement: {result['needs_refinement']}  |  Not Ready: {result['not_ready']}")

    print(f"\n  {'Title':<30} {'Score':>6} {'Why':>5} {'What':>5} {'AC':>5} {'Rating'}")
    print(f"  {'-'*30} {'-'*6} {'-'*5} {'-'*5} {'-'*5} {'-'*16}")
    for item in sorted(result["items"], key=lambda x: x["score"]):
        title = item["title"][:28] + ".." if len(item["title"]) > 30 else item["title"]
        print(f"  {title:<30} {item['score']:>5}% {item['why_score']:>4} {item['what_score']:>4} {item['ac_score']:>4} {item['rating']}")
        for issue in item["issues"]:
            print(f"    ! {issue}")
    if result["next_actions"]:
        print("\nNext actions (lowest score first):")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    example = {
        "items": [
            {
                "title": "Guided Onboarding Wizard",
                "why": "Our Q2 North Star is reducing time-to-value from 14 days to 3 days. 60% of churned users never completed setup.",
                "what": "Add a step-by-step setup wizard that guides new users through connecting a data source, inviting a teammate, and creating their first dashboard. Skippable and resumable.",
                "design_link": "https://figma.com/file/abc123",
                "acceptance_criteria": [
                    "Wizard appears automatically on first login for new users",
                    "Users can skip at any step and return from help menu",
                    "Each milestone completable independently in any order",
                    "Completion confirmation with suggested next steps",
                    "Does not appear for existing users who completed setup",
                    "Functional on desktop and mobile browsers",
                ],
            },
            {
                "title": "Fix UI Bug",
                "why": "Customer asked for it.",
                "what": "Fix the button.",
                "acceptance_criteria": ["API returns 200"],
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Score WWAS backlog item quality.")
    parser.add_argument("input", nargs="?", help="Path to items JSON file (same as --items)")
    parser.add_argument("--items", type=str, help="Path to items JSON file")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (--json is the same as --format json)")
    parser.add_argument("--example", action="store_true", help="Print example and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return
    path = args.items or args.input
    if not path:
        parser.error("an items JSON file is required (--items FILE or positional)")

    data = load_data(path)
    try:
        result = analyze_items(data)
    except (AttributeError, TypeError, KeyError, ValueError) as e:
        fail(f"unexpected input shape ({type(e).__name__}: {e}); run --example for the format")
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    sys.exit(0 if result["sprint_ready"] == result["total_items"] else 1)


if __name__ == "__main__":
    main()
