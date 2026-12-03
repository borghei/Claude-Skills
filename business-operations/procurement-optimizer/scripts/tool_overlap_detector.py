#!/usr/bin/env python3
"""Detect overlapping SaaS tools and rank consolidation candidates.

Usage:
    python3 tool_overlap_detector.py assets/sample_spend.json
    python3 tool_overlap_detector.py --input spend.json [--format text|json]

Input JSON shape: the same dataset consumed by license_utilization_analyzer.py.
Required per tool: name, category, annual_cost, seats_purchased, seats_active_30d,
criticality (critical|core|reference). Optional: has_alternative (true/false; when
absent the tool is reported as "unverified", never assumed).
Tools sharing a 'category' are treated as overlapping; the survivor is chosen by
usage and criticality, not by cost alone.

Exit codes: 0 no actionable overlap, 1 overlap or umbrella-label findings,
2 unusable input (message on stderr).
"""

import argparse
import json
import sys
from collections import defaultdict
from typing import Any, Dict, List

from procurement_common import (InputError, add_input_args, currency, load_inventory,
                                resolve_input, wanted_format)

REQUIRED = ["category", "annual_cost", "seats_purchased", "seats_active_30d", "criticality"]

CRITICALITY_RANK = {"critical": 3, "core": 2, "reference": 1}

# Categories where holding several tools is normal rather than wasteful.
TOLERANT_CATEGORIES = {"developer-tools", "security"}

# Umbrella labels that are not substitution sets. A wiki and a chat tool are
# both "collaboration" and are not remotely interchangeable, so a consolidation
# recommendation drawn from such a label is an artefact of the tagging.
BROAD_CATEGORIES = {"collaboration", "productivity", "other", "misc",
                    "general", "software", "saas", "operations"}

# HEURISTIC (skill author, not a published figure): share of a displaced tool's cost
# recovered after migration effort, data export and retained read-only access.
# Other heuristics below: survivor-score weights, migration-effort thresholds (>150 or
# >40 active users) and the 50% haircut for tolerated categories.
NET_RECOVERY_RATE = 0.80


def survivor_score(tool: Dict[str, Any]) -> float:
    """Score a tool's claim to be the survivor of a consolidation."""
    purchased = int(tool.get("seats_purchased", 0) or 0)
    active = int(tool.get("seats_active_30d", 0) or 0)
    crit = CRITICALITY_RANK.get(str(tool.get("criticality", "core")).lower(), 2)
    util = (active / purchased) if purchased else 0.0
    # Active users dominate: displacing 200 real users costs far more than
    # the licence difference ever saves.
    return round(active * 1.0 + util * 50.0 + crit * 40.0, 2)


def migration_effort(tool: Dict[str, Any]) -> str:
    """Estimate the effort of displacing a tool from its footprint."""
    active = int(tool.get("seats_active_30d", 0) or 0)
    crit = str(tool.get("criticality", "core")).lower()
    if crit == "critical" or active > 150:
        return "high"
    if active > 40:
        return "medium"
    return "low"


def analyse_category(category: str, tools: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Assess one category for redundancy and pick a survivor and displacements."""
    ranked = sorted(tools, key=lambda t: -survivor_score(t))
    survivor = ranked[0]
    displaced = ranked[1:]

    candidates: List[Dict[str, Any]] = []
    for tool in displaced:
        cost = float(tool.get("annual_cost", 0) or 0)
        alt = tool.get("has_alternative")
        if alt is not None and not isinstance(alt, bool):
            raise InputError(f"{tool['name']}: 'has_alternative' must be true or false, got {alt!r}")
        blocked = alt is False
        unverified = alt is None
        effort = migration_effort(tool)
        candidates.append({
            "tool": tool.get("name", "(unnamed)"),
            "annual_cost": round(cost, 2),
            "seats_active_30d": int(tool.get("seats_active_30d", 0) or 0),
            "criticality": tool.get("criticality", "core"),
            "migration_effort": effort,
            "net_annual_recovery": round(cost * NET_RECOVERY_RATE, 2) if not blocked else 0.0,
            "blocked": blocked,
            "alternative_unverified": unverified,
            "note": ("Marked has_alternative=false: capability is not covered by the "
                     "survivor. Verify before consolidating."
                     if blocked else
                     f"Migrate {tool.get('seats_active_30d', 0)} active users to "
                     f"{survivor.get('name')} ({effort} effort)."
                     + (" has_alternative not stated: confirm the survivor covers its "
                        "capability first." if unverified else "")),
        })

    tolerant = category in TOLERANT_CATEGORIES
    broad = category in BROAD_CATEGORIES
    recovery = sum(c["net_annual_recovery"] for c in candidates)
    if broad:
        # Do not claim savings from an umbrella label; re-tag first.
        recovery = 0.0
        for cand in candidates:
            cand["net_annual_recovery"] = 0.0
        recommendation = (
            f"'{category}' is an umbrella label, not a substitution set. Re-tag these "
            "tools by the job they do (chat, knowledge-base, whiteboard, ...) and "
            "re-run. No recovery is claimed from this grouping.")
    elif tolerant:
        recommendation = ("Multiple tools are normal in this category. Consolidate only "
                          "if the overlap is genuine rather than adjacent.")
        recovery = round(recovery * 0.5, 2)
    elif not candidates:
        recommendation = "Single tool. No consolidation available."
    elif all(c["blocked"] for c in candidates):
        recommendation = ("Overlap is nominal - every alternative is marked as covering "
                          "capability the survivor does not. Re-verify the category tagging.")
    else:
        recommendation = (f"Consolidate onto {survivor.get('name')} and displace "
                          f"{len([c for c in candidates if not c['blocked']])} tool(s).")

    return {
        "category": category,
        "tool_count": len(tools),
        "category_spend": round(sum(float(t.get("annual_cost", 0) or 0) for t in tools), 2),
        "survivor": survivor.get("name", "(unnamed)"),
        "survivor_rationale": (
            f"{survivor.get('seats_active_30d', 0)} active users, "
            f"{survivor.get('criticality')} criticality, "
            f"survivor score {survivor_score(survivor)} (active users + utilisation + "
            "criticality, heuristic weights)"),
        "displacement_candidates": candidates,
        "net_annual_recovery": round(recovery, 2),
        "multi_tool_tolerated": tolerant,
        "umbrella_category": broad,
        "recommendation": recommendation,
    }


def analyse(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Group the portfolio by category and assess each for redundancy."""
    tools = payload["tools"]

    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for tool in tools:
        grouped[tool["category"].strip().lower()].append(tool)

    overlaps = [analyse_category(cat, group) for cat, group in sorted(grouped.items())
                if len(group) > 1]
    overlaps.sort(key=lambda o: -o["net_annual_recovery"])

    actionable = [o for o in overlaps if o["umbrella_category"] or o["net_annual_recovery"] > 0]
    total_spend = sum(float(t["annual_cost"]) for t in tools)
    recovery = sum(o["net_annual_recovery"] for o in overlaps)

    return {
        "currency": currency(payload),
        "tool_count": len(tools),
        "category_count": len(grouped),
        "overlapping_categories": len(overlaps),
        "total_annual_spend": round(total_spend, 2),
        "net_annual_recovery": round(recovery, 2),
        "recovery_pct_of_spend": round(100.0 * recovery / total_spend, 1) if total_spend else 0.0,
        "single_tool_categories": sorted(c for c, g in grouped.items() if len(g) == 1),
        "overlaps": overlaps,
        "findings": len(actionable),
        "next_actions": [f"{o['category']}: {o['recommendation']}" for o in actionable[:3]],
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the overlap analysis as JSON or human-readable text."""
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    cur = result["currency"]
    print(f"Read {result['tool_count']} tools. Tool overlap across {result['tool_count']} tools in "
          f"{result['category_count']} categories")
    print(f"  overlapping categories: {result['overlapping_categories']}")
    print(f"  net recoverable: {cur} {result['net_annual_recovery']:,.0f} "
          f"({result['recovery_pct_of_spend']}% of {cur} "
          f"{result['total_annual_spend']:,.0f} spend)")
    print(f"  (net of an assumed {round((1 - NET_RECOVERY_RATE) * 100)}% migration and "
          "retained-access cost)")

    if not result["overlaps"]:
        print("\nNo categories hold more than one tool.")
        print("\nPASS: no overlapping tools")
        return

    print("\nOverlaps:")
    for ov in result["overlaps"]:
        tags = ""
        if ov["umbrella_category"]:
            tags = "  [UMBRELLA LABEL - re-tag before acting]"
        elif ov["multi_tool_tolerated"]:
            tags = "  [multi-tool tolerated]"
        print(f"\n  {ov['category']} - {ov['tool_count']} tools, "
              f"{cur} {ov['category_spend']:,.0f}/yr{tags}")
        print(f"    survivor: {ov['survivor']} ({ov['survivor_rationale']})")
        for cand in ov["displacement_candidates"]:
            flag = " [BLOCKED]" if cand["blocked"] else ""
            print(f"    displace: {cand['tool']}{flag}  {cur} {cand['annual_cost']:,.0f}/yr, "
                  f"{cand['seats_active_30d']} active, {cand['migration_effort']} effort")
            print(f"              recovery {cur} {cand['net_annual_recovery']:,.0f} - "
                  f"{cand['note']}")
        print(f"    -> {ov['recommendation']}")

    if result["single_tool_categories"]:
        print(f"\nSingle-tool categories (no overlap): "
              f"{', '.join(result['single_tool_categories'])}")
    if result["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    n = result["findings"]
    if n:
        print(f"\nFIX {n} overlapping categor{'y' if n == 1 else 'ies'}: {cur} "
              f"{result['net_annual_recovery']:,.0f} net recoverable (heuristic)")
    else:
        print("\nPASS: no actionable overlap")


def main() -> int:
    """Parse arguments, run the overlap analysis, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Detect overlapping SaaS tools and rank consolidation candidates.")
    add_input_args(parser)
    args = parser.parse_args()

    try:
        payload = load_inventory(resolve_input(args), REQUIRED)
        result = analyse(payload)
    except InputError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    output(result, wanted_format(args))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
