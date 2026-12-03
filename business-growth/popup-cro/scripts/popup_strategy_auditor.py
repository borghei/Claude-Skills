#!/usr/bin/env python3
"""Popup Strategy Auditor - audit a popup inventory for frequency, targeting,
mobile, dark-pattern and consent problems.

Input: JSON file {"popups": [ {...}, ... ]}. Fields that are absent are reported
as "not set" findings; nothing is silently defaulted.

Usage:
    python popup_strategy_auditor.py popups.json
    python popup_strategy_auditor.py popups.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

VALID_FORMATS = ["center_modal", "slide_in", "top_bar", "bottom_bar",
                 "full_screen_overlay", "inline_expansion", "exit_intent_modal"]
VALID_TRIGGERS = ["exit_intent", "time_delay", "scroll_depth", "page_count",
                  "click_trigger", "inactivity", "entry"]
MOBILE_UNSAFE_FORMATS = ["full_screen_overlay"]
COMPLIANCE_REQUIREMENTS = {
    "gdpr": ["consent_checkbox", "privacy_link", "data_purpose"],
    "ccpa": ["do_not_sell_link", "privacy_policy"],
    "can_spam": ["unsubscribe_mechanism", "physical_address"],
}
SHAME_PHRASES = ["no, i don't want to", "no thanks, i prefer", "i don't need",
                 "i hate saving", "i'll pay full price", "i don't like saving",
                 "i don't want to save", "i like paying more"]

MIN_DELAY_S = 10        # heuristic
MIN_COOLDOWN_DAYS = 7   # heuristic
SRC_GOOGLE = "Google Search intrusive-interstitial guidance, 2017"
SRC_ICO = "heuristic"


class InputError(Exception):
    pass


def num(popup: dict, key: str, pid: str):
    """Return a number or None when absent; raise InputError on a non-number."""
    if key not in popup or popup[key] is None:
        return None
    v = popup[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise InputError(f"popup '{pid}': '{key}' must be a number, got {v!r}")
    return v


def f(pid, cat, sev, rule, found, fix, basis=SRC_ICO):
    return {"popup_id": pid, "category": cat, "severity": sev, "rule": rule,
            "found": found, "fix": fix, "basis": basis}


def audit_single_popup(popup: dict, index: int) -> list:
    out = []
    pid = str(popup.get("id", f"popup_{index}"))
    fmt = popup.get("format")
    trigger = popup.get("trigger")
    mobile = popup.get("show_on_mobile")

    if fmt is None:
        out.append(f(pid, "configuration", "warning", "format set",
                     "'format' not set", f"Set format to one of: {', '.join(VALID_FORMATS)}"))
    elif fmt not in VALID_FORMATS:
        out.append(f(pid, "configuration", "warning", "known format",
                     f"format = {fmt!r}", f"Use one of: {', '.join(VALID_FORMATS)}"))
    if trigger is None:
        out.append(f(pid, "configuration", "warning", "trigger set",
                     "'trigger' not set", f"Set trigger to one of: {', '.join(VALID_TRIGGERS)}"))
    elif trigger not in VALID_TRIGGERS:
        out.append(f(pid, "configuration", "warning", "known trigger",
                     f"trigger = {trigger!r}", f"Use one of: {', '.join(VALID_TRIGGERS)}"))
    if mobile is None:
        out.append(f(pid, "mobile", "warning", "show_on_mobile set",
                     "'show_on_mobile' not set (cannot check mobile safety)",
                     "Set show_on_mobile to true or false explicitly"))

    if fmt in MOBILE_UNSAFE_FORMATS and mobile is not False:
        out.append(f(pid, "mobile", "error", "no full-screen interstitials on mobile",
                     f"format = {fmt!r}, show_on_mobile = {mobile!r}",
                     "Set \"show_on_mobile\": false, or switch format to slide_in or bottom_bar",
                     SRC_GOOGLE))
    if trigger in ("exit_intent",) or fmt == "exit_intent_modal":
        if mobile is not False:
            out.append(f(pid, "mobile", "warning", "exit intent needs a mouse",
                         f"trigger = {trigger!r}, format = {fmt!r}, show_on_mobile = {mobile!r}",
                         "Set \"show_on_mobile\": false, or add a mobile trigger (scroll_depth 50-70% or inactivity)",
                         "mouse-leave detection does not exist on touch devices"))

    if trigger == "time_delay":
        delay = num(popup, "delay_seconds", pid)
        if delay is None:
            out.append(f(pid, "timing", "warning", "delay_seconds set",
                         "trigger = 'time_delay' but 'delay_seconds' not set",
                         f"Set \"delay_seconds\": 15 (range 15-30)"))
        elif delay < MIN_DELAY_S:
            out.append(f(pid, "timing", "warning", f"delay >= {MIN_DELAY_S}s",
                         f"delay_seconds = {delay}",
                         "Set \"delay_seconds\": 15 (range 15-30)"))

    cap = num(popup, "max_per_session", pid)
    if cap is None:
        out.append(f(pid, "frequency", "warning", "max_per_session set",
                     "'max_per_session' not set", 'Set "max_per_session": 1'))
    elif cap > 1:
        out.append(f(pid, "frequency", "warning", "max 1 impression per session",
                     f"max_per_session = {cap}", 'Set "max_per_session": 1'))

    cd = num(popup, "cooldown_days", pid)
    if cd is None:
        out.append(f(pid, "frequency", "warning", "cooldown_days set",
                     "'cooldown_days' not set",
                     f'Set "cooldown_days": {MIN_COOLDOWN_DAYS}'))
    elif cd < MIN_COOLDOWN_DAYS:
        out.append(f(pid, "frequency", "warning", f"cooldown >= {MIN_COOLDOWN_DAYS} days after dismissal",
                     f"cooldown_days = {cd}", f'Set "cooldown_days": {MIN_COOLDOWN_DAYS}'))

    if popup.get("exclude_converted_users") is not True:
        out.append(f(pid, "targeting", "error", "suppress converted users",
                     f"exclude_converted_users = {popup.get('exclude_converted_users', 'not set')!r}",
                     'Set "exclude_converted_users": true (suppress after subscribe/purchase/signup)'))
    if popup.get("exclude_checkout_flow") is not True:
        out.append(f(pid, "targeting", "error", "keep popups out of checkout",
                     f"exclude_checkout_flow = {popup.get('exclude_checkout_flow', 'not set')!r}",
                     'Set "exclude_checkout_flow": true and exclude /checkout and /cart/payment paths'))

    decline = popup.get("decline_text")
    if isinstance(decline, str):
        low = decline.lower()
        for ph in SHAME_PHRASES:
            if ph in low:
                out.append(f(pid, "dark_pattern", "error", "neutral decline text",
                             f"decline_text = {decline!r}",
                             "Replace with a neutral label: \"No thanks\", \"Maybe later\" or \"Not now\""))
                break
    if popup.get("close_button_visible") is False:
        out.append(f(pid, "dark_pattern", "error", "visible close control",
                     "close_button_visible = false",
                     'Set "close_button_visible": true with a 44x44px minimum touch target',
                     "WCAG 2.2 target size guidance (24px AA, 44px AAA); 44px is the common mobile standard"))

    if popup.get("captures_email") is True:
        regions = popup.get("target_regions") or []
        comp = popup.get("compliance") or {}
        if not isinstance(comp, dict):
            raise InputError(f"popup '{pid}': 'compliance' must be an object")
        scope = "target_regions not set, checking all regimes" if not regions else f"target_regions = {regions}"
        for region, reqs in COMPLIANCE_REQUIREMENTS.items():
            if regions and region not in regions:
                continue
            for req in reqs:
                if comp.get(req) is not True:
                    out.append(f(pid, "compliance", "error", f"{region.upper()}: {req.replace('_', ' ')}",
                                 f"compliance.{req} = {comp.get(req, 'not set')!r} ({scope})",
                                 f'Add {req.replace("_", " ")} to the form and set "compliance.{req}": true',
                                 f"{region.upper()} regulation (consult counsel for your case)"))
    return out


def check_conflicts(popups: list) -> list:
    out = []
    pages = {}
    for i, p in enumerate(popups):
        tp = p.get("target_pages") or ["all"]
        for page in tp:
            pages.setdefault(page, []).append(str(p.get("id", f"popup_{i}")))
    for page, ids in pages.items():
        if len(ids) > 2:
            out.append(f("system", "conflict", "warning", "max 2 popups per page",
                         f"page {page!r} has {len(ids)} popups: {', '.join(ids)}",
                         "Add a priority queue: legal popup first, then at most 1 marketing popup per session"))
    types = [p.get("type") for p in popups]
    if any(t != "cookie_consent" for t in types) and "cookie_consent" not in types:
        out.append(f("system", "compliance", "warning", "cookie consent present",
                     f"{len(popups)} popup(s), none with type 'cookie_consent'",
                     "Add a cookie_consent popup with highest priority if you serve EU/UK visitors"))
    return out


def audit_popups(data) -> dict:
    if not isinstance(data, dict) or "popups" not in data:
        raise InputError('expected a JSON object with a "popups" list')
    popups = data["popups"]
    if not isinstance(popups, list) or not popups:
        raise InputError('"popups" must be a non-empty list')
    for i, p in enumerate(popups):
        if not isinstance(p, dict):
            raise InputError(f"popups[{i}] must be an object, got {type(p).__name__}")
    issues = []
    for i, p in enumerate(popups):
        issues.extend(audit_single_popup(p, i))
    issues.extend(check_conflicts(popups))
    sev = {"error": 0, "warning": 0}
    cats = {}
    for it in issues:
        sev[it["severity"]] += 1
        cats[it["category"]] = cats.get(it["category"], 0) + 1
    order = sorted(issues, key=lambda x: (x["severity"] != "error",))
    nxt = []
    for it in order:
        a = f"{it['popup_id']}: {it['fix']}"
        if a not in nxt:
            nxt.append(a)
        if len(nxt) == 3:
            break
    return {
        "read": {"popups": len(popups)},
        "verdict": "PASS" if not issues else f"FIX {len(issues)} issues ({sev['error']} errors, {sev['warning']} warnings)",
        "summary": {"total_popups": len(popups), "total_issues": len(issues),
                    "errors": sev["error"], "warnings": sev["warning"], "by_category": cats},
        "issues": issues,
        "next_actions": nxt,
    }


def format_text(r: dict) -> str:
    L = [f"Popup audit: read {r['read']['popups']} popup(s)", ""]
    for it in r["issues"]:
        tag = "ERROR" if it["severity"] == "error" else "WARN "
        L.append(f"[{tag}] {it['popup_id']} / {it['category']}: {it['rule']}")
        L.append(f"    found: {it['found']}")
        L.append(f"    fix:   {it['fix']}")
        L.append(f"    basis: {it['basis']}")
    if r["next_actions"]:
        L += ["", "Next actions (ranked, errors first):"]
        L += [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description="Audit a popup inventory (JSON) for frequency, targeting, mobile, dark-pattern and consent problems.")
    ap.add_argument("input_file", nargs="?", help="JSON file with a \"popups\" list")
    ap.add_argument("--input", dest="input_opt", help="same as the positional path")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", dest="as_json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input_file
    try:
        if not path:
            raise InputError("no input file given")
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except FileNotFoundError:
            raise InputError(f"file not found: {path}")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise InputError(f"invalid JSON in {path}: {e}")
        except OSError as e:
            raise InputError(f"cannot read {path}: {e}")
        result = audit_popups(data)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    if a.format == "json" or a.as_json:
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result))
    sys.exit(0 if not result["issues"] else 1)


if __name__ == "__main__":
    main()
