#!/usr/bin/env python3
"""
accessibility_auditor.py - audit an Apple-platform app's accessibility inventory.

Reads a JSON inventory (or stdin with --input -). Absent fields are reported as "not reported" and never
scored as failures or filled with defaults. Non-boolean flags or non-numeric touch targets are unusable input.

Usage:
    python3 scripts/accessibility_auditor.py --input assets/sample_a11y.json
    python3 scripts/accessibility_auditor.py --input assets/flawed_a11y.json --format json

Exit codes: 0 no fail/warn findings, 1 at least one fail or warn finding, 2 unusable input.

Input schema ("elements" is accepted as an alias for "interactive_elements"):
{"app_name": "Acme", "screens": [{"name": "Home",
  "interactive_elements": [{"name": "Compose", "type": "button|icon-button|image-button|custom|tab|toggle",
      "has_a11y_label": true, "has_a11y_hint": true, "has_a11y_traits": true, "touch_target_pt": 44}],
  "decorative_images_hidden_from_a11y": true, "voiceover_focus_order_validated": true,
  "color_only_state_indicators": false, "supports_dynamic_type": true, "max_dynamic_type_tested": true,
  "respects_reduce_motion": true, "respects_reduce_transparency": true,
  "supports_voice_control": true, "supports_switch_control": true}]}

Sources: Apple HIG Accessibility (labels, 44x44pt targets, Dynamic Type, Reduce Motion, not relying on
color alone). Hints, traits on custom elements, Reduce Transparency, Voice/Switch Control and severities
are this skill's heuristics, labelled so in the output.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HINT_TYPES = {"custom", "icon-button", "image-button"}
TRAIT_TYPES = {"custom", "tab", "toggle"}

# key, bad value, severity, category, source, message, fix
SCREEN_RULES = [
    ("color_only_state_indicators", True, "fail", "color", "HIG Accessibility (color)",
     "state is conveyed by color alone",
     "Pair each color state with an icon or text (e.g. checkmark.circle plus the word 'Done')."),
    ("supports_dynamic_type", False, "fail", "dynamic-type", "HIG Typography",
     "Dynamic Type is not supported",
     "Use text styles instead of fixed sizes and let containers grow (ScrollView, flexible stacks)."),
    ("max_dynamic_type_tested", False, "warn", "dynamic-type", "heuristic",
     "largest Dynamic Type size was not tested",
     "Run the screen at AX5 (Settings > Accessibility > Larger Text) and fix truncation and overlap."),
    ("respects_reduce_motion", False, "warn", "motion", "HIG Motion",
     "Reduce Motion is not respected",
     "Read @Environment(\\.accessibilityReduceMotion) and swap parallax or slide animations for a fade."),
    ("voiceover_focus_order_validated", False, "warn", "focus-order", "heuristic",
     "VoiceOver focus order was not validated",
     "Swipe through the screen with VoiceOver on; set accessibilitySortPriority where order is wrong."),
    ("decorative_images_hidden_from_a11y", False, "warn", "decorative-images", "heuristic",
     "decorative images are not hidden from VoiceOver",
     "Mark them .accessibilityHidden(true) or use Image(decorative:)."),
    ("respects_reduce_transparency", False, "info", "transparency", "heuristic",
     "Reduce Transparency is not respected",
     "Read accessibilityReduceTransparency and use opaque backgrounds when set."),
    ("supports_voice_control", False, "info", "voice-control", "heuristic",
     "Voice Control was not validated",
     "Say 'Show numbers' with Voice Control on and confirm every control is addressable by its label."),
    ("supports_switch_control", False, "info", "switch-control", "heuristic",
     "Switch Control was not validated",
     "Step through the screen with Switch Control and confirm every action is reachable."),
]
SCREEN_BOOLS = [r[0] for r in SCREEN_RULES]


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


def f(sev, screen, element, cat, source, msg, fix):
    return {"severity": sev, "screen": screen, "element": element, "category": cat,
            "source": source, "message": msg, "fix": fix}


def need_bool(where, d, key):
    if key in d and not isinstance(d[key], bool):
        raise BadInput(f'{where}: "{key}" must be true or false, got {d[key]!r}')


def check_element(sname, j, el):
    where = f'screen "{sname}" element #{j + 1}'
    if not isinstance(el, dict):
        raise BadInput(f"{where} is not an object")
    name = str(el.get("name") or f"element #{j + 1}")
    typ = str(el.get("type", "control"))
    for k in ("has_a11y_label", "has_a11y_hint", "has_a11y_traits"):
        need_bool(where, el, k)
    out, miss = [], []
    if "has_a11y_label" not in el:
        miss.append("has_a11y_label")
    elif not el["has_a11y_label"]:
        out.append(f("fail", sname, name, "label", "HIG Accessibility (labels)",
                     f'{typ} "{name}" has no accessibility label (has_a11y_label: false)',
                     f'Add .accessibilityLabel("{name}") describing the action, not the icon.'))
    if typ in HINT_TYPES:
        if "has_a11y_hint" not in el:
            miss.append("has_a11y_hint")
        elif not el["has_a11y_hint"]:
            out.append(f("warn", sname, name, "hint", "heuristic",
                         f'{typ} "{name}" has no accessibility hint (has_a11y_hint: false)',
                         f'Add .accessibilityHint("Opens ...") only if the result of the action is not obvious from the label.'))
    if typ in TRAIT_TYPES:
        if "has_a11y_traits" not in el:
            miss.append("has_a11y_traits")
        elif not el["has_a11y_traits"]:
            out.append(f("warn", sname, name, "traits", "heuristic",
                         f'{typ} "{name}" declares no traits (has_a11y_traits: false)',
                         "Add .accessibilityAddTraits(.isButton) or .isSelected / .isHeader to match its role."))
    if "touch_target_pt" in el:
        tt = el["touch_target_pt"]
        if isinstance(tt, bool) or not isinstance(tt, (int, float)) or tt <= 0:
            raise BadInput(f'{where}: touch_target_pt must be a positive number, got {tt!r}')
        if tt < 44:
            out.append(f("fail", sname, name, "touch-target", "HIG Accessibility (44x44pt minimum)",
                         f'touch target {tt:g}pt for "{name}" is below 44pt (touch_target_pt: {tt:g})',
                         "Enlarge the hit area to 44x44pt with .frame(minWidth: 44, minHeight: 44) and .contentShape(Rectangle())."))
    else:
        miss.append("touch_target_pt")
    return name, out, miss


def audit(state: dict) -> dict:
    findings, missing, names, n_el = [], {}, [], 0
    for i, s in enumerate(state["screens"]):
        if not isinstance(s, dict):
            raise BadInput(f"screens[{i}] is not an object")
        sname = str(s.get("name") or s.get("id") or f"screen #{i + 1}")
        if not any(k in s for k in SCREEN_BOOLS + ["interactive_elements", "elements"]):
            raise BadInput(f'screens[{i}] ("{sname}") has none of the recognised fields')
        names.append(sname)
        for k in SCREEN_BOOLS:
            need_bool(f'screens[{i}] ("{sname}")', s, k)
        if "interactive_elements" in s and "elements" in s:
            raise BadInput(f'screens[{i}] ("{sname}"): use either "interactive_elements" or "elements", not both')
        els = s.get("interactive_elements", s.get("elements", []))
        if not isinstance(els, list):
            raise BadInput(f'screens[{i}] ("{sname}"): interactive_elements must be a list')
        for j, el in enumerate(els):
            n_el += 1
            en, fs, ms = check_element(sname, j, el)
            findings += fs
            if ms:
                missing.setdefault(sname, []).append(f'{en}: {", ".join(ms)}')
        ms = []
        for key, bad, sev, cat, src, msg, fix in SCREEN_RULES:
            if key not in s:
                ms.append(key)
            elif s[key] is bad:
                findings.append(f(sev, sname, "(screen)", cat, src, f"{msg} ({key}: {json.dumps(s[key])})", fix))
        if ms:
            missing.setdefault(sname, []).insert(0, "screen: " + ", ".join(ms))
    counts = {"fail": 0, "warn": 0, "info": 0}
    for x in findings:
        counts[x["severity"]] += 1
    order = {"fail": 0, "warn": 1, "info": 2}
    findings.sort(key=lambda x: order[x["severity"]])
    actionable = counts["fail"] + counts["warn"]
    nxt, seen = [], set()
    for x in findings:
        if x["severity"] != "info" and x["category"] not in seen:
            seen.add(x["category"])
            nxt.append(f'{x["category"]}: {x["fix"]}')
    return {"app_name": state.get("app_name", ""), "screens_read": len(names), "elements_read": n_el,
            "counts": counts, "not_reported": missing, "findings": findings, "next_actions": nxt[:3],
            "verdict": "PASS" if actionable == 0 else f"FIX {actionable} issues"}


def render_text(r: dict) -> str:
    L = [f'Accessibility audit: {r["app_name"] or "(unnamed app)"} | screens read: {r["screens_read"]} | elements read: {r["elements_read"]}',
         f'fail {r["counts"]["fail"]} | warn {r["counts"]["warn"]} | info {r["counts"]["info"]} (info = unvalidated checks, not counted)', ""]
    for x in r["findings"]:
        L.append(f'[{x["severity"]}] {x["screen"]} / {x["element"]} / {x["category"]}: {x["message"]}  [{x["source"]}]')
        L.append(f'    fix: {x["fix"]}')
    if r["not_reported"]:
        L.append("")
        L.append("Not reported (not scored):")
        for n, ks in r["not_reported"].items():
            for k in ks:
                L.append(f"  {n} | {k}")
    if r["next_actions"]:
        L.append("")
        L.append("Next actions:")
        for k, a in enumerate(r["next_actions"], 1):
            L.append(f"  {k}. {a}")
    L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit Apple-platform accessibility state")
    p.add_argument("--input", required=True, help="JSON accessibility inventory, or - for stdin")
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
