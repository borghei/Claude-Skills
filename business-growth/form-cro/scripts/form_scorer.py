#!/usr/bin/env python3
"""Form Scorer: audit a form configuration against form-CRO rules.

Reads a JSON form description, reports every rule the form breaks with the
quoted value, the rule, the threshold and a concrete fix. Items the file does
not declare are listed as "not declared", never scored as pass or fail.

Usage:
    python3 form_scorer.py form.json
    python3 form_scorer.py --input form.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
Thresholds are internal heuristics (not measured data) unless a source is named.
"""
import argparse
import json
import sys

ENRICHABLE = {"company", "company_size", "industry", "job_title", "website", "country"}
HIGH_FRICTION = {"phone", "budget"}
KNOWN_TYPES = {"email", "first_name", "last_name", "full_name", "phone", "company", "company_size",
               "job_title", "industry", "message", "textarea", "budget", "website", "country",
               "dropdown", "checkbox", "radio", "custom"}
GENERIC_CTA = {"submit", "send", "go", "click here", "enter", "continue", "ok"}
CTA_REWRITE = {"demo": "Book My Demo", "contact": "Talk to Sales", "checkout": "Complete My Order",
               "application": "Submit My Application", "lead_capture": "Get My Free Guide"}
MOBILE_CHECKS = [
    ("mobile_optimized", "Mobile-optimized layout", "Make the form responsive and test it at 375px width."),
    ("single_column", "Single-column layout", "Stack fields in one column; multi-column forms break on narrow screens."),
    ("keyboard_types", "Correct keyboard types", 'Set type="email" / type="tel" / inputmode="numeric" so phones show the right keyboard.'),
    ("touch_targets_44px", "44px touch targets", "Give inputs and the button at least 44x44px (WCAG 2.5.5 target size, 2018)."),
]


class Unusable(Exception):
    pass


def load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError as e:
        raise Unusable(f"cannot read {path}: {e.strerror}")
    if not text.strip():
        raise Unusable(f"{path} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise Unusable(f"{path} is not valid JSON: {e}")


def audit(data):
    if not isinstance(data, dict) or not isinstance(data.get("form"), dict):
        raise Unusable('expected a JSON object with a "form" object')
    form = data["form"]
    fields = form.get("fields")
    if not isinstance(fields, list) or not fields:
        raise Unusable('"form.fields" must be a non-empty list')
    parsed, skipped = [], []
    for i, f in enumerate(fields):
        if isinstance(f, dict) and isinstance(f.get("type"), str):
            parsed.append(f)
        else:
            skipped.append(f"fields[{i}]")
    if not parsed:
        raise Unusable('no field has a string "type"')

    findings, not_declared = [], []

    def add(area, quote, rule, fix, sev="HIGH"):
        findings.append({"severity": sev, "area": area, "quote": quote, "rule": rule, "fix": fix})

    required = [f for f in parsed if f.get("required", True)]
    for f in parsed:
        t = f["type"].lower()
        label = f.get("label", t)
        req = f.get("required", True)
        if t not in KNOWN_TYPES:
            add("Field", f'type "{f["type"]}"', "unrecognised field type, treated as custom",
                f'use one of: {", ".join(sorted(KNOWN_TYPES))}', "LOW")
        if t in ENRICHABLE and req:
            add("Field", f'"{label}" ({t}, required)',
                "enrichable data should not be asked up front (heuristic)",
                f'remove "{label}" and fill it from enrichment after submit, or set required=false')
        elif t in HIGH_FRICTION and req:
            add("Field", f'"{label}" ({t}, required)',
                "high-friction field (heuristic)",
                f'set "{label}" optional, or ask for it on a second step after the email is captured')

    n = len(required)
    multi = form.get("multi_step")
    if n > 5 and multi is False:
        add("Structure", f"{n} required fields, multi_step=false",
            "more than 5 required fields on one step (heuristic)",
            "split into 2 steps: email + one qualifier first, the rest second; or cut to 5 required fields",
            "MEDIUM")
    elif n > 5 and multi is None:
        not_declared.append("multi_step (form has %d required fields)" % n)
    if n <= 5 and multi is True:
        add("Structure", f"{n} required fields, multi_step=true",
            "multi-step adds clicks without reducing a short form (heuristic)",
            "use a single step", "LOW")

    cta = form.get("cta")
    if not isinstance(cta, dict) or not isinstance(cta.get("text"), str) or not cta["text"].strip():
        not_declared.append("cta.text")
    else:
        text = cta["text"].strip()
        words = len(text.split())
        rewrite = CTA_REWRITE.get(str(form.get("type", "lead_capture")), "Get My Free Guide")
        if text.lower().rstrip("!.") in GENERIC_CTA:
            add("CTA", f'"{text}"', "generic button text names no outcome",
                f'rewrite as "{rewrite}" (first person, states what the visitor gets)')
        elif words > 5:
            add("CTA", f'"{text}" ({words} words)', "button text over 5 words (heuristic)",
                "cut to 2-4 words that name the outcome", "MEDIUM")
        if "high_contrast" in cta and cta["high_contrast"] is False:
            add("CTA", "high_contrast=false", "button must stand out from the page (WCAG 1.4.11 needs 3:1 non-text contrast)",
                "use a button colour with at least 3:1 contrast against its background", "MEDIUM")
        elif "high_contrast" not in cta:
            not_declared.append("cta.high_contrast")

    for key, name, fix in MOBILE_CHECKS:
        if key not in form:
            not_declared.append(key)
        elif form[key] is False:
            add("Mobile", f"{key}=false", f"{name} expected", fix)

    ts = form.get("trust_signals")
    if ts is None:
        not_declared.append("trust_signals")
    elif not ts:
        add("Trust", "trust_signals=[]", "no reassurance next to the form (heuristic)",
            'add one line under the button, e.g. "No spam. Unsubscribe any time." plus a privacy-policy link', "MEDIUM")

    for key, fix in (("inline_validation", "validate each field on blur and show the error under the field"),
                     ("error_messages_inline", "show the error text beside the field, not in a banner at the top")):
        if key not in form:
            not_declared.append(key)
        elif form[key] is False:
            add("Validation", f"{key}=false", "errors should appear at the field that caused them", fix, "MEDIUM")

    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda x: order[x["severity"]])
    return {
        "form_type": form.get("type", "not declared"),
        "read": {"fields_parsed": len(parsed), "fields_skipped": skipped, "required_fields": n},
        "not_declared": not_declared,
        "findings": findings,
        "next_actions": [f"{x['area']}: {x['fix']}" for x in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def render(r):
    out = [f"Form type: {r['form_type']}",
           f"Read: {r['read']['fields_parsed']} fields ({r['read']['required_fields']} required)"
           + (f"; skipped {', '.join(r['read']['fields_skipped'])} (no string type)" if r["read"]["fields_skipped"] else "")]
    if r["not_declared"]:
        out.append("Not declared (not scored): " + ", ".join(r["not_declared"]))
    for f in r["findings"]:
        out += ["", f"[{f['severity']}] {f['area']}: {f['quote']}", f"  rule: {f['rule']}", f"  fix:  {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Audit a form configuration (JSON) against form-CRO rules.")
    p.add_argument("input_file", nargs="?", help="JSON file with a top-level 'form' object")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input_file
    if not path:
        print("BLOCKED: no input file given", file=sys.stderr)
        return 2
    try:
        r = audit(load(path))
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
