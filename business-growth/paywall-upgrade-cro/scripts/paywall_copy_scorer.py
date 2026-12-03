#!/usr/bin/env python3
"""Paywall Copy Checker - check paywall screen copy against conversion and dark-pattern rules.

Reads a JSON object describing one paywall screen and reports findings, each quoting the
offending text with a rewrite. Rules are internal heuristics (stated in each finding), not
measured benchmarks. No numeric score: a score built from these rules cannot be validated.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 paywall_copy_scorer.py copy.json
    python3 paywall_copy_scorer.py copy.json --format json
    cat copy.json | python3 paywall_copy_scorer.py -
"""

import argparse
import json
import re
import sys

FIELDS = ["headline", "benefits", "cta", "social_proof", "escape_hatch", "price_display"]
FLAGS = ["close_button_visible", "has_countdown_timer", "countdown_is_genuine", "pre_selected_most_expensive"]

SHAME = re.compile(
    r"\b(no,?\s+i\s+(don'?t|do not|hate|want to miss|prefer)|i\s+(don'?t|do not)\s+(need|like|want)|"
    r"i'?ll\s+pay\s+full\s+price|i\s+hate\s+saving|i'?m\s+not\s+(interested\s+in\s+)?(growing|saving))",
    re.I)
OUTCOME_WORDS = {"save", "saves", "unlock", "unlimited", "faster", "increase", "reduce", "automate",
                 "grow", "get", "export", "share", "track", "remove", "keep", "never", "double", "cut"}
FEATURE_PHRASES = ["includes", "comes with", "features", "has a", "has an", "access to"]
GENERIC_HEADLINES = ["upgrade now", "go premium", "buy now", "subscribe", "upgrade to pro"]
WEAK_CTA = re.compile(r"^(submit|click here|buy now|purchase|pay|ok|continue)\b", re.I)
NEUTRAL_DECLINE = ["not now", "maybe later", "no thanks", "skip", "remind me", "close", "later"]
SEVERITY_ORDER = {"error": 0, "warn": 1}


class InputError(Exception):
    pass


def words(text):
    return re.findall(r"[A-Za-z0-9$%'+-]+", text)


def has_word(text, vocab):
    return any(w.lower().strip("'") in vocab for w in words(text))


def add(findings, field, severity, quote, rule, fix):
    findings.append({"field": field, "severity": severity, "quote": quote, "rule": rule, "fix": fix})


def check(data):
    f = []
    benefits = data.get("benefits") or []
    first_benefit = benefits[0] if benefits else "<outcome the user gets>"
    gated = data.get("feature") or "<gated feature>"
    plan = data.get("plan") or "Pro"

    h = data.get("headline")
    if not h:
        add(f, "headline", "error", "(missing)", "A paywall needs a headline (heuristic)",
            f'Add: "Unlock {gated} to {first_benefit}"')
    else:
        n = len(words(h))
        low = h.lower()
        if not 4 <= n <= 12:
            add(f, "headline", "warn", h, f"{n} words; target 4-12 (heuristic)",
                f'Rewrite to one short line, e.g. "Unlock {gated} to {first_benefit}"')
        if any(g in low for g in GENERIC_HEADLINES):
            add(f, "headline", "warn", h, "Generic headline names no value (heuristic)",
                f'Name the value: "Unlock {gated} to {first_benefit}"')
        elif not (has_word(h, OUTCOME_WORDS) or re.search(r"\d", h)):
            add(f, "headline", "warn", h, "No outcome verb or number in the headline (heuristic)",
                f'Lead with the outcome: "Unlock {gated} to {first_benefit}"')

    if not benefits:
        add(f, "benefits", "error", "(missing)", "List 3-5 benefits (heuristic)",
            "Add 3 outcome-led lines, e.g. \"Save 5 hours a week on reports\"")
    else:
        if not 3 <= len(benefits) <= 5:
            add(f, "benefits", "warn", f"{len(benefits)} benefits listed", "Target 3-5 benefits for scanning (heuristic)",
                "Cut to the 3 strongest outcomes" if len(benefits) > 5 else "Add outcome lines until there are 3")
        for b in benefits:
            low = b.lower()
            if any(p in low for p in FEATURE_PHRASES) and not re.search(r"\d", b):
                add(f, "benefits", "warn", b, "Reads as a feature, not an outcome (heuristic)",
                    f'Rewrite as the result: "Save <N> hours a week with {b.lower().rstrip(".")}"')
            elif not (re.search(r"\d", b) or has_word(b, OUTCOME_WORDS)):
                add(f, "benefits", "warn", b, "Vague: no number or outcome verb (heuristic)",
                    f'Make it concrete: "Get {b.lower().rstrip(".")} - <N> <unit> faster"')

    c = data.get("cta")
    if not c:
        add(f, "cta", "error", "(missing)", "Every paywall needs a primary button",
            f'Add: "Start {plan} Plan"')
    else:
        n = len(words(c))
        if WEAK_CTA.search(c):
            add(f, "cta", "warn", c, "Weak verb: names no plan or outcome (heuristic)", f'Use "Start {plan} Plan"')
        elif not re.search(r"\b(pro|premium|plan|trial|free|unlimited|team|plus)\b", c, re.I):
            add(f, "cta", "warn", c, "CTA does not name the plan or what the user gets (heuristic)",
                f'Use "Start {plan} Plan"')
        if not 2 <= n <= 5:
            add(f, "cta", "warn", c, f"{n} words; target 2-5 (heuristic)", f'Use "Start {plan} Plan"')

    sp = data.get("social_proof")
    if not sp:
        add(f, "social_proof", "warn", "(missing)", "No social proof (heuristic). Only add a claim that is true",
            'Add a verified line, e.g. "Used by <N> teams" with the real count')
    elif not re.search(r"\d", sp):
        add(f, "social_proof", "warn", sp, "Social proof has no number (heuristic)",
            'Replace with a real figure: "Used by <N> teams" (must be true and current)')

    e = data.get("escape_hatch")
    if not e:
        add(f, "escape_hatch", "error", "(missing)", "A dismiss option is required; hiding it is a dark pattern",
            'Add a visible secondary action: "Not now"')
    else:
        if SHAME.search(e):
            add(f, "escape_hatch", "error", e, "Shame language in the decline text (dark pattern)",
                'Replace with "Not now" or "Maybe later"')
        elif not any(o in e.lower() for o in NEUTRAL_DECLINE):
            add(f, "escape_hatch", "warn", e, "Decline text is not plainly neutral (heuristic)",
                'Use "Not now" or "Maybe later"')
        if len(words(e)) > 4:
            add(f, "escape_hatch", "warn", e, f"{len(words(e))} words; keep decline text to 4 or fewer (heuristic)",
                'Use "Not now"')

    p = data.get("price_display")
    if not p:
        add(f, "price_display", "error", "(missing)", "Price must be shown before the CTA",
            'Add: "$<amount>/month, billed monthly" with the real price')
    else:
        if not re.search(r"[$€£]\s?\d|\d\s?(usd|eur|gbp)", p, re.I):
            add(f, "price_display", "error", p, "No amount shown", f'Show the amount: "$<amount>/month" ({p!r} has none)')
        if not re.search(r"month|/mo|year|/yr|annual|week", p, re.I):
            add(f, "price_display", "warn", p, "No billing period", 'Append the period: "per month, billed monthly"')

    if data.get("close_button_visible") is False:
        add(f, "close_button_visible", "error", "close_button_visible: false", "Hidden close button (dark pattern)",
            "Set close_button_visible to true and show an X in the top corner")
    if data.get("has_countdown_timer") and data.get("countdown_is_genuine") is not True:
        add(f, "has_countdown_timer", "error", f"countdown_is_genuine: {data.get('countdown_is_genuine')}",
            "Countdown not confirmed as tied to a real deadline (fake urgency)",
            "Remove the timer, or tie it to a server-side offer expiry and set countdown_is_genuine to true")
    if data.get("pre_selected_most_expensive"):
        add(f, "pre_selected_most_expensive", "warn", "pre_selected_most_expensive: true",
            "Most expensive plan pre-selected (heuristic: can read as manipulative)",
            "Pre-select the plan you would recommend to this user and say why")
    return f


def load(path):
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with fields like headline, cta, benefits")
    if not any(k in data for k in FIELDS):
        raise InputError("none of the expected fields found: " + ", ".join(FIELDS))
    for k in FIELDS:
        if k == "benefits":
            if k in data and not (isinstance(data[k], list) and all(isinstance(x, str) for x in data[k])):
                raise InputError("benefits must be a list of strings")
        elif k in data and not isinstance(data[k], str):
            raise InputError(f"{k} must be a string")
    return data


def build(data):
    findings = check(data)
    findings.sort(key=lambda x: SEVERITY_ORDER[x["severity"]])
    present = [k for k in FIELDS if data.get(k)]
    missing = [k for k in FIELDS if not data.get(k)]
    n = len(findings)
    return {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "read": {"fields_present": present, "fields_missing": missing},
        "findings": findings,
        "next_actions": [f"{x['field']}: {x['fix']}" for x in findings[:3]],
        "note": "Rules are internal heuristics, not measured benchmarks; confirm with an A/B test.",
    }


def render(r):
    out = ["Paywall copy check", f"Read: {', '.join(r['read']['fields_present']) or 'nothing'}"]
    if r["read"]["fields_missing"]:
        out.append(f"Missing: {', '.join(r['read']['fields_missing'])}")
    for x in r["findings"]:
        out += ["", f"[{x['severity'].upper()}] {x['field']}: {x['quote']}", f"  Rule: {x['rule']}", f"  Fix: {x['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions (highest impact first):"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["note"], r["verdict"]]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser(description="Check paywall screen copy (JSON) for conversion and dark-pattern issues.")
    ap.add_argument("input_file", help="JSON file with headline, benefits, cta, social_proof, escape_hatch, price_display ('-' for stdin)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        data = load(a.input_file)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    r = build(data)
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
