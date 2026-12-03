#!/usr/bin/env python3
"""Signup Flow Checker - check a signup flow description against conversion practices.

Every check runs only on a key you supplied. Keys that are missing are listed as
"not provided" and are never scored or filled with a default. There is no 0-100
score: the verdict is the list of failed checks, each with the value found, the
rule and the fix.

Usage:
    python3 signup_flow_scorer.py flow.json
    python3 signup_flow_scorer.py flow.json --format json

Exit codes: 0 no failed checks, 1 failed checks, 2 unusable input.
"""

import argparse
import json
import sys

SECTIONS = ("authentication", "flow_structure", "mobile", "error_handling",
            "post_submit", "security_ux")
VERIFY_OK = ("none", "deferred", "gate_specific_features")

# (section, key, message, fix, source). All are boolean "must be true" checks.
# source: published guideline, or "heuristic" for this library's own rule of thumb.
BOOL_CHECKS = [
    ("authentication", "sso_above_email_form", "SSO buttons sit below the email form",
     "Move the SSO buttons above the email fields with an 'or' divider.", "heuristic"),
    ("authentication", "branded_sso_buttons", "SSO buttons are not the provider's branded style",
     "Use the official button artwork and wording ('Continue with Google', 'Sign in with Apple').",
     "Google, Apple and Microsoft sign-in branding guidelines"),
    ("flow_structure", "account_creation_first_step", "Account creation is not step 1",
     "Make email + password (or SSO) the first screen; move everything else after it.", "heuristic"),
    ("mobile", "single_column_layout", "Mobile layout is not single-column",
     "Stack fields in one column below 600px; remove side-by-side fields.", "heuristic"),
    ("mobile", "min_touch_target_44px", "Touch targets are under 44px",
     "Set inputs and buttons to min-height: 44px.", "Apple Human Interface Guidelines (44pt)"),
    ("mobile", "appropriate_keyboard_types", "Inputs do not request the right mobile keyboard",
     'Use type="email", type="tel", type="password" and inputmode where relevant.', "HTML input types"),
    ("mobile", "autofill_support", "Autofill is not supported",
     'Add autocomplete="email", "new-password", "name" on the matching inputs.', "WCAG 2.2 SC 1.3.5"),
    ("mobile", "sticky_cta", "Submit button is not pinned on mobile",
     "Pin 'Create account' to the bottom of the viewport on small screens.", "heuristic"),
    ("mobile", "no_captcha_or_invisible", "A visible CAPTCHA is shown on mobile",
     "Switch to an invisible challenge or server-side risk scoring.", "heuristic"),
    ("error_handling", "inline_validation", "No inline validation",
     "Validate each field on blur and show the message under the field.", "heuristic"),
    ("error_handling", "password_checklist_realtime", "Password rules are not shown as a live checklist",
     "Show the rules above the field and tick each one off as the user types.", "heuristic"),
    ("error_handling", "existing_email_helpful_message", "'Email already registered' gives no way forward",
     "Use: 'This email already has an account. [Log in] or [Reset password]'.", "heuristic"),
    ("error_handling", "network_error_preserves_data", "Network errors lose the entered data",
     "Keep field values on failure and show 'Connection issue. Your data is saved. [Try again]'.", "heuristic"),
    ("error_handling", "rate_limiting_message", "Rate limiting shows no clear message",
     "Show 'Too many attempts. Try again in N minutes.' with the real wait time.", "heuristic"),
    ("post_submit", "auto_login", "User is not logged in after signup",
     "Create the session on submit and redirect straight into the product.", "heuristic"),
    ("post_submit", "welcome_screen", "No welcome screen with a next step",
     "Land on one screen with a single primary action instead of a blank dashboard.", "heuristic"),
    ("security_ux", "password_show_hide_toggle", "No show/hide password toggle",
     "Add a toggle button (aria-pressed) to the password field.", "heuristic"),
    ("security_ux", "password_strength_indicator", "No password strength indicator",
     "Add a strength meter driven by length and a breached-password check.", "heuristic"),
]
MULTISTEP_CHECKS = [
    ("has_progress_indicator", "Multi-step flow has no progress indicator",
     "Add 'Step 1 of N' with step labels."),
    ("preserves_data_on_back", "Back navigation resets entered data",
     "Persist form state per step so Back and the browser button restore values."),
    ("non_essential_steps_skippable", "Non-essential steps cannot be skipped",
     "Add 'Skip for now' to personalization and team-setup steps."),
]
HIGH_FRICTION = {
    "phone": "Defer to profile settings unless you send an SMS code at signup.",
    "phone_number": "Defer to profile settings unless you send an SMS code at signup.",
    "credit_card": "Move payment to the upgrade or end-of-trial step unless you sell paid-only.",
    "payment": "Move payment to the upgrade or end-of-trial step unless you sell paid-only.",
}


class BadInput(Exception):
    pass


def load(path):
    try:
        if path == "-":
            data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        else:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
    except FileNotFoundError:
        raise BadInput(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise BadInput(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise BadInput(f"invalid JSON in {path}: {exc}")
    if not isinstance(data, dict):
        raise BadInput("top level must be a JSON object")
    return data


def check_flow(data):
    findings, not_provided, passed = [], [], 0
    sections = {}
    for s in SECTIONS:
        v = data.get(s)
        if v is None:
            continue
        if not isinstance(v, dict):
            raise BadInput(f'"{s}" must be an object')
        sections[s] = v
    fields = data.get("fields")
    if fields is not None:
        if not isinstance(fields, list) or not all(isinstance(f, dict) for f in fields):
            raise BadInput('"fields" must be a list of objects with a "name"')
    if not sections and fields is None:
        raise BadInput("nothing to check: provide \"fields\" and/or sections "
                       + ", ".join(SECTIONS))

    def add(area, found, rule, fix, source):
        findings.append({"area": area, "found": found, "rule": rule, "fix": fix, "source": source})

    # Authentication
    auth = sections.get("authentication", {})
    providers = auth.get("sso_providers")
    if providers is None:
        if "authentication" in sections:
            not_provided.append("authentication.sso_providers")
    elif not isinstance(providers, list):
        raise BadInput('"authentication.sso_providers" must be a list')
    else:
        if len(providers) >= 2:
            passed += 1
        else:
            add("authentication", f"sso_providers = {providers}", "offer at least 2 SSO providers",
                "Add " + ("a second provider (Google + Microsoft for B2B, Google + Apple for B2C)."
                          if providers else "Google SSO first, then Microsoft (B2B) or Apple (B2C)."),
                "heuristic")
    has_sso = bool(providers)

    # Field count
    if fields is not None:
        names = [str(f.get("name", "")).lower() for f in fields]
        n = len(names)
        if n <= 4:
            passed += 1
        else:
            add("fields", f"{n} fields: {', '.join(names)}", "more than 4 fields before first use",
                "Cut to email + password (or SSO only); run signup_field_auditor.py to see which to defer.",
                "heuristic")
        for name in names:
            if name in HIGH_FRICTION:
                add("fields", f'field "{name}"', "high-friction field at signup",
                    HIGH_FRICTION[name], "heuristic")

    # Flow structure
    fs = sections.get("flow_structure", {})
    steps = fs.get("step_count")
    if "flow_structure" in sections:
        if steps is None:
            not_provided.append("flow_structure.step_count")
        elif isinstance(steps, bool) or not isinstance(steps, int) or steps < 1:
            raise BadInput('"flow_structure.step_count" must be a positive integer')
        else:
            nf = len(fields) if fields is not None else None
            if steps > 3:
                add("flow_structure", f"step_count = {steps}", "more than 3 steps",
                    "Merge to 2-3 steps; account creation first, everything else optional.", "heuristic")
            elif nf is not None and nf > 4 and steps == 1:
                add("flow_structure", f"{nf} fields on 1 step", "5+ fields on a single step",
                    "Split into 2 steps: account fields first, then the rest.", "heuristic")
            else:
                passed += 1
            if steps > 1:
                for key, msg, fix in MULTISTEP_CHECKS:
                    val = fs.get(key)
                    if val is None:
                        not_provided.append(f"flow_structure.{key}")
                    elif not isinstance(val, bool):
                        raise BadInput(f'"flow_structure.{key}" must be true or false')
                    elif val:
                        passed += 1
                    else:
                        add("flow_structure", f"{key} = false (step_count = {steps})", msg, fix, "heuristic")

    # Boolean checks
    for sec, key, msg, fix, src in BOOL_CHECKS:
        if sec not in sections:
            continue
        if key in ("sso_above_email_form", "branded_sso_buttons") and not has_sso:
            continue
        val = sections[sec].get(key)
        if val is None:
            not_provided.append(f"{sec}.{key}")
        elif not isinstance(val, bool):
            raise BadInput(f'"{sec}.{key}" must be true or false')
        elif val:
            passed += 1
        else:
            add(sec, f"{key} = false", msg, fix, src)
    if "security_ux" in sections and has_sso:
        val = sections["security_ux"].get("sso_failure_fallback")
        if val is None:
            not_provided.append("security_ux.sso_failure_fallback")
        elif val is True:
            passed += 1
        elif val is False:
            add("security_ux", "sso_failure_fallback = false", "SSO failure shows a generic error",
                "Show 'Something went wrong with Google. [Try again] or [Use email instead]'.", "heuristic")
        else:
            raise BadInput('"security_ux.sso_failure_fallback" must be true or false')

    # Email verification
    post = sections.get("post_submit", {})
    if "post_submit" in sections:
        v = post.get("email_verification_strategy")
        if v is None:
            not_provided.append("post_submit.email_verification_strategy")
        elif v in VERIFY_OK:
            passed += 1
        else:
            add("post_submit", f'email_verification_strategy = "{v}"',
                f"verification must not block first use (accepted: {', '.join(VERIFY_OK)})",
                'Set to "deferred": let users in now, verify within 24-48 hours, gate only email-sending features.',
                "heuristic")

    checked = passed + len(findings)
    if checked == 0:
        raise BadInput("no checkable keys found; see SKILL.md for the input format")
    return {"checked": checked, "passed": passed, "failed": len(findings),
            "has_sso": has_sso, "findings": findings, "not_provided": not_provided}


def next_actions(result):
    order = ["fields", "flow_structure", "authentication", "post_submit", "error_handling", "mobile", "security_ux"]
    ranked = sorted(result["findings"], key=lambda f: order.index(f["area"]))
    return [f["fix"] for f in ranked[:3]]


def format_text(result):
    lines = []
    f = result["failed"]
    lines.append("PASS" if f == 0 else f"FIX {f} issue{'s' if f != 1 else ''}")
    lines.append(f"Checked {result['checked']} items from your file: {result['passed']} passed, {f} failed.")
    if result["not_provided"]:
        lines.append(f"Not provided (not scored): {', '.join(result['not_provided'])}")
    lines.append("")
    for i, x in enumerate(result["findings"], 1):
        lines.append(f"{i}. [{x['area']}] {x['rule']}")
        lines.append(f"   Found: {x['found']}")
        lines.append(f"   Fix: {x['fix']}")
        lines.append(f"   Basis: {x['source']}")
    if f:
        lines.append("")
        lines.append("Next actions:")
        for i, a in enumerate(next_actions(result), 1):
            lines.append(f"  {i}. {a}")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description="Check a signup flow description against conversion practices.")
    p.add_argument("input_file", help="JSON file describing the signup flow (see SKILL.md)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        result = check_flow(load(a.input_file))
    except BadInput as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    result["next_actions"] = next_actions(result)
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result))
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
