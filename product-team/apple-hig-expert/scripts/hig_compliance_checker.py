#!/usr/bin/env python3
"""
hig_compliance_checker.py - audit a screen inventory against common Apple HIG rules.

Reads a JSON inventory (or stdin with --input -). Each screen carries true/false flags. A flag that is
absent is reported as "not reported" and is never scored as a failure. A flag with a non-boolean value is
unusable input.

Usage:
    python3 scripts/hig_compliance_checker.py --input assets/sample_screens.json
    python3 scripts/hig_compliance_checker.py --input assets/flawed_screens.json --format json

Exit codes: 0 no fail/warn findings, 1 at least one fail or warn finding, 2 unusable input.

Input schema:
{"app_name": "Acme", "platforms": ["iOS", "iPadOS"],
 "screens": [{"name": "Home", "navigation_type": "tab|push|sheet|fullscreen|custom",
   "uses_dynamic_type": true, "uses_semantic_colors": true, "respects_safe_area": true,
   "smallest_touch_target_pt": 44, "dark_mode_tested": true, "rtl_tested": true,
   "haptics_used": true, "uses_native_components": true, "custom_back_gesture": false,
   "hamburger_menu_on_iphone": false, "uses_sf_symbols": true, "blocks_system_gestures": false}]}

Rules come from Apple's Human Interface Guidelines (44x44pt minimum touch target, Dynamic Type, system
colors, safe areas, system gestures). Haptics, RTL, SF Symbols and the severity levels are this skill's
own heuristics, labelled "heuristic" in the output.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TOUCH_PLATFORMS = {"ios", "ipados"}

# key, finding_when (True/False value that is a problem), severity, category, source, message, fix
BOOL_RULES = [
    ("uses_dynamic_type", False, "fail", "typography", "HIG Typography",
     "Dynamic Type is not used",
     "Replace fixed font sizes with text styles (SwiftUI .font(.body), UIFont.preferredFont(forTextStyle: .body)) and test at the largest accessibility size."),
    ("uses_semantic_colors", False, "warn", "color", "HIG Color",
     "colors are not semantic",
     "Swap hex values for system colors (Color(.systemBackground), UIColor.label) or Asset Catalog colors with light and dark variants."),
    ("respects_safe_area", False, "fail", "layout", "HIG Layout",
     "safe area is not respected",
     "Remove ignoresSafeArea() on content (keep it for backgrounds only) and anchor to safeAreaLayoutGuide."),
    ("dark_mode_tested", False, "warn", "dark-mode", "HIG Dark Mode",
     "dark mode was not tested",
     "Run the screen in dark mode and Increase Contrast; fix any hardcoded colors found."),
    ("uses_native_components", False, "warn", "components", "HIG Components",
     "custom components used instead of native ones",
     "Replace custom controls with system equivalents (Toggle, Picker, NavigationStack) or re-verify labels, traits and focus on each custom one."),
    ("custom_back_gesture", True, "fail", "gestures", "HIG Navigation",
     "the back (edge-swipe) gesture is overridden",
     "Remove the custom gesture and use NavigationStack so interactivePopGestureRecognizer stays active."),
    ("blocks_system_gestures", True, "fail", "gestures", "HIG Gestures",
     "system gestures are blocked",
     "Stop intercepting edge swipes; if a game needs them, use defersSystemGestures(on:) rather than blocking."),
    ("rtl_tested", False, "info", "rtl", "heuristic",
     "right-to-left layout was not tested",
     "Switch the scheme to a right-to-left pseudolanguage and check leading/trailing alignment (matters only if you localize to Arabic or Hebrew)."),
    ("haptics_used", False, "info", "haptics", "heuristic",
     "no haptic feedback",
     "Add UIImpactFeedbackGenerator or .sensoryFeedback on key confirmations (optional polish)."),
    ("uses_sf_symbols", False, "info", "icons", "heuristic",
     "SF Symbols are not used",
     "Use Image(systemName:) where a symbol exists so icons scale with Dynamic Type (optional)."),
]
ALL_BOOL_KEYS = [r[0] for r in BOOL_RULES] + ["hamburger_menu_on_iphone"]
NAV_TYPES = {"tab", "push", "sheet", "fullscreen", "custom"}


class BadInput(Exception):
    pass


def load(path: str) -> dict:
    try:
        text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise BadInput(f"cannot read input: {e}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise BadInput(f"invalid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("screens"), list) or not data["screens"]:
        raise BadInput('expected an object with a non-empty "screens" list')
    return data


def f(sev, screen, cat, source, msg, fix):
    return {"severity": sev, "screen": screen, "category": cat, "source": source, "message": msg, "fix": fix}


def check_screen(i: int, s, platforms: set[str]):
    if not isinstance(s, dict):
        raise BadInput(f"screens[{i}] is not an object")
    name = str(s.get("name") or s.get("id") or f"screen #{i + 1}")
    known = [k for k in ALL_BOOL_KEYS + ["navigation_type", "smallest_touch_target_pt"] if k in s]
    if not known:
        raise BadInput(f'screens[{i}] ("{name}") has none of the recognised fields')
    findings, missing = [], []
    for key in ALL_BOOL_KEYS:
        if key in s and not isinstance(s[key], bool):
            raise BadInput(f'screens[{i}] ("{name}"): "{key}" must be true or false, got {s[key]!r}')
    for key, bad, sev, cat, src, msg, fix in BOOL_RULES:
        if key not in s:
            missing.append(key)
        elif s[key] is bad:
            findings.append(f(sev, name, cat, src, f'{msg} ({key}: {json.dumps(s[key])})', fix))
    if "navigation_type" in s:
        nav = s["navigation_type"]
        if nav not in NAV_TYPES:
            raise BadInput(f'screens[{i}] ("{name}"): navigation_type {nav!r} not one of {sorted(NAV_TYPES)}')
        if nav == "custom":
            findings.append(f("warn", name, "navigation", "HIG Navigation",
                              'custom navigation (navigation_type: "custom")',
                              "Use NavigationStack, TabView or NavigationSplitView; users already know how the system bars behave."))
    else:
        missing.append("navigation_type")
    if "smallest_touch_target_pt" in s:
        tt = s["smallest_touch_target_pt"]
        if isinstance(tt, bool) or not isinstance(tt, (int, float)) or tt <= 0:
            raise BadInput(f'screens[{i}] ("{name}"): smallest_touch_target_pt must be a positive number, got {tt!r}')
        if platforms & TOUCH_PLATFORMS and tt < 44:
            findings.append(f("fail", name, "touch-targets", "HIG Layout (44x44pt minimum)",
                              f"smallest touch target {tt:g}pt is below 44pt (smallest_touch_target_pt: {tt:g})",
                              f"Enlarge the hit area to 44x44pt (.frame(minWidth: 44, minHeight: 44) or contentShape) without changing the artwork."))
    else:
        missing.append("smallest_touch_target_pt")
    if "iOS" in {p for p in platforms} or "ios" in platforms:
        if "hamburger_menu_on_iphone" in s and s["hamburger_menu_on_iphone"]:
            findings.append(f("warn", name, "navigation", "HIG Tab bars",
                              "hamburger menu on iPhone (hamburger_menu_on_iphone: true)",
                              "Move top-level sections into a TabView tab bar (5 or fewer)."))
    return name, findings, missing


def audit(state: dict) -> dict:
    platforms = {str(p).lower() for p in (state.get("platforms") or ["ios"])}
    screens, findings, missing = [], [], {}
    for i, s in enumerate(state["screens"]):
        name, fs, ms = check_screen(i, s, platforms)
        findings += fs
        if ms:
            missing[name] = ms
        screens.append(name)
    counts = {"fail": 0, "warn": 0, "info": 0}
    for x in findings:
        counts[x["severity"]] += 1
    per = {n: sum(1 for x in findings if x["screen"] == n and x["severity"] != "info") for n in screens}
    order = {"fail": 0, "warn": 1, "info": 2}
    findings.sort(key=lambda x: order[x["severity"]])
    actionable = counts["fail"] + counts["warn"]
    nxt = []
    seen = set()
    for x in findings:
        if x["severity"] != "info" and x["category"] not in seen:
            seen.add(x["category"])
            nxt.append(f'{x["category"]}: {x["fix"]}')
    return {"app_name": state.get("app_name", ""), "platforms": sorted(platforms), "screens_read": len(screens),
            "counts": counts, "fail_or_warn_per_screen": per, "not_reported": missing,
            "findings": findings, "next_actions": nxt[:3],
            "verdict": "PASS" if actionable == 0 else f"FIX {actionable} issues"}


def render_text(r: dict) -> str:
    L = [f'HIG compliance: {r["app_name"] or "(unnamed app)"} | platforms: {", ".join(r["platforms"])} | screens read: {r["screens_read"]}',
         f'fail {r["counts"]["fail"]} | warn {r["counts"]["warn"]} | info {r["counts"]["info"]} (info = heuristic polish, not counted)', ""]
    for x in r["findings"]:
        L.append(f'[{x["severity"]}] {x["screen"]} / {x["category"]}: {x["message"]}  [{x["source"]}]')
        L.append(f'    fix: {x["fix"]}')
    if r["not_reported"]:
        L.append("")
        L.append("Not reported (not scored):")
        for n, ks in r["not_reported"].items():
            L.append(f'  {n}: {", ".join(ks)}')
    if r["next_actions"]:
        L.append("")
        L.append("Next actions:")
        for k, a in enumerate(r["next_actions"], 1):
            L.append(f"  {k}. {a}")
    L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit a screen inventory for HIG violations")
    p.add_argument("--input", required=True, help="JSON screen inventory, or - for stdin")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    try:
        report = audit(load(a.input))
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    fmt = "json" if a.json else a.format
    out = json.dumps(report, indent=2) if fmt == "json" else render_text(report)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
