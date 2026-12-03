#!/usr/bin/env python3
"""Event Schema Checker - validate analytics events against a taxonomy.

Input: JSON file with a list of events, or {"events": [...]}. Each event is
{"event": "name", "params": {...}} (also accepts "name"/"parameters").
Checks: snake_case noun_verb names, required parameters per event, value without
currency, PII in parameter names and values (emails, phone numbers, SSNs, card
numbers that pass the Luhn check, IPv4 addresses). The built-in SaaS schema is a
starting taxonomy (internal convention); override it with --schema, print it with
--generate-schema.

Exit codes: 0 no errors or warnings (info notes allowed), 1 findings,
2 unusable input (missing/invalid file, no events, wrong shape).

Usage:
    python3 scripts/event_schema_checker.py assets/flawed_events.json
    python3 scripts/event_schema_checker.py events.json --schema my_schema.json --format json
    python3 scripts/event_schema_checker.py --generate-schema > schema.json
"""

import argparse
import json
import re
import sys

DEFAULT_SCHEMA = {
    "naming_rules": {
        "case": "snake_case",
        "pattern": "noun_verb",
        "allowed_verbs": [
            "started", "completed", "failed", "viewed", "clicked",
            "submitted", "selected", "created", "updated", "deleted",
            "cancelled", "renewed", "opened", "closed", "sent",
            "received", "activated", "deactivated", "requested",
            "downloaded", "uploaded", "connected", "disconnected",
        ],
    },
    "events": {
        "signup_started": {"required_params": [], "optional_params": ["method", "source"]},
        "signup_completed": {"required_params": ["method"], "optional_params": ["user_id", "plan_name"]},
        "trial_started": {"required_params": ["plan_name"], "optional_params": ["user_id"]},
        "onboarding_step_completed": {"required_params": ["step_name", "step_number"], "optional_params": ["user_id"]},
        "feature_activated": {"required_params": ["feature_name"], "optional_params": ["user_id"]},
        "plan_selected": {"required_params": ["plan_name", "billing_period"], "optional_params": ["value", "currency"]},
        "checkout_started": {"required_params": ["value", "currency", "plan_name"], "optional_params": []},
        "checkout_completed": {"required_params": ["value", "currency", "transaction_id"], "optional_params": ["plan_name"]},
        "subscription_renewed": {"required_params": ["value", "plan_name"], "optional_params": ["currency"]},
        "subscription_cancelled": {"required_params": ["cancel_reason", "plan_name"], "optional_params": []},
        "pricing_viewed": {"required_params": [], "optional_params": ["source"]},
        "demo_requested": {"required_params": [], "optional_params": ["source"]},
        "form_submitted": {"required_params": ["form_name"], "optional_params": ["form_location"]},
        "content_downloaded": {"required_params": ["content_name"], "optional_params": ["content_type"]},
        "video_started": {"required_params": ["video_title"], "optional_params": []},
        "video_completed": {"required_params": ["video_title"], "optional_params": ["percent_watched"]},
    },
    "global_params": {
        "required_when_authenticated": ["user_id"],
        "required_with_value": ["currency"],
    },
}

PII_PATTERNS = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    # needs separators or a leading + so plain ids/timestamps are not flagged
    "phone": re.compile(r"(?<![\w.])(?:\+\d{1,3}[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?!\w)"),
    "ssn": re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)"),
    "ipv4": re.compile(r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.])"),
}
CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")

PII_PARAM_NAMES = {
    "email", "mail", "e_mail", "user_email", "customer_email",
    "phone", "phone_number", "mobile", "telephone",
    "name", "first_name", "last_name", "full_name", "customer_name",
    "address", "street", "city", "zip", "postal_code",
    "ssn", "social_security", "tax_id",
    "credit_card", "card_number", "cvv", "expiry",
    "password", "secret", "token",
}


class InputError(Exception):
    pass


def luhn(digits):
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
        alt = not alt
    return total % 10 == 0


def mask(s):
    s = str(s)
    return s[:2] + "***" + s[-2:] if len(s) > 6 else "***"


def normalize_name(name):
    n = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name.strip())
    n = re.sub(r"[\s\-]+", "_", n).lower()
    return re.sub(r"_+", "_", n)


def check_naming(name, schema):
    issues = []
    if not re.fullmatch(r"[a-z][a-z0-9]*(_[a-z0-9]+)*", name):
        fixed = normalize_name(name)
        issues.append(("error", "naming", f"'{name}' is not lowercase snake_case", f"rename to '{fixed}'", name))
        name = fixed
    parts = name.split("_")
    verbs = set(schema.get("naming_rules", {}).get("allowed_verbs", []))
    if len(parts) < 2:
        issues.append(("warning", "naming", f"'{name}' is a single word; use noun_verb (e.g. 'form_submitted')",
                       f"rename to '{name}_<verb>' with a verb from the allowed list", name))
    elif verbs and parts[-1] not in verbs:
        issues.append(("warning", "naming",
                       f"'{name}' does not end in an allowed past-tense verb (schema allowed_verbs)",
                       f"end with one of: {', '.join(sorted(verbs)[:8])}, ...", name))
    return issues


def check_pii(params):
    issues = []
    for key, value in params.items():
        if str(key).lower() in PII_PARAM_NAMES:
            issues.append(("error", "pii", f"parameter name '{key}' is a PII field",
                           f"remove '{key}' or send a hashed/internal id (e.g. user_id)", key))
        if isinstance(value, (str, int)) and not isinstance(value, bool):
            s = str(value)
            found = set()
            for kind, pat in PII_PATTERNS.items():
                for m in pat.finditer(s):
                    if kind == "ipv4" and any(int(x) > 255 for x in m.group().split(".")):
                        continue
                    found.add((kind, m.group()))
            for m in CARD.finditer(s):
                digits = re.sub(r"\D", "", m.group())
                if 13 <= len(digits) <= 19 and luhn(digits):
                    found.add(("card number", m.group()))
            for kind, hit in sorted(found):
                issues.append(("error", "pii", f"parameter '{key}' holds a {kind}: {mask(hit)}",
                               f"drop '{key}' or hash it before sending; never send raw {kind}s to analytics", key))
    return issues


def check_schema(name, params, schema):
    issues = []
    events = schema.get("events", {})
    gp = schema.get("global_params", {})
    if name in events:
        d = events[name]
        for rp in d.get("required_params", []):
            if rp not in params:
                issues.append(("error", "schema", f"'{name}' is missing required parameter '{rp}'",
                               f"add \"{rp}\" to params", rp))
        known = set(d.get("required_params", []) + d.get("optional_params", []))
        known.update(gp.get("required_when_authenticated", []))
        known.update(["currency", "value"])
        for k in params:
            if k not in known:
                issues.append(("info", "schema", f"'{name}' sends undocumented parameter '{k}'",
                               f"add '{k}' to the schema's optional_params or remove it", k))
    else:
        issues.append(("info", "schema", f"'{name}' is not in the schema",
                       "add it to the schema (--schema) if intentional", name))
    if "value" in params and "currency" not in params and "currency" in gp.get("required_with_value", []):
        issues.append(("error", "schema", f"'{name}' has value={params['value']!r} without currency",
                       "add \"currency\": \"USD\" (ISO 4217 code) to params", "currency"))
    return issues


def validate(events, schema):
    out, counts = [], {}
    for i, ev in enumerate(events):
        if not isinstance(ev, dict):
            raise InputError(f"event {i} is not an object: {ev!r}")
        name = ev.get("event", ev.get("name"))
        params = ev.get("params", ev.get("parameters", {}))
        if params is None:
            params = {}
        if not isinstance(params, dict):
            raise InputError(f"event {i} ('{name}'): params must be an object, got {type(params).__name__}")
        if not isinstance(name, str) or not name.strip():
            out.append({"severity": "error", "type": "structure", "event": None, "event_index": i,
                        "found": None, "rule": "event has no name", "fix": 'add "event": "<noun_verb>"'})
            continue
        counts[name] = counts.get(name, 0) + 1
        for sev, typ, rule, fix, found in (check_naming(name, schema) + check_pii(params) + check_schema(name, params, schema)):
            out.append({"severity": sev, "type": typ, "event": name, "event_index": i,
                        "found": found, "rule": rule, "fix": fix})
    return out, counts


def render_text(res):
    lines = [f"Read: {res['total_events']} events, {res['unique_events']} unique"]
    for sev in ("error", "warning", "info"):
        group = [i for i in res["issues"] if i["severity"] == sev]
        if not group:
            continue
        lines.append(f"\n{sev.upper()} ({len(group)})")
        for i in group:
            lines.append(f"  [{i['event']} #{i['event_index']}] {i['rule']}")
            lines.append(f"      fix: {i['fix']}")
    lines += ["", res["verdict"]]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Validate analytics events against a taxonomy")
    ap.add_argument("input", nargs="?", help="JSON file with an events array")
    ap.add_argument("--schema", help="custom schema JSON (default: built-in SaaS schema)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    ap.add_argument("--generate-schema", action="store_true", help="print the default schema as JSON")
    args = ap.parse_args()
    fmt = "json" if args.json_alias else args.format
    if args.generate_schema:
        print(json.dumps(DEFAULT_SCHEMA, indent=2))
        return 0
    try:
        if not args.input:
            raise InputError("give an events JSON file")

        def load(p, what):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    return json.load(f)
            except FileNotFoundError:
                raise InputError(f"{what} not found: {p}")
            except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
                raise InputError(f"cannot read {what} {p} as JSON: {e}")
        data = load(args.input, "file")
        events = data.get("events") if isinstance(data, dict) else data
        if not isinstance(events, list):
            raise InputError('expected a list of events or {"events": [...]}')
        if not events:
            raise InputError("no events in input")
        schema = DEFAULT_SCHEMA
        if args.schema:
            schema = load(args.schema, "schema")
            if not isinstance(schema, dict):
                raise InputError("schema must be a JSON object")
        issues, counts = validate(events, schema)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    errs = sum(1 for i in issues if i["severity"] == "error")
    warns = sum(1 for i in issues if i["severity"] == "warning")
    infos = sum(1 for i in issues if i["severity"] == "info")
    pii = sum(1 for i in issues if i["type"] == "pii")
    verdict = (f"FIX {errs + warns} issue(s) ({errs} errors, {warns} warnings, {pii} PII)"
               if errs or warns else "PASS" + (f" ({infos} info note(s))" if infos else ""))
    res = {"verdict": verdict, "total_events": len(events), "unique_events": len(counts),
           "event_counts": counts, "errors": errs, "warnings": warns, "info": infos,
           "pii_violations": pii, "issues": issues}
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 1 if (errs or warns) else 0


if __name__ == "__main__":
    sys.exit(main())
