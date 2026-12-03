#!/usr/bin/env python3
"""Signup Field Auditor - audit signup form fields against the "Before First Use" test.

Reads a JSON file listing your form fields and flags each one to keep, defer, enrich or
remove, with the exact change to make. Fields that belong to the minimum set for your
signup type are never flagged.

Usage:
    python3 signup_field_auditor.py fields.json
    python3 signup_field_auditor.py fields.json --format json

Input: {"signup_type": "free_trial", "has_sso": true,
        "fields": [{"name": "email"}, {"name": "company", "required": true}]}
signup_type: freemium | free_trial | free_trial_sales_assisted | paid | waitlist | enterprise_trial

Exit codes: 0 no issues, 1 issues found, 2 unusable input.
"""

import argparse
import json
import sys

# Field classification database
FIELD_DATABASE = {
    "email": {
        "essential": True,
        "reason": "Account identity -- required for authentication",
        "recommendation": "keep",
    },
    "password": {
        "essential": True,
        "reason": "Account security (unless using SSO/magic link)",
        "recommendation": "keep_or_replace",
        "alternative": "Consider magic link or SSO to eliminate password entirely",
    },
    "first_name": {
        "essential": False,
        "reason": "Nice for personalization but not needed before first use",
        "recommendation": "defer",
        "defer_to": "onboarding or profile settings",
        "enrichment": "Can be extracted from SSO provider",
    },
    "last_name": {
        "essential": False,
        "reason": "Rarely needed before first use",
        "recommendation": "defer_or_remove",
        "defer_to": "profile settings or enrich from SSO",
        "enrichment": "Can be extracted from SSO provider",
    },
    "full_name": {
        "essential": False,
        "reason": "Personalization only -- defer or get from SSO",
        "recommendation": "defer",
        "defer_to": "onboarding or SSO auto-fill",
        "enrichment": "SSO providers return full name",
    },
    "company": {
        "essential": False,
        "reason": "Can be enriched from email domain",
        "recommendation": "enrich",
        "enrichment": "email-domain lookup via a company-data provider",
    },
    "company_name": {
        "essential": False,
        "reason": "Can be enriched from email domain",
        "recommendation": "enrich",
        "enrichment": "email-domain lookup via a company-data provider",
    },
    "phone": {
        "essential": False,
        "reason": "Rarely needed at signup unless SMS verification required",
        "recommendation": "defer_or_remove",
        "defer_to": "sales qualification or profile",
    },
    "phone_number": {
        "essential": False,
        "reason": "Rarely needed at signup unless SMS verification required",
        "recommendation": "defer_or_remove",
        "defer_to": "sales qualification or profile",
    },
    "job_title": {
        "essential": False,
        "reason": "Used for routing/segmentation but not needed for product use",
        "recommendation": "defer",
        "defer_to": "onboarding (day 3-5) or enrich",
        "enrichment": "LinkedIn API or CSM research",
    },
    "role": {
        "essential": False,
        "reason": "Used for personalization -- collect during onboarding, not signup",
        "recommendation": "defer",
        "defer_to": "onboarding welcome screen",
    },
    "team_size": {
        "essential": False,
        "reason": "Used for provisioning -- only needed for enterprise trials",
        "recommendation": "defer",
        "defer_to": "onboarding or enrich from company data",
        "enrichment": "Company data API",
    },
    "industry": {
        "essential": False,
        "reason": "Used for segmentation -- can be enriched automatically",
        "recommendation": "enrich",
        "enrichment": "Company data API from email domain",
    },
    "how_did_you_hear": {
        "essential": False,
        "reason": "Attribution data -- never needed before first use",
        "recommendation": "remove",
        "alternative": "Use UTM parameters and attribution tracking instead",
    },
    "referral_source": {
        "essential": False,
        "reason": "Attribution data should come from tracking, not user input",
        "recommendation": "remove",
        "alternative": "UTM parameters, referrer header, attribution tools",
    },
    "address": {
        "essential": False,
        "reason": "Not needed unless shipping physical goods at signup",
        "recommendation": "defer_or_remove",
        "defer_to": "billing or shipping flow",
    },
    "country": {
        "essential": False,
        "reason": "Can be determined from IP geolocation",
        "recommendation": "enrich",
        "enrichment": "IP geolocation (on signup)",
    },
    "credit_card": {
        "essential": False,
        "reason": "Payment details before first use add heavy friction; only require if the business model is paid-only",
        "recommendation": "defer",
        "defer_to": "upgrade flow or end of trial",
    },
    "agree_terms": {
        "essential": True,
        "reason": "Legal requirement for terms of service acceptance",
        "recommendation": "keep",
    },
    "consent_marketing": {
        "essential": True,
        "reason": "GDPR requirement -- must be unchecked by default",
        "recommendation": "keep",
    },
}



MIN_FIELDS = {
    "freemium": ["email"],
    "free_trial": ["email", "password"],
    "free_trial_sales_assisted": ["email", "password", "company"],
    "paid": ["email", "password", "credit_card"],
    "waitlist": ["email"],
    "enterprise_trial": ["email", "company", "role"],
}
ALIASES = {"company_name": "company", "phone_number": "phone", "full_name": "name"}
# Friction weights are this library's heuristic (0 low .. 10 high), not measured data.
FRICTION = {"email": 1, "agree_terms": 1, "consent_marketing": 1, "password": 3, "first_name": 2,
            "full_name": 2, "last_name": 3, "company": 3, "company_name": 3, "phone": 5,
            "phone_number": 5, "job_title": 4, "role": 4, "team_size": 4, "industry": 4,
            "how_did_you_hear": 4, "referral_source": 4, "credit_card": 8, "address": 7, "country": 3}
FIX = {
    "defer": 'Remove "{n}" from the signup form and collect it later via: {where}.',
    "defer_or_remove": 'Remove "{n}" from the signup form; if still needed, collect it via: {where}.',
    "enrich": 'Remove "{n}" from the signup form and fill it by {how}.',
    "remove": 'Delete "{n}" from the form. {alt}',
    "review": 'Apply the Before First Use test to "{n}": if the product runs without it, remove or defer it.',
}


class BadInput(Exception):
    pass


def norm(name):
    return str(name).strip().lower().replace(" ", "_").replace("-", "_")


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


def audit(data):
    st = data.get("signup_type")
    if st not in MIN_FIELDS:
        raise BadInput(f'"signup_type" must be one of {", ".join(MIN_FIELDS)} (got {st!r})')
    fields = data.get("fields")
    if not isinstance(fields, list) or not fields:
        raise BadInput('"fields" must be a non-empty list')
    has_sso = data.get("has_sso")
    if has_sso is not None and not isinstance(has_sso, bool):
        raise BadInput('"has_sso" must be true or false')
    minimum = MIN_FIELDS[st]
    min_canon = {ALIASES.get(m, m) for m in minimum}
    rows, findings, seen = [], [], set()
    for i, f in enumerate(fields):
        if not isinstance(f, dict) or not str(f.get("name", "")).strip():
            raise BadInput(f'fields[{i}] needs a non-empty "name"')
        key = norm(f["name"])
        label = f.get("label", f["name"])
        required = f.get("required")
        canon = ALIASES.get(key, key)
        db = FIELD_DATABASE.get(key)
        if key in seen:
            findings.append({"field": label, "found": f'"{key}" listed twice', "rule": "duplicate field",
                             "fix": f'Remove the duplicate "{key}" entry.'})
        seen.add(key)
        in_min = canon in min_canon
        rec = "keep" if in_min and (db is None or db["recommendation"] != "remove") else (db["recommendation"] if db else "review")
        if db and db["essential"] and not in_min:
            rec = "keep"
        if in_min and key == "password" and has_sso:
            rec = "keep_or_replace"
        row = {"field": label, "key": key, "required": required, "recommendation": rec,
               "friction_heuristic": FRICTION.get(key, 4), "in_minimum_for_signup_type": in_min}
        rows.append(row)
        if rec in ("keep", "keep_or_replace"):
            if key == "consent_marketing" and f.get("checked_by_default") is True:
                findings.append({"field": label, "found": 'consent_marketing has "checked_by_default": true',
                                 "rule": "marketing consent must not be pre-ticked (GDPR Art. 4(11), 7)",
                                 "fix": 'Set the checkbox unchecked by default.'})
            continue
        if db is None:
            rule = "field not in the standard list"
            fix = FIX["review"].format(n=key)
        else:
            rule = db["reason"]
            fix = FIX[rec].format(n=key, where=db.get("defer_to", "in onboarding or profile settings"),
                                  how=db.get("enrichment", "enrichment"), alt=db.get("alternative", ""))
            if rec == "keep_or_replace":
                continue
        findings.append({"field": label, "found": f'"{key}"' + (f" (required: {required})" if required is not None else ""),
                         "rule": rule, "fix": fix.strip()})
    missing = [m for m in minimum if ALIASES.get(m, m) not in {ALIASES.get(norm(f["name"]), norm(f["name"])) for f in fields}]
    kept = [r["key"] for r in rows if r["recommendation"] in ("keep", "keep_or_replace")]
    actions = []
    for fd in findings[:3]:
        actions.append(fd["fix"])
    return {
        "signup_type": st, "has_sso": has_sso, "fields_read": len(fields),
        "recommended_minimum_fields": minimum,
        "minimum_fields_missing_from_form": missing,
        "issues": len(findings),
        "recommended_form": kept,
        "field_audit": rows, "findings": findings, "next_actions": actions,
    }


def format_text(r):
    n = r["issues"]
    out = ["PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
           f"Read {r['fields_read']} fields for signup_type={r['signup_type']}; minimum is {', '.join(r['recommended_minimum_fields'])}."]
    if r["has_sso"] is None:
        out.append("SSO: not stated (has_sso missing).")
    if r["minimum_fields_missing_from_form"]:
        out.append("Missing from the form: " + ", ".join(r["minimum_fields_missing_from_form"]))
    out.append("")
    for i, f in enumerate(r["findings"], 1):
        out += [f"{i}. {f['field']}: {f['rule']}", f"   Found: {f['found']}", f"   Fix: {f['fix']}"]
    out += ["", "Recommended form (paste-ready): " + ", ".join(r["recommended_form"]),
            "Friction weights per field are an internal heuristic (0-10), listed in --format json."]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Audit signup form fields with the Before First Use test.")
    p.add_argument("input_file", help="JSON file with signup_type and fields")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    try:
        r = audit(load(a.input_file))
    except BadInput as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    return 1 if r["issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
