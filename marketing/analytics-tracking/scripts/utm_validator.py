#!/usr/bin/env python3
"""UTM Parameter Validator - check UTM parameters for naming consistency.

Reads a CSV (a `url` column, or utm_source/utm_medium/utm_campaign/... columns)
or a single --url. Every finding quotes the offending value and gives a corrected
value. No score is produced: counts and findings only.

Exit codes: 0 clean (info notes allowed), 1 errors or warnings found,
2 unusable input (missing file, empty, no UTM/url columns, no --url/input).

Usage:
    python3 scripts/utm_validator.py assets/flawed_utm_links.csv
    python3 scripts/utm_validator.py --url "https://example.com?utm_source=Google&utm_medium=CPC"
    python3 scripts/utm_validator.py urls.csv --format json
"""

import argparse
import csv
import json
import re
import sys
from urllib.parse import urlparse, parse_qs

# Internal conventions (heuristic list; extend to match your own taxonomy).
VALID_MEDIUMS = {
    "cpc", "ppc", "email", "social", "organic", "referral", "display",
    "affiliate", "video", "podcast", "sms", "push", "qr", "print",
    "partner", "retargeting", "native", "cpm", "cpa", "cpl",
}
VALID_SOURCES = {
    "google", "facebook", "meta", "linkedin", "twitter", "x", "instagram",
    "youtube", "tiktok", "bing", "reddit", "pinterest", "newsletter",
    "email", "partner", "direct", "referral", "quora", "snapchat",
}
SEARCH_MEDIUMS = {"cpc", "ppc", "paid-search", "search"}
REQUIRED_PARAMS = ["utm_source", "utm_medium", "utm_campaign"]
ALL_PARAMS = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term"]


class InputError(Exception):
    pass


def extract_utms_from_url(url):
    parsed = urlparse(url if "://" in url else f"https://{url}")
    params = parse_qs(parsed.query, keep_blank_values=True)
    return {k: params[k][0] for k in ALL_PARAMS if k in params}


def slug(value):
    s = re.sub(r"[^a-z0-9._-]+", "-", value.strip().lower())
    return s.strip("-")


def validate_utms(utms, label):
    issues = []

    def add(sev, param, rule, value, fix):
        issues.append({"severity": sev, "label": label, "param": param, "rule": rule,
                       "value": value, "fix": fix})

    for p in REQUIRED_PARAMS:
        if not utms.get(p, "").strip():
            add("error", p, "required parameter missing", utms.get(p),
                f"add {p}=<value> (lowercase, hyphen-separated)")
    for p, v in utms.items():
        if not v:
            continue
        if v != v.lower():
            add("error", p, "must be lowercase (GA4 treats case variants as different values)",
                v, f"{p}={slug(v)}")
        if " " in v:
            add("error", p, "no spaces", v, f"{p}={slug(v)}")
        elif re.search(r"[^a-zA-Z0-9\-_.]", v):
            add("warning", p, "only letters, digits, hyphen, underscore, dot", v,
                f"{p}={slug(v)}")
    m = utms.get("utm_medium", "").strip().lower()
    if m and m not in VALID_MEDIUMS:
        add("warning", "utm_medium", "medium not in the standard list (internal convention)",
            utms["utm_medium"], f"use one of: {', '.join(sorted(VALID_MEDIUMS))}")
    s = utms.get("utm_source", "").strip().lower()
    if s and s not in VALID_SOURCES:
        add("info", "utm_source", "custom source: document it in your UTM register",
            utms["utm_source"], f"keep utm_source={slug(s)} if intentional")
    if utms.get("utm_term") and m and m not in SEARCH_MEDIUMS:
        add("info", "utm_term", "utm_term is meant for paid search", utms["utm_term"],
            f"drop utm_term, or set utm_medium=cpc (now '{m}')")
    if m == "organic":
        add("warning", "utm_medium", "organic traffic should not be UTM-tagged (overrides automatic attribution)",
            utms["utm_medium"], "remove the UTM parameters from this link")
    return issues


def parse_csv(path):
    try:
        with open(path, "r", newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            fields = [(h or "").lower().strip() for h in (reader.fieldnames or [])]
            has_url = "url" in fields
            has_utm = any(p in fields or p.replace("utm_", "") in fields for p in ALL_PARAMS)
            if not fields or not (has_url or has_utm):
                raise InputError(f"{path}: no 'url' or utm_* columns found in header {fields or '(empty)'}")
            entries = []
            for i, row in enumerate(reader, start=2):
                r = {(k or "").lower().strip(): (v or "").strip() for k, v in row.items() if k}
                if not any(r.values()):
                    continue
                if has_url and r.get("url"):
                    utms = extract_utms_from_url(r["url"])
                    src = r["url"]
                else:
                    utms = {}
                    for p in ALL_PARAMS:
                        v = r.get(p) or r.get(p.replace("utm_", ""))
                        if v:
                            utms[p] = v
                    src = "row"
                entries.append({"row": i, "source": src, "utms": utms})
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (UnicodeDecodeError, csv.Error, OSError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not entries:
        raise InputError(f"{path}: header found but no data rows")
    return entries


def render_text(result):
    lines = [f"Read: {result['checked']} link(s)"]
    for sev in ("error", "warning", "info"):
        group = [i for i in result["issues"] if i["severity"] == sev]
        if not group:
            continue
        lines.append(f"\n{sev.upper()} ({len(group)})")
        for i in group:
            lines.append(f"  [{i['label']}] {i['param']}: {i['rule']}")
            if i["value"] is not None:
                lines.append(f"      found: {i['value']!r}")
            lines.append(f"      fix:   {i['fix']}")
    lines.append("")
    lines.append(result["verdict"])
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Validate UTM parameters for consistency")
    ap.add_argument("input", nargs="?", help="CSV with a url column or utm_* columns")
    ap.add_argument("--url", help="single URL to validate")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json_alias else args.format

    try:
        if args.url:
            utms = extract_utms_from_url(args.url)
            if not args.url.strip():
                raise InputError("empty --url")
            entries = [{"row": "url", "source": args.url, "utms": utms}]
        elif args.input:
            entries = parse_csv(args.input)
        else:
            raise InputError("give a CSV file or --url")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2

    issues = []
    for e in entries:
        issues.extend(validate_utms(e["utms"], f"row {e['row']}" if e["row"] != "url" else "url"))
    errs = sum(1 for i in issues if i["severity"] == "error")
    warns = sum(1 for i in issues if i["severity"] == "warning")
    infos = sum(1 for i in issues if i["severity"] == "info")
    if errs or warns:
        verdict = f"FIX {errs + warns} issue(s) ({errs} errors, {warns} warnings)"
    else:
        verdict = "PASS" + (f" ({infos} info note(s))" if infos else "")
    result = {"verdict": verdict, "checked": len(entries), "errors": errs, "warnings": warns,
              "info": infos, "issues": issues}
    print(json.dumps(result, indent=2) if fmt == "json" else render_text(result))
    return 1 if (errs or warns) else 0


if __name__ == "__main__":
    sys.exit(main())
