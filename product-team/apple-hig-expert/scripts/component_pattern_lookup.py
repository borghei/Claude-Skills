#!/usr/bin/env python3
"""
component_pattern_lookup.py — Suggest Apple-platform component patterns
for a stated UX goal.

Given a goal description and target platform, returns the candidate
native components with use-cases, trade-offs, and platform notes.

Matches whole-word prefixes in the goal against a fixed keyword table; there is no fallback. A goal with
no recognised keyword exits 2 (listing the vocabulary), and a match that does not exist on the requested
platform exits 1 and says which platforms do have it. Pattern facts follow Apple's Human Interface
Guidelines; the trade-offs are summaries, not quotations.

Usage:
    python3 scripts/component_pattern_lookup.py --platform ios --goal "show options without leaving context"
    python3 scripts/component_pattern_lookup.py --platform ipados --goal "browse hierarchical content" --format json

Exit codes: 0 at least one pattern matched on the platform, 1 matched only on other platforms,
2 unusable input (empty goal or no recognised keyword).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from dataclasses import dataclass
from typing import Any


@dataclass
class Pattern:
    name: str
    use_cases: list[str]
    trade_offs: str
    platforms: list[str]
    notes: dict[str, str]


PATTERNS: list[Pattern] = [
    Pattern(
        name="Tab Bar",
        use_cases=["top-level navigation between sections", "primary section switching"],
        trade_offs="Visible always; limits to ~5 sections; consumes vertical space",
        platforms=["ios", "ipados", "tvos", "visionos", "watchos"],
        notes={
            "watchos": "watchOS 10+: vertical-paging TabView (.tabViewStyle(.verticalPage)); keep to a few tabs",
            "ios": "Bottom; persistent across nav stack pushes",
            "ipados": "Sidebar usually preferred at large widths",
        },
    ),
    Pattern(
        name="Sidebar (NavigationSplitView)",
        use_cases=["browsable hierarchy", "primary nav with persistent secondary"],
        trade_offs="Requires width; collapses on compact",
        platforms=["ipados", "macos", "visionos"],
        notes={
            "ipados": "Collapses to nav stack on compact width",
            "macos": "Resizable; user can collapse",
            "visionos": "Familiar pattern adapted to spatial",
        },
    ),
    Pattern(
        name="Navigation Stack (push)",
        use_cases=["hierarchical drill-in", "master-detail flows"],
        trade_offs="Deep stacks become hard to navigate; preserves back gesture",
        platforms=["ios", "ipados", "tvos", "watchos"],
        notes={"ios": "Don't override back gesture; users rely on it",
               "watchos": "NavigationStack is available from watchOS 9"},
    ),
    Pattern(
        name="Sheet",
        use_cases=["modal task", "secondary task without losing primary context"],
        trade_offs="Detents (medium/large) on iOS; swipe-to-dismiss expected",
        platforms=["ios", "ipados", "macos", "visionos"],
        notes={"ios": "Detents added in iOS 16+; default is large"},
    ),
    Pattern(
        name="Full-Screen Cover",
        use_cases=["immersive task", "distinct mode", "onboarding flow"],
        trade_offs="No surrounding context; explicit close required",
        platforms=["ios", "ipados"],
        notes={},
    ),
    Pattern(
        name="Popover",
        use_cases=["context-anchored options", "brief secondary content"],
        trade_offs="On iPhone (compact width) auto-becomes a sheet",
        platforms=["ios", "ipados", "macos"],
        notes={
            "ios": "Becomes a sheet on iPhone; design for both",
            "ipados": "Anchored to source view",
        },
    ),
    Pattern(
        name="Menu (Button)",
        use_cases=["hidden options on a row or button", "compact secondary actions"],
        trade_offs="Discoverability lower than visible button group",
        platforms=["ios", "ipados", "macos", "visionos"],
        notes={"all": "Use system menu; supports SF Symbols + nested menus"},
    ),
    Pattern(
        name="Action Sheet (Confirmation Dialog)",
        use_cases=["destructive choice", "complex multi-option pick"],
        trade_offs="Modal; should be reserved for cases requiring confirmation",
        platforms=["ios", "ipados"],
        notes={"ios": "Use sparingly; menu is often better for non-destructive"},
    ),
    Pattern(
        name="Inspector",
        use_cases=["persistent secondary content", "properties / metadata pane"],
        trade_offs="Requires room; not ideal on iPhone",
        platforms=["ipados", "macos"],
        notes={"ipados": "iPadOS 17+; user can collapse"},
    ),
    Pattern(
        name="Toolbar",
        use_cases=["primary actions on current context", "view options"],
        trade_offs="Limited space; align leading vs trailing carefully",
        platforms=["ios", "ipados", "macos"],
        notes={"macos": "Customizable by user; place key actions here"},
    ),
    Pattern(
        name="List",
        use_cases=["scrollable rows", "settings", "drill-in hierarchy"],
        trade_offs="Standard but heavy visual; LazyVStack lighter",
        platforms=["ios", "ipados", "macos", "tvos"],
        notes={"all": "Built-in swipe actions, selection, accessibility"},
    ),
    Pattern(
        name="LazyVGrid / LazyHGrid",
        use_cases=["2D layout of items", "photo grids", "card layouts"],
        trade_offs="Less affordance for swipe actions",
        platforms=["ios", "ipados", "macos", "visionos"],
        notes={},
    ),
    Pattern(
        name="Searchable Modifier",
        use_cases=["search bar in navigation", "filtering content"],
        trade_offs="Standard search UX; place at expected location",
        platforms=["ios", "ipados", "macos"],
        notes={"all": "Use scopes for category-filtering"},
    ),
    Pattern(
        name="ShareLink",
        use_cases=["share content with system share sheet"],
        trade_offs="System sheet only — accept all extensions",
        platforms=["ios", "ipados", "macos", "visionos"],
        notes={"all": "Don't build custom sharing"},
    ),
    Pattern(
        name="Widget (Home Screen / Lock Screen / Standby)",
        use_cases=["glanceable info", "quick entry to deep link"],
        trade_offs="Strict size + content limits; battery-conscious",
        platforms=["ios", "ipados", "macos", "watchos"],
        notes={
            "ios": "Multiple sizes; Lock Screen widgets in iOS 16+",
            "watchos": "Smart Stack in watchOS 10+",
        },
    ),
    Pattern(
        name="Complication",
        use_cases=["watch face data point", "always-glanceable info"],
        trade_offs="Highly constrained content; battery- and update-rate-bounded",
        platforms=["watchos"],
        notes={},
    ),
    Pattern(
        name="Live Activity",
        use_cases=["ongoing event status", "Dynamic Island and Lock Screen"],
        trade_offs="Update budget per hour; strict content + size limits",
        platforms=["ios"],
        notes={"ios": "iOS 16.1+; Dynamic Island on supported iPhones"},
    ),
    Pattern(
        name="App Intent",
        use_cases=["expose actions to Shortcuts / Siri / Spotlight / Apple Intelligence"],
        trade_offs="Requires careful intent design; tested across surfaces",
        platforms=["ios", "ipados", "macos", "watchos"],
        notes={"all": "Critical for power users + ecosystem integration"},
    ),
    Pattern(
        name="Volume (visionOS)",
        use_cases=["3D bounded object", "model viewer"],
        trade_offs="Spatial-only; users must position",
        platforms=["visionos"],
        notes={},
    ),
    Pattern(
        name="Immersive Space (visionOS)",
        use_cases=["full-environment content", "VR-like experience"],
        trade_offs="Maximum immersion; lower user agency over space",
        platforms=["visionos"],
        notes={},
    ),
]


GOAL_KEYWORDS = {
    "option": ["Menu (Button)", "Popover", "Action Sheet (Confirmation Dialog)", "Sheet"],
    "navigat": ["Tab Bar", "Sidebar (NavigationSplitView)", "Navigation Stack (push)"],
    "hierarch": ["Navigation Stack (push)", "Sidebar (NavigationSplitView)", "List"],
    "search": ["Searchable Modifier"],
    "filter": ["Searchable Modifier"],
    "modal": ["Sheet", "Full-Screen Cover", "Action Sheet (Confirmation Dialog)"],
    "share": ["ShareLink"],
    "context": ["Popover", "Menu (Button)", "Inspector"],
    "without leaving": ["Popover", "Sheet", "Menu (Button)"],
    "glance": ["Widget (Home Screen / Lock Screen / Standby)", "Complication", "Live Activity"],
    "list": ["List", "LazyVGrid / LazyHGrid"],
    "grid": ["LazyVGrid / LazyHGrid"],
    "watch": ["Complication", "Widget (Home Screen / Lock Screen / Standby)"],
    "shortcut": ["App Intent"],
    "siri": ["App Intent"],
    "tab": ["Tab Bar", "Sidebar (NavigationSplitView)"],
    "sidebar": ["Sidebar (NavigationSplitView)"],
    "browse": ["Sidebar (NavigationSplitView)", "List"],
    "immersive": ["Full-Screen Cover", "Immersive Space (visionOS)"],
    "spatial": ["Volume (visionOS)", "Immersive Space (visionOS)"],
    "3d": ["Volume (visionOS)", "Immersive Space (visionOS)"],
    "live": ["Live Activity"],
    "dynamic island": ["Live Activity"],
    "ongoing": ["Live Activity"],
    "delete": ["Action Sheet (Confirmation Dialog)", "Menu (Button)"],
    "confirm": ["Action Sheet (Confirmation Dialog)"],
    "destructive": ["Action Sheet (Confirmation Dialog)"],
    "inspector": ["Inspector"],
    "toolbar": ["Toolbar"],
    "complication": ["Complication"],
    "widget": ["Widget (Home Screen / Lock Screen / Standby)"],
}


def lookup(goal: str, platform: str):
    """Return (matched keywords, [(pattern, on_platform)]) ranked by keyword hits."""
    g = goal.lower()
    hits: dict[str, int] = {}
    keywords = []
    for kw, names in GOAL_KEYWORDS.items():
        if re.search(r"(?<![a-z0-9])" + re.escape(kw), g):
            keywords.append(kw)
            for n in names:
                hits[n] = hits.get(n, 0) + 1
    ranked = sorted(hits, key=lambda n: -hits[n])
    by_name = {p.name: p for p in PATTERNS}
    return keywords, [(by_name[n], platform in by_name[n].platforms, hits[n]) for n in ranked]


def build(goal: str, platform: str) -> dict:
    keywords, found = lookup(goal, platform)
    on = [(p, h) for p, ok, h in found if ok]
    off = [p for p, ok, _ in found if not ok]
    return {
        "platform": platform, "goal": goal, "matched_keywords": keywords,
        "patterns": [{"name": p.name, "keyword_hits": h, "use_cases": p.use_cases, "trade_offs": p.trade_offs,
                      "platforms": p.platforms,
                      "platform_note": p.notes.get(platform) or p.notes.get("all", "")} for p, h in on],
        "not_on_platform": [{"name": p.name, "available_on": p.platforms} for p in off],
        "verdict": (f"MATCH: {len(on)} pattern(s) for {platform}" if on else
                    f"NO MATCH on {platform}: matched patterns exist only on other platforms"),
    }


def render_text(r: dict) -> str:
    L = [f'Component patterns | platform: {r["platform"]} | goal: "{r["goal"]}"',
         f'matched keywords: {", ".join(r["matched_keywords"])}', ""]
    for p in r["patterns"]:
        L.append(f'## {p["name"]}  (keyword hits: {p["keyword_hits"]}; platforms: {", ".join(p["platforms"])})')
        L.append("  use for: " + "; ".join(p["use_cases"]))
        L.append(f'  trade-offs: {p["trade_offs"]}')
        if p["platform_note"]:
            L.append(f'  note for {r["platform"]}: {p["platform_note"]}')
        L.append("")
    for p in r["not_on_platform"]:
        L.append(f'Not on {r["platform"]}: {p["name"]} (available on {", ".join(p["available_on"])})')
    if r["patterns"]:
        L.append(f'Next: start with "{r["patterns"][0]["name"]}"; check the trade-offs against your screen before committing.')
    L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


class OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def main() -> int:
    ap = OneLineParser(description="Look up Apple-platform component patterns for a stated goal")
    ap.add_argument("--platform", required=True, choices=["ios", "ipados", "macos", "watchos", "tvos", "visionos"])
    ap.add_argument("--goal", required=True, help="UX goal description")
    ap.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write to file instead of stdout")
    a = ap.parse_args()
    if not a.goal.strip():
        print("error: --goal is empty", file=sys.stderr)
        return 2
    r = build(a.goal, a.platform)
    if not r["matched_keywords"]:
        print("error: no recognised keyword in goal. Try words such as: " + ", ".join(sorted(GOAL_KEYWORDS)),
              file=sys.stderr)
        return 2
    out = json.dumps(r, indent=2) if a.json or a.format == "json" else render_text(r)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if r["patterns"] else 1


if __name__ == "__main__":
    sys.exit(main())
