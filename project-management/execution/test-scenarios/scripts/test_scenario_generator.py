#!/usr/bin/env python3
"""
test_scenario_generator.py — Audit a feature's test scenario coverage
across 7+ categories; flag under-coverage based on feature type.
It audits scenarios you have written; it does not generate them.

Stdlib only. Text (markdown) or JSON output.

Exit codes: 0 no findings, 1 at least one fail or warn finding, 2 unusable input.
The per-category counts are an internal heuristic, not an industry benchmark.

Usage:
    python3 test_scenario_generator.py feature_spec.json
    python3 test_scenario_generator.py --input feature_spec.json --format json

Input schema:
{
  "feature_name": "Signup form",
  "feature_type": "form",   # form|browse|realtime|upload|payment|bulk|generic
  "supported_locales": ["en","de","ar"],
  "supports_collaboration": false,
  "scenarios": [
      {
          "id": "S-001",
          "name": "User signs up with email + password",
          "category": "happy_path",   # happy_path|edge|error|empty|concurrent|a11y|security|performance|localization|cross_platform
          "priority": "P0",            # P0|P1|P2|P3
          "automated": true
      }
  ]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any


# Recommended scenario counts by feature type and category
RECOMMENDED = {
    "form": {
        "happy_path": (1, 3), "edge": (4, 8), "error": (4, 6),
        "empty": (1, 2), "concurrent": (0, 2), "a11y": (3, 5),
        "security": (3, 5), "performance": (0, 2),
    },
    "browse": {
        "happy_path": (2, 3), "edge": (3, 5), "error": (2, 3),
        "empty": (2, 3), "concurrent": (0, 1), "a11y": (3, 4),
        "security": (2, 3), "performance": (1, 3),
    },
    "realtime": {
        "happy_path": (2, 4), "edge": (4, 6), "error": (4, 6),
        "empty": (1, 2), "concurrent": (4, 6), "a11y": (3, 4),
        "security": (3, 5), "performance": (1, 3),
    },
    "upload": {
        "happy_path": (1, 2), "edge": (6, 10), "error": (4, 6),
        "empty": (1, 1), "concurrent": (1, 2), "a11y": (2, 3),
        "security": (5, 10), "performance": (1, 3),
    },
    "payment": {
        "happy_path": (2, 3), "edge": (6, 10), "error": (8, 12),
        "empty": (1, 2), "concurrent": (4, 6), "a11y": (3, 4),
        "security": (8, 12), "performance": (1, 3),
    },
    "bulk": {
        "happy_path": (1, 2), "edge": (4, 6), "error": (4, 6),
        "empty": (1, 1), "concurrent": (2, 4), "a11y": (2, 3),
        "security": (3, 5), "performance": (2, 4),
    },
    "generic": {
        "happy_path": (1, 3), "edge": (3, 5), "error": (3, 5),
        "empty": (1, 2), "concurrent": (0, 2), "a11y": (3, 4),
        "security": (2, 4), "performance": (0, 2),
    },
}


import difflib
import re

CORE = ("happy_path", "edge", "error", "security")
KNOWN = set().union(*(r.keys() for r in RECOMMENDED.values())) | {"localization", "cross_platform"}
PRIORITIES = {"P0", "P1", "P2", "P3"}

FIX = {
    "happy_path": "add the main success flow, e.g. '{f}: user completes the primary goal with valid input'",
    "edge": "add boundary cases, e.g. '{f}: input at min/max length, unicode, leading/trailing spaces'",
    "error": "add failure cases, e.g. '{f}: server returns 500 / request times out, user sees a retry message'",
    "empty": "add an empty-state case, e.g. '{f}: no data yet, user sees guidance and a call to action'",
    "concurrent": "add a race case, e.g. '{f}: double-submit or two sessions editing the same record'",
    "a11y": "add e.g. '{f}: complete the flow by keyboard only; screen reader announces errors'",
    "security": "add e.g. '{f}: injection payload in each field is rejected; unauthorised user gets 403'",
    "performance": "add e.g. '{f}: response under the agreed budget with a realistic data volume'",
}


@dataclass
class Issue:
    severity: str
    category: str
    message: str
    fix: str


class InputError(Exception):
    pass


def label(s: dict[str, Any], i: int) -> str:
    return f"{s.get('id') or '#' + str(i + 1)} '{s.get('name') or ''}'"


def audit(state: dict[str, Any]) -> dict[str, Any]:
    scenarios = state.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise InputError("'scenarios' must be a non-empty list of objects (see --help for the schema)")
    for i, s in enumerate(scenarios):
        if not isinstance(s, dict):
            raise InputError(f"scenario #{i + 1} is not an object: {json.dumps(s)[:40]}")

    issues: list[Issue] = []
    fname = state.get("feature_name") or "the feature"
    raw_type = state.get("feature_type")
    feature_type = str(raw_type or "generic").lower()
    if feature_type not in RECOMMENDED:
        issues.append(Issue("warn", "feature_type",
            f"feature_type '{raw_type}' is not one of {sorted(RECOMMENDED)}; used generic ranges",
            f"set feature_type to one of: {', '.join(sorted(RECOMMENDED))}"))
        feature_type = "generic"
    elif not raw_type:
        pass
    recommended = RECOMMENDED[feature_type]
    if not raw_type:
        issues.append(Issue("info", "feature_type", "feature_type missing; used generic ranges",
                            "add \"feature_type\" (form|browse|realtime|upload|payment|bulk) for tighter ranges"))

    seen_ids: dict[str, int] = {}
    seen_names: dict[str, str] = {}
    for i, s in enumerate(scenarios):
        lab = label(s, i)
        name = str(s.get("name") or "").strip()
        if not name:
            issues.append(Issue("warn", "name", f"scenario {lab} has no name",
                                "give it a name stating the action and the expected result"))
        else:
            key = re.sub(r"\s+", " ", name.lower())
            if key in seen_names:
                issues.append(Issue("warn", "duplicate", f"scenario {lab} repeats the name of {seen_names[key]}",
                                    "merge the two or make the names distinguish the cases"))
            else:
                seen_names[key] = str(s.get("id") or f"#{i + 1}")
        sid = s.get("id")
        if sid:
            if sid in seen_ids:
                issues.append(Issue("warn", "duplicate", f"scenario id '{sid}' used by {lab} and by #{seen_ids[sid]}",
                                    "give every scenario a unique id"))
            seen_ids[sid] = i + 1
        pr = s.get("priority")
        if pr not in PRIORITIES:
            issues.append(Issue("warn", "priority",
                f"scenario {lab} has priority {json.dumps(pr)}; expected P0-P3",
                "set priority to P0 (blocks release), P1, P2 or P3"))
        cat = s.get("category")
        if cat not in KNOWN:
            guess = difflib.get_close_matches(str(cat), sorted(KNOWN), n=1)
            hint = f"use '{guess[0]}'" if guess else f"use one of: {', '.join(sorted(KNOWN))}"
            issues.append(Issue("warn", "category",
                f"scenario {lab} has unknown category {json.dumps(cat)}; it is not counted", hint))

    by_category = Counter(s.get("category") for s in scenarios if s.get("category") in KNOWN)
    by_priority = Counter(s.get("priority") for s in scenarios if s.get("priority") in PRIORITIES)

    for cat, (low, high) in recommended.items():
        count = by_category.get(cat, 0)
        if count < low and low > 0:
            sev = "fail" if count == 0 and cat in CORE else "warn"
            issues.append(Issue(sev, cat,
                f"{count} {cat} scenario(s); heuristic range for {feature_type} is {low}-{high}",
                FIX[cat].format(f=fname)))
        elif count > high and high > 0:
            issues.append(Issue("info", cat,
                f"{count} {cat} scenarios; heuristic maximum for {feature_type} is {high}",
                "check for near-duplicates before adding more"))

    if state.get("supports_collaboration") and by_category.get("concurrent", 0) < 3:
        issues.append(Issue("warn", "concurrent",
            f"supports_collaboration is true but only {by_category.get('concurrent', 0)} concurrent scenario(s) (heuristic: 3+)",
            f"add simultaneous-edit, conflict-resolution and reconnect cases for {fname}"))
    locales = state.get("supported_locales") or []
    if not isinstance(locales, list):
        locales = []
    if len(locales) > 1 and by_category.get("localization", 0) == 0:
        issues.append(Issue("warn", "localization",
            f"supported_locales {json.dumps(locales)} but no localization scenarios",
            f"add e.g. '{fname}: UI in {locales[-1]} shows translated text, local date and number formats'"))
    if by_category.get("cross_platform", 0) == 0:
        issues.append(Issue("info", "cross_platform", "no cross-platform scenarios",
            "confirm the browser/device matrix is covered elsewhere, or add one scenario per target"))
    if not by_priority.get("P0"):
        issues.append(Issue("warn", "priority", "no P0 scenario",
            "mark the scenario whose failure would stop the release as P0"))

    rank = {"fail": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: rank[i.severity])
    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in issues:
        sev[i.severity] += 1
    actionable = [i for i in issues if i.severity != "info"][:3]
    if sev["fail"]:
        verdict = f"FIX {sev['fail']} gap(s) and {sev['warn']} warning(s)"
    elif sev["warn"]:
        verdict = f"FIX {sev['warn']} warning(s)"
    else:
        verdict = "PASS"
    return {
        "verdict": verdict,
        "feature_name": state.get("feature_name", ""),
        "feature_type": feature_type,
        "read": {"scenarios": len(scenarios), "counted": sum(by_category.values())},
        "scenario_count": len(scenarios),
        "by_category": dict(by_category),
        "by_priority": dict(by_priority),
        "recommended": recommended,
        "severity_counts": sev,
        "issues": [i.__dict__ for i in issues],
        "next_actions": [f"{i.category}: {i.fix}" for i in actionable],
    }


def render_text(r: dict[str, Any]) -> str:
    L = [f"# Test scenario coverage: {r['feature_name'] or '(unnamed feature)'}", "",
         f"Read {r['read']['scenarios']} scenario(s), {r['read']['counted']} with a known category. "
         f"Feature type: {r['feature_type']}. Ranges are an internal heuristic.", "",
         "| Category | Actual | Heuristic range |", "|---|---|---|"]
    for cat, (lo, hi) in r["recommended"].items():
        L.append(f"| {cat} | {r['by_category'].get(cat, 0)} | {lo}-{hi} |")
    for cat in ("localization", "cross_platform"):
        if r["by_category"].get(cat):
            L.append(f"| {cat} | {r['by_category'][cat]} | situational |")
    L += ["", "Priorities: " + (", ".join(f"{k} {v}" for k, v in sorted(r["by_priority"].items())) or "none"), ""]
    if r["issues"]:
        L.append("## Findings")
        for i in r["issues"]:
            L.append(f"- [{i['severity']}] {i['category']}: {i['message']}. Fix: {i['fix']}")
        L.append("")
    if r["next_actions"]:
        L.append("## Next actions")
        L += [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
        L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Audit test scenario coverage by category",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("file", nargs="?", help="JSON feature spec with scenarios")
    p.add_argument("--input", dest="input", help="same as the positional file")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="Write to file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.input or args.file
    if not path:
        print("error: no input file given (positional or --input)", file=sys.stderr)
        return 2
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(state, dict):
        print("error: top level must be a JSON object (see the schema in --help)", file=sys.stderr)
        return 2
    try:
        report = audit(state)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (args.json or args.format == "json") else render_text(report)
    if args.output:
        try:
            Path(args.output).write_text(out + "\n", encoding="utf-8")
        except OSError as e:
            print(f"error: cannot write output: {e}", file=sys.stderr)
            return 2
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if (report["severity_counts"]["fail"] or report["severity_counts"]["warn"]) else 0


if __name__ == "__main__":
    sys.exit(main())
