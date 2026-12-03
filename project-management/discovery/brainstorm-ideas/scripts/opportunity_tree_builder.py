#!/usr/bin/env python3
"""Opportunity Tree Builder - Generate Opportunity Solution Trees from structured data.

Reads outcome, opportunity, and solution data and produces a structured
tree visualization with coverage analysis.

Usage:
    python opportunity_tree_builder.py --tree tree.json
    python opportunity_tree_builder.py --tree tree.json --json
    python opportunity_tree_builder.py --example
"""

import argparse
import json
import re
import sys


class InputError(Exception):
    """Unusable input: reported as one line, exit 2."""


STATUSES = ("Proposed", "Testing", "Validated", "Rejected")
MIN_SOLUTIONS = 3  # internal heuristic: compare at least 3 candidate solutions per opportunity


def load_data(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not str(data.get("outcome") or "").strip() \
            or not isinstance(data.get("opportunities"), list) or not data["opportunities"]:
        raise InputError(f'{path} needs an object with an "outcome" sentence and a non-empty "opportunities" list (see --example)')
    return data


def build_tree(data: dict) -> dict:
    outcome = str(data["outcome"]).strip()
    opportunities = data["opportunities"]
    findings = []

    def add(item, rule, quote, fix):
        findings.append({"item": item, "rule": rule, "quote": quote, "fix": fix})

    if not re.search(r"\d", outcome):
        add("outcome", "outcome has no number (internal heuristic)", outcome,
            'make it measurable, e.g. "Reduce time-to-value from 14 days to 3 days"')

    tree_nodes, total_solutions, seen = [], 0, set()
    for i, opp in enumerate(opportunities):
        if not isinstance(opp, dict):
            raise InputError(f"opportunities[{i}] must be an object")
        opp_name = str(opp.get("name") or "").strip()
        label = opp_name or f"opportunity #{i + 1}"
        if not opp_name:
            add(label, "unnamed opportunity", json.dumps(opp)[:80], 'add "name": a customer need in their words')
        if opp_name.lower() in seen:
            add(label, "duplicate opportunity", opp_name, "merge it with the first one or reword so they differ")
        seen.add(opp_name.lower())
        evidence = opp.get("evidence", [])
        solutions = opp.get("solutions", [])
        if not isinstance(evidence, list) or not isinstance(solutions, list):
            raise InputError(f'opportunities[{i}]: "evidence" and "solutions" must be lists')
        if not evidence:
            add(label, "no evidence", label,
                'add at least one interview quote or metric to "evidence" (run 3-5 interviews on this need first)')
        if not solutions:
            add(label, "no solutions", label,
                f'add {MIN_SOLUTIONS} candidate solutions (run a session on this opportunity; see references/ideation-process.md)')
        elif len(solutions) < MIN_SOLUTIONS:
            add(label, f"only {len(solutions)} solution(s); fewer than {MIN_SOLUTIONS} (internal heuristic)",
                ", ".join(str(x.get("name")) if isinstance(x, dict) else str(x) for x in solutions),
                f"add {MIN_SOLUTIONS - len(solutions)} more alternative(s) so the team compares rather than defaults")

        solution_nodes = []
        for sol in solutions:
            if not isinstance(sol, dict):
                raise InputError(f'opportunities[{i}]: each solution must be an object with a "name"')
            sol_name = str(sol.get("name") or "").strip()
            total_solutions += 1
            if not sol_name:
                add(label, "unnamed solution", json.dumps(sol)[:80], 'add "name"')
            status = sol.get("status")
            if status is not None and status not in STATUSES:
                add(label, "unknown status", f"{sol_name or '?'}: {status!r}", f"use one of {', '.join(STATUSES)}")
            solution_nodes.append({
                "name": sol_name or "(unnamed)",
                "effort": sol.get("effort"),
                "confidence": sol.get("confidence"),
                "status": status,
            })
        tree_nodes.append({
            "opportunity": label,
            "evidence_count": len(evidence),
            "evidence_sources": evidence[:3],
            "solution_count": len(solutions),
            "solutions": solution_nodes,
        })

    n = len(opportunities)
    return {
        "outcome": outcome,
        "read": {"opportunities": n, "solutions": total_solutions},
        "avg_solutions_per_opportunity": round(total_solutions / n, 1),
        "tree": tree_nodes,
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def print_tree(result: dict) -> None:
    print("\nOpportunity Solution Tree")
    print("=" * 60)
    print(f"Outcome: {result['outcome']}")
    r = result["read"]
    print(f"Read {r['opportunities']} opportunities and {r['solutions']} solutions "
          f"(avg {result['avg_solutions_per_opportunity']:.1f} per opportunity).")
    for node in result["tree"]:
        ev = f" ({node['evidence_count']} evidence)" if node["evidence_count"] else " (NO EVIDENCE)"
        print(f"\n  +-- {node['opportunity']}{ev}")
        for sol in node["solutions"]:
            icon = {"Proposed": "?", "Testing": "~", "Validated": "+", "Rejected": "x"}.get(sol["status"], "-")
            print(f"      [{icon}] {sol['name']}  (effort: {sol['effort'] or 'not stated'}, confidence: {sol['confidence'] or 'not stated'})")
        if not node["solutions"]:
            print("      (no solutions yet)")
    if result["findings"]:
        print("\nFindings:")
        for f in result["findings"]:
            print(f"  - {f['item']}: {f['rule']} [{f['quote']}]\n      Fix: {f['fix']}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    example = {
        "outcome": "Reduce time-to-value from 14 days to 3 days",
        "opportunities": [
            {
                "name": "Users don't know what to do after signup",
                "evidence": ["Interview #3: 'I signed up but had no idea what to do next'", "Analytics: 60% drop-off before first action"],
                "solutions": [
                    {"name": "Guided onboarding wizard", "effort": "M", "confidence": "High", "status": "Testing"},
                    {"name": "Contextual tooltips", "effort": "S", "confidence": "Medium", "status": "Proposed"},
                    {"name": "Welcome video series", "effort": "S", "confidence": "Low", "status": "Proposed"},
                ],
            },
            {
                "name": "Initial configuration is too complex",
                "evidence": ["Support tickets: 40% about setup", "Interview #7: 'Too many settings before I can do anything'"],
                "solutions": [
                    {"name": "Smart defaults based on industry", "effort": "L", "confidence": "Medium", "status": "Proposed"},
                    {"name": "Setup template library", "effort": "M", "confidence": "High", "status": "Proposed"},
                ],
            },
            {
                "name": "Value not visible until data accumulates",
                "evidence": [],
                "solutions": [],
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main():
    parser = argparse.ArgumentParser(
        description="Build an Opportunity Solution Tree and flag gaps. Exit 0 clean, 1 findings, 2 unusable input.")
    parser.add_argument("--tree", type=str, help="Path to tree data JSON file")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--example", action="store_true", help="print an input template and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    if not args.tree:
        raise InputError("--tree is required (or --example for the input shape)")
    result = build_tree(load_data(args.tree))
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_tree(result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
