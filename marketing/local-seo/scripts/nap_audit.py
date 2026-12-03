#!/usr/bin/env python3
"""
Name, address, phone and hours consistency audit across a business profile and its listings.

Compares every row of your listings/citations export with the canonical business profile after
normalising abbreviations (St/Street, N/North), suite markers (Suite 200, Ste. 200, #200), phone
formats and legal suffixes, and reports what actually differs, with a fix per listing.

Usage:
    python3 nap_audit.py profile.json citations.csv
    python3 nap_audit.py profile.json citations.csv --format json

Profile (JSON object): name, address (string or {line1, line2, city, region, postal_code}), phone,
website, hours (optional, e.g. {"mon": "09:00-17:00", "sun": "closed"}).
Citations (CSV): source, name, address, phone, website, optional hours ("mon-fri 09:00-17:00; sat closed").
A blank cell is reported as missing, never as a mismatch.

Exit codes: 0 consistent, 1 findings, 2 unusable input (printed as one BLOCKED line on stderr).
"""

import argparse
from typing import Any, Dict, List

import local_cli as cli
from local_hours import diff_hours, parse_hours
from local_norm import (address_to_text, compare_names, display_phone, normalize_name, normalize_website,
                        parse_address, phones_match, same_city)

ALIASES = {"business_name": "name", "listing_name": "name", "directory": "source", "site": "source",
           "citation": "source", "platform": "source", "url": "website", "web": "website",
           "phone_number": "phone", "telephone": "phone", "tel": "phone", "street_address": "address",
           "opening_hours": "hours", "business_hours": "hours"}


def where(row: Dict[str, Any]) -> str:
    return f"citations line {row['_line']} ({row.get('source') or 'no source'})"


def check_row(row: Dict[str, Any], prof: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    src = row.get("source") or "this listing"
    if row.get("name") and prof["name"]:
        verdict = compare_names(row["name"], prof["name"])
        if verdict != "same":
            kind = "name-variant" if verdict == "variant" else "name-conflict"
            out.append(cli.finding(
                kind, where(row), f'"{row["name"]}" vs profile "{prof["name"]}"',
                f"name on {src} must be the real-world name",
                f'On {src}, set the name to exactly "{prof["name"]}" (remove taglines, keywords and location words).',
                impact=3 if verdict == "conflict" else 2, heuristic=True))
    if row.get("address") and prof["addr"]["street"]:
        a, p = parse_address(row["address"]), prof["addr"]
        street_bad = a["street"] != p["street"]
        zip_bad = a["postal"] and p["postal"] and a["postal"] != p["postal"]
        city_bad = not same_city(a["city"], p["city"])
        if street_bad or zip_bad or city_bad:
            out.append(cli.finding(
                "address-mismatch", where(row), f'"{row["address"]}" vs profile "{prof["addr_text"]}"',
                f"street, city and postal code must match",
                f'On {src}, replace the address with "{prof["addr_text"]}".', impact=3, heuristic=True))
        elif a["suite"] != p["suite"]:
            both = a["suite"] and p["suite"]
            out.append(cli.finding(
                "suite-conflict" if both else "suite-missing", where(row),
                f'suite "{a["suite"] or "none"}" on listing vs "{p["suite"] or "none"}" on profile',
                f"suite or unit must match the profile",
                f'On {src}, {"change" if both else "add"} the suite to "{p["suite"] or "none"}" '
                f'(profile address: "{prof["addr_text"]}").', impact=2 if both else 1, heuristic=True))
    if row.get("phone") and prof["phone"] and not phones_match(row["phone"], prof["phone"]):
        out.append(cli.finding(
            "phone-mismatch", where(row), f'"{row["phone"]}" vs profile "{prof["phone"]}"',
            f"phone digits must match after removing punctuation, country code and extension",
            f'On {src}, set the phone to {display_phone(prof["phone"])}.', impact=3, heuristic=True))
    if row.get("website") and prof["site"]:
        if normalize_website(row["website"]) != prof["site"]:
            out.append(cli.finding(
                "website-mismatch", where(row), f'"{row["website"]}" vs profile "{prof["website"]}"',
                f"website host must match the profile (www, scheme and path ignored)",
                f'On {src}, set the website to {prof["website"]}.', impact=2, heuristic=True))
    return out


def check_hours(rows: List[Dict[str, Any]], prof: Dict[str, Any], not_read: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not prof["hours"]:
        return out
    for row in rows:
        if not row.get("hours"):
            continue
        parsed, errs = parse_hours(row["hours"])
        if errs and not parsed:
            not_read.append(f"{where(row)} hours not readable: {errs[0]}")
            continue
        diffs = diff_hours(prof["hours"], parsed)
        if diffs:
            out.append(cli.finding(
                "hours-conflict", where(row), "; ".join(diffs[:4]) + (" ..." if len(diffs) > 4 else ""),
                f"hours must match the profile on every day both state (profile first)",
                f'On {row.get("source")}, update the hours on {len(diffs)} day(s) to match the profile, '
                "or fix the profile if the listing is right.", impact=2, heuristic=True))
    return out


def check_duplicates(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: Dict[str, Dict[str, Any]] = {}
    out = []
    for row in rows:
        key = (row.get("source") or "").strip().lower()
        if not key:
            continue
        if key in seen:
            first = seen[key]
            out.append(cli.finding(
                "duplicate-listing", where(row),
                f'source appears on lines {first["_line"]} and {row["_line"]}: "{first.get("address", "")}" / "{row.get("address", "")}"',
                "one listing per source and location; duplicates split reviews and citations (internal heuristic; "
                "Google asks that duplicates of a profile be removed or merged)",
                f'Merge or delete the second {row["source"]} listing, keeping the one that matches the profile.',
                impact=3, heuristic=False))
        else:
            seen[key] = row
    return out


def render(result: Dict[str, Any]) -> List[str]:
    lines = ["Canonical NAP (paste-ready, from your profile):",
             f"  Name:    {result['canonical']['name']}", f"  Address: {result['canonical']['address']}",
             f"  Phone:   {result['canonical']['phone']}", f"  Website: {result['canonical']['website']}", "",
             "By source:"]
    for s in result["by_source"]:
        lines.append(f"  line {s['line']:<3} {s['source']:<16} {'ok' if not s['issues'] else ', '.join(s['issues'])}")
    if result["missing_fields"]:
        lines += ["", "Cells left blank (not compared): " + "; ".join(f"{k}: {v}" for k, v in result["missing_fields"].items())]
    return lines + ["", "Note: matching listings to the profile is an SEO convention (internal heuristic), not a published Google ranking rule."]


def main() -> int:
    ap = argparse.ArgumentParser(description="Check listings against the canonical business profile.",
                                 epilog="Exit codes: 0 consistent, 1 findings, 2 unusable input.")
    ap.add_argument("profile", help="business profile JSON")
    ap.add_argument("citations", help="listings/citations CSV (source, name, address, phone, website[, hours])")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    args = ap.parse_args()
    profile = cli.load_json_object(args.profile, "profile")
    if not any(profile.get(k) for k in ("name", "address", "phone")):
        raise cli.InputError(f"{args.profile} has none of name, address or phone to compare against")
    table = cli.load_csv(args.citations, ALIASES, ("name", "address", "phone", "website"), ("source",))
    rows = table["rows"]
    not_read: List[str] = []
    hours, herrs = parse_hours(profile.get("hours")) if profile.get("hours") else ({}, [])
    if herrs:
        not_read.append(f"profile hours not readable: {herrs[0]}")
    addr_text = address_to_text(profile.get("address"))
    prof = {"name": str(profile.get("name") or ""), "addr_text": addr_text, "addr": parse_address(addr_text),
            "phone": str(profile.get("phone") or ""), "website": str(profile.get("website") or ""),
            "site": normalize_website(profile.get("website")), "hours": hours}
    for field in ("name", "addr_text", "phone", "website"):
        if not prof[field]:
            not_read.append(f"profile {field.replace('addr_text', 'address')} is missing, so it was not compared")
    findings: List[Dict[str, Any]] = []
    by_source: List[Dict[str, Any]] = []
    for row in rows:
        found = check_row(row, prof)
        findings += found
        by_source.append({"line": row["_line"], "source": row.get("source") or "no source",
                          "issues": [f["rule"] for f in found]})
    extra = check_hours(rows, prof, not_read) + check_duplicates(rows)
    findings += extra
    for item in by_source:
        item["issues"] += [f["rule"] for f in extra if f["where"].startswith(f"citations line {item['line']} ")]
    missing = {c: sum(1 for r in rows if not r.get(c)) for c in ("name", "address", "phone", "website")
               if c in table["columns"] and any(not r.get(c) for r in rows)}
    for c in ("name", "address", "phone", "website"):
        if c not in table["columns"]:
            not_read.append(f"citations has no {c} column, so {c} was not compared")
    report = cli.build_report(
        "nap_audit", f"{args.profile} + {args.citations}",
        {"listings": len(rows), "normalised fields": "name, address, suite, phone, website" + (", hours" if hours else "")},
        not_read, findings,
        {"canonical": {"name": prof["name"] or "missing", "address": addr_text or "missing",
                       "phone": display_phone(prof["phone"]) if prof["phone"] else "missing",
                       "website": prof["website"] or "missing"},
         "by_source": by_source, "missing_fields": missing,
         "normalised_name": normalize_name(prof["name"])})
    return cli.emit(report, args.format, render)


if __name__ == "__main__":
    cli.run(main)
