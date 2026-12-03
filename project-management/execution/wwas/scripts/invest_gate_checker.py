#!/usr/bin/env python3
"""INVEST Gate Checker - Validate WWAS items against INVEST quality gates.

Reads WWAS backlog items and checks each against the 6 INVEST criteria
with actionable fix suggestions for failing items.

Usage:
    python invest_gate_checker.py --items items.json
    python invest_gate_checker.py --items items.json --json
    python invest_gate_checker.py --example
"""

import argparse
import json
import re
import sys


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


def check_invest(item: dict) -> dict:
    title = item.get("title", "Untitled")
    why = item.get("why", "")
    what = item.get("what", "")
    acceptance_criteria = item.get("acceptance_criteria", [])
    dependencies = item.get("dependencies", [])
    story_points = item.get("story_points")

    gates = {}

    # Independent
    blocked = len(dependencies) > 0
    gates["independent"] = {
        "passed": not blocked,
        "detail": f"Blocked by: {', '.join(dependencies)}" if blocked else "No blocking dependencies",
        "action": (f"Ship or stub '{dependencies[0]}' first, or fold it into this item; "
                   f"then clear dependencies[] ({len(dependencies)} listed)") if blocked else None,
    }

    # Negotiable
    prescriptive_patterns = [r"\bmust use\b", r"\bimplement with\b", r"\buse \w+ framework\b", r"\brequires?\s+\w+\s+library\b"]
    presc_hit = next((m.group(0) for p in prescriptive_patterns if (m := re.search(p, what, re.IGNORECASE))), None)
    is_prescriptive = presc_hit is not None
    gates["negotiable"] = {
        "passed": not is_prescriptive,
        "detail": f'What prescribes the approach: "{presc_hit}"' if is_prescriptive else "Implementation approach is open",
        "action": f'Delete "{presc_hit}" from What and state the outcome the technology is meant to deliver' if is_prescriptive else None,
    }

    # Valuable
    has_value = len(why) >= 30 and not any(re.search(p, why, re.IGNORECASE) for p in [r"customer asked", r"best practice", r"we need this"])
    gates["valuable"] = {
        "passed": has_value,
        "detail": "Why is 30+ chars and gives a reason (heuristic; it does not verify the objective)" if has_value else f'Why "{why[:60]}" is missing, under 30 chars or generic',
        "action": "Rewrite Why as: '<OKR or metric>, because <evidence with a number>', e.g. 'Supports Q2 churn target: 60% of churned users never finished setup'" if not has_value else None,
    }

    # Estimable
    enough_context = len(what) >= 50 and len(acceptance_criteria) >= 4
    gates["estimable"] = {
        "passed": enough_context,
        "detail": f"What: {len(what)} chars, {len(acceptance_criteria)} AC" if enough_context else f"What is {len(what)} chars (need 50+) and there are {len(acceptance_criteria)} criteria (need 4+)",
        "action": f"Add {max(0, 50 - len(what))} more chars to What and {max(0, 4 - len(acceptance_criteria))} more acceptance criteria" if not enough_context else None,
    }

    # Small
    if story_points is not None:
        is_small = story_points <= 8
        size_detail = f"Story points: {story_points} (limit 8, team heuristic)"
    else:
        # Heuristic: many AC = potentially large
        is_small = len(acceptance_criteria) <= 8 and len(what) < 500
        size_detail = f"{len(acceptance_criteria)} AC, {len(what)} chars description"
    gates["small"] = {
        "passed": is_small,
        "detail": size_detail if is_small else f"Likely too large: {size_detail}",
        "action": f"Split into 2+ items by user segment, scenario or outcome so each is under 8 points / 8 criteria; first cut: '{acceptance_criteria[0] if acceptance_criteria else title}'" if not is_small else None,
    }

    # Testable
    observable_patterns = [r"\bshow(s|n)?\b", r"\bdisplay(s|ed)?\b", r"\bappears?\b", r"\benables\b", r"\bprevents\b",
                           r"\bnotifies\b", r"\breturns?\b", r"\bcan(not)?\b", r"\bdoes not\b", r"\b(is|are) (saved|sent|blocked|visible)\b",
                           r"\bwithin\b", r"\bwhen\b", r"\bif\b", r"\bless than\b", r"\bmore than\b", r"\d"]
    untestable = [ac for ac in acceptance_criteria if not any(re.search(p, ac, re.IGNORECASE) for p in observable_patterns)]
    testable_count = len(acceptance_criteria) - len(untestable)
    # At least half the criteria must name an observable behaviour or threshold.
    is_testable = bool(acceptance_criteria) and testable_count * 2 >= len(acceptance_criteria)
    gates["testable"] = {
        "passed": is_testable,
        "detail": (f"{testable_count}/{len(acceptance_criteria)} criteria name an observable behaviour or number"
                   + (f"; not testable: {'; '.join(repr(a) for a in untestable[:3])}" if untestable else "")) if acceptance_criteria else "No acceptance criteria",
        "action": (f"Rewrite {untestable[0]!r} as '<thing> <does> <expected result> <under condition>', e.g. 'Search returns results within 2 seconds when the index has 10,000 records'" if untestable else "Add 4+ acceptance criteria as observable outcomes") if not is_testable else None,
    }

    passed = sum(1 for g in gates.values() if g["passed"])
    total = len(gates)

    if passed == 6:
        verdict = "PASS - Sprint Ready"
    elif passed >= 4:
        verdict = "CONDITIONAL - Fix before sprint"
    else:
        verdict = "FAIL - Needs refinement"

    actions = [{"gate": k, "action": v["action"]} for k, v in gates.items() if v.get("action")]

    return {
        "title": title,
        "passed": passed,
        "total": total,
        "verdict": verdict,
        "gates": gates,
        "required_actions": actions,
    }


def analyze_items(data: dict) -> dict:
    items = data.get("items", [])
    results = [check_invest(item) for item in items]

    pass_count = sum(1 for r in results if "PASS" in r["verdict"])
    conditional = sum(1 for r in results if "CONDITIONAL" in r["verdict"])
    fail_count = sum(1 for r in results if "FAIL" in r["verdict"])

    # Most common failing gates
    gate_fails = {}
    for r in results:
        for gate, info in r["gates"].items():
            if not info["passed"]:
                gate_fails[gate] = gate_fails.get(gate, 0) + 1

    return {
        "total_items": len(results),
        "passed": pass_count,
        "conditional": conditional,
        "failed": fail_count,
        "common_failures": sorted(gate_fails.items(), key=lambda x: x[1], reverse=True),
        "next_actions": [f"Fix the {g.upper()} gate on {n} item(s): see the -> line under each item" for g, n in sorted(gate_fails.items(), key=lambda x: -x[1])[:3]],
        "verdict": "PASS" if not (fail_count or conditional) else f"FIX {fail_count + conditional} of {len(results)} items not sprint-ready",
        "items": results,
    }


def print_report(result: dict) -> None:
    print(f"\nINVEST Gate Check (WWAS)")
    print(f"Read: {result['total_items']} item(s)")
    print("=" * 60)
    print(f"Pass: {result['passed']}  |  Conditional: {result['conditional']}  |  Fail: {result['failed']}")

    if result["common_failures"]:
        print(f"\nMost Common Failures:")
        for gate, count in result["common_failures"]:
            print(f"  {gate.upper()}: {count} item(s)")

    for item in result["items"]:
        print(f"\n  [{item['verdict']}] {item['title']} ({item['passed']}/{item['total']})")
        for gate, info in item["gates"].items():
            status = "PASS" if info["passed"] else "FAIL"
            print(f"    [{status}] {gate.upper()}: {info['detail']}")
        if item["required_actions"]:
            for action in item["required_actions"]:
                print(f"    -> {action['gate'].upper()}: {action['action']}")
    if result["next_actions"]:
        print("\nNext actions (most common gate first):")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    example = {
        "items": [
            {
                "title": "Guided Onboarding Wizard",
                "why": "Our Q2 North Star is reducing time-to-value from 14 days to 3 days. 60% of churned users never completed setup.",
                "what": "Add a step-by-step setup wizard for new users covering data source connection, teammate invite, and first dashboard creation.",
                "acceptance_criteria": [
                    "Wizard appears on first login",
                    "Users can skip and resume later",
                    "Milestones completable in any order",
                    "Completion shows next steps",
                    "If no data source available, shows sample data option",
                ],
                "dependencies": [],
                "story_points": 5,
            },
            {
                "title": "Rebuild Everything",
                "why": "We need this.",
                "what": "Rebuild. Must use React 19 and implement with GraphQL.",
                "acceptance_criteria": ["It works"],
                "dependencies": ["API v3", "DB migration"],
                "story_points": 40,
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Check WWAS items against INVEST gates.")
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
    # Gate: exit 1 when any item is not sprint-ready (FAIL or CONDITIONAL).
    sys.exit(1 if result["failed"] or result["conditional"] else 0)


if __name__ == "__main__":
    main()
