#!/usr/bin/env python3
"""
Business profile audit: primary category, opening hours, photos, attributes and keyword-stuffed names.

Reads one business profile (JSON export or hand-built) and checks what a Google Business Profile
needs to be complete and honest. Name rules cite the Google Business Profile guidelines; every
count or threshold that Google does not publish is labelled internal heuristic and lives in
references/local-seo-rules.json so you can change it.

Usage:
    python3 profile_audit.py profile.json
    python3 profile_audit.py profile.json --format json --rules my_rules.json

Profile (JSON object): name, real_world_name (optional: the name on your signage), address (string or
object) or service_area (list), phone, website, primary_category, categories (additional, list),
hours ({"mon": "09:00-17:00", "sun": "closed"}), photos (count), attributes (list), services (optional list).

Exit codes: 0 complete, 1 findings, 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
import re
from typing import Any, Dict, List, Optional

import local_cli as cli
from local_hours import DAYS, fmt_ranges, overlaps, parse_hours
from local_norm import address_to_text, parse_address

STOP = {"and", "the", "of", "for", "shop", "store", "services", "service", "company", "center", "centre", "group"}
URL_RE = re.compile(r"(https?://|www\.|\.(com|net|org|biz|co|io)\b)", re.I)


def words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def stem(w: str) -> str:
    return w[:-1] if len(w) > 4 and w.endswith("s") else w


def stuffing_signals(name: str, prof: Dict[str, Any], rules: Dict[str, Any]) -> Dict[str, List[str]]:
    """Return {'hard': [...], 'soft': [...]} evidence that the name carries more than the real name."""
    cfg = rules["name"]
    hard: List[str] = []
    soft: List[str] = []
    low = name.lower()
    if re.search(r"\d[\d\s().-]{6,}\d", name):
        hard.append("contains a phone number")
    if URL_RE.search(name):
        hard.append("contains a web address")
    hits = [w for w in cfg["promo_words"] if re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", low)]
    if hits:
        (hard if "near me" in hits else soft).append("promotional or qualifier words: " + ", ".join(hits))
    real = prof.get("real_world_name")
    if real:
        extra = list(dict.fromkeys(w for w in words(name) if w not in set(words(str(real)))))
        if extra:
            hard.append(f'words not in the real-world name "{real}": ' + ", ".join(extra))
    for sep in cfg["separators"]:
        if sep in name and len(words(name.split(sep, 1)[1])) >= 2:
            soft.append(f'text after the separator "{sep.strip()}": "{name.split(sep, 1)[1].strip()}"')
            break
    city = parse_address(address_to_text(prof.get("address")))["city"]
    if city and re.search(r"(?<!\w)" + re.escape(city) + r"(?!\w)", low):
        soft.append(f'location "{city}" in the name')
    cats = [prof.get("primary_category")] + list(prof.get("categories") or []) + list(prof.get("services") or [])
    cat_words = {stem(w) for c in cats if c for w in words(str(c)) if w not in STOP and len(w) > 3}
    overlap = sorted({stem(w) for w in words(name)} & cat_words)
    if len(overlap) >= 2:
        soft.append("two or more category or service words: " + ", ".join(overlap))
    repeated = sorted({w for w in words(name) if len(w) > 3 and words(name).count(w) > 1})
    if repeated:
        soft.append("repeated word: " + ", ".join(repeated))
    return {"hard": hard, "soft": soft}


def suggest_name(name: str, prof: Dict[str, Any], rules: Dict[str, Any]) -> str:
    if prof.get("real_world_name"):
        return str(prof["real_world_name"])
    out = name
    for sep in rules["name"]["separators"]:
        if sep in out:
            out = out.split(sep, 1)[0]
            break
    for w in rules["name"]["promo_words"]:
        out = re.sub(r"(?<!\w)" + re.escape(w) + r"(?!\w)", "", out, flags=re.I)
    city = parse_address(address_to_text(prof.get("address")))["city"]
    if city:
        out = re.sub(r"(?<!\w)" + re.escape(city) + r"(?!\w)", "", out, flags=re.I)
    return " ".join(out.split()).strip(" -|,:") or name


def check_name(prof: Dict[str, Any], rules: Dict[str, Any], findings: List[Dict[str, Any]]) -> Optional[str]:
    name = str(prof.get("name") or "").strip()
    if not name:
        findings.append(cli.finding("missing-field", "profile.name", "missing", cli.GBP,
                                    "Add the business name exactly as it appears on your signage.", impact=3))
        return None
    cfg, sig = rules["name"], stuffing_signals(name, prof, rules)
    if len(name) > cfg["max_chars"]:
        findings.append(cli.finding("name-too-long", "profile.name", f"{len(name)} chars: \"{name}\"",
                                    f"name field limit {cfg['max_chars']} characters (verify in the profile editor)",
                                    "Shorten the name to the real-world name.", impact=3))
    suggestion = None
    if sig["hard"] or len(sig["soft"]) >= cfg["min_signals"]:
        evidence = sig["hard"] + sig["soft"]
        suggestion = suggest_name(name, prof, rules)
        findings.append(cli.finding(
            "keyword-stuffed-name", "profile.name", f'"{name}": ' + "; ".join(evidence),
            f"{cli.GBP}: the name must reflect the real-world name, without keywords, taglines, location "
            f"descriptors, phone numbers or URLs. {cfg['heuristic']}",
            f'Change the name to "{suggestion}" if that is what your signage says; move the services and '
            "location into the description, categories and services fields.", impact=3))
    return suggestion


def check_categories(prof: Dict[str, Any], rules: Dict[str, Any], findings: List[Dict[str, Any]]) -> None:
    primary, extra = str(prof.get("primary_category") or "").strip(), prof.get("categories") or []
    if not primary:
        pick = f' (candidate from your list: "{extra[0]}")' if extra else ""
        findings.append(cli.finding(
            "primary-category-missing", "profile.primary_category", "missing",
            f"{cli.GBP}: choose the category that best describes what the business is, not what it sells",
            f"Set primary_category to the single most specific category for the core service{pick}.", impact=3))
    elif primary.lower() in {str(c).strip().lower() for c in extra}:
        findings.append(cli.finding("category-duplicate", "profile.categories", f'"{primary}" is both primary and additional',
                                    "a category should appear once (internal heuristic)",
                                    f'Remove "{primary}" from the additional categories.', impact=1, heuristic=True))
    cap = rules["categories"]["max_additional"]
    if len(extra) > cap:
        findings.append(cli.finding(
            "too-many-categories", "profile.categories", f"{len(extra)} additional categories",
            f"at most {cap} additional categories ({rules['categories']['confidence']}: check the current limit)",
            f"Keep the {cap} additional categories that describe real services and drop the rest.", impact=1))


def check_hours(prof: Dict[str, Any], findings: List[Dict[str, Any]], not_read: List[str]) -> Dict[str, str]:
    if cli.is_blank(prof.get("hours")):
        findings.append(cli.finding("hours-missing", "profile.hours", "missing", cli.GBP + ", hours section",
                                    'Add hours for all seven days, with "closed" on days you do not open.', impact=3))
        return {}
    hours, errs = parse_hours(prof["hours"])
    if errs:
        not_read.extend(f"profile.hours: {e}" for e in errs)
    missing = [DAYS[d] for d in range(7) if d not in hours]
    if hours and missing:
        findings.append(cli.finding(
            "hours-incomplete", "profile.hours", "no entry for " + ", ".join(missing),
            f"{cli.GBP}: state hours for every day; an unlisted day is unknown, which is not the same as closed",
            "Add an entry for " + ", ".join(missing) + ' (write "closed" on days you do not open).', impact=2))
    for d, ranges in sorted(hours.items()):
        bad = overlaps(ranges) or any(a == b for a, b in ranges)
        if bad:
            findings.append(cli.finding(
                "hours-conflict", f"profile.hours.{DAYS[d]}", fmt_ranges(ranges),
                "a day's ranges must not overlap or open and close at the same minute",
                f"Rewrite {DAYS[d]} as non-overlapping ranges, for example \"09:00-12:00 & 13:00-17:00\".", impact=2))
    return {DAYS[d]: fmt_ranges(hours[d]) if d in hours else "MISSING" for d in range(7)}


def check_basics(prof: Dict[str, Any], rules: Dict[str, Any], findings: List[Dict[str, Any]], not_read: List[str]) -> None:
    if prof.get("service_area_business") or prof.get("service_area"):
        if cli.is_blank(prof.get("service_area")):
            findings.append(cli.finding("missing-field", "profile.service_area", "missing", cli.GBP,
                                        "List the cities or postal codes you serve.", impact=2))
    elif cli.is_blank(prof.get("address")):
        findings.append(cli.finding("missing-field", "profile.address", "missing", cli.GBP,
                                    "Add the street address, or set service_area_business and list the areas you serve.", impact=3))
    for field in ("phone", "website"):
        if cli.is_blank(prof.get(field)):
            findings.append(cli.finding("missing-field", f"profile.{field}", "missing", cli.GBP,
                                        f"Add the {field}.", impact=2))
    ph, at = rules["photos"], rules["attributes"]
    photos = prof.get("photos")
    if photos is None:
        not_read.append("profile.photos not provided, so photos were not checked")
    elif isinstance(photos, bool) or not isinstance(photos, int) or photos < 0:
        not_read.append(f"profile.photos is not a count: {photos!r}")
    elif photos < ph["min_total"]:
        findings.append(cli.finding("photos-low", "profile.photos", f"{photos} photos",
                                    f"at least {ph['min_total']} photos; {ph['note']}",
                                    f"Add {ph['min_total'] - photos} real photos: exterior, interior, team, work in progress.",
                                    impact=1, heuristic=True))
    attrs = prof.get("attributes")
    if attrs is None:
        not_read.append("profile.attributes not provided, so attributes were not checked")
    elif len(attrs) < at["min_count"]:
        findings.append(cli.finding("attributes-empty", "profile.attributes", "none set", "set the attributes that apply",
                                    "Set every attribute that is true for the business (accessibility, payment, amenities).",
                                    impact=1, heuristic=True))


def render(result: Dict[str, Any]) -> List[str]:
    lines = ["Hours as read:"] + [f"  {d}: {h}" for d, h in result["hours"].items()] if result["hours"] else []
    if result["suggested_name"]:
        lines += ["", "Suggested name (paste-ready, confirm against your signage):", f"  {result['suggested_name']}"]
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit a business profile for completeness and honest naming.",
                                 epilog="Exit codes: 0 complete, 1 findings, 2 unusable input.")
    ap.add_argument("profile", help="business profile JSON")
    ap.add_argument("--rules", help="rules JSON overriding references/local-seo-rules.json")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    args = ap.parse_args()
    prof = cli.load_json_object(args.profile, "profile")
    known = ("name", "primary_category", "categories", "hours", "photos", "attributes", "address", "phone", "website")
    if not any(k in prof for k in known):
        raise cli.InputError(f"{args.profile} has none of the profile fields: {', '.join(known[:6])}...")
    rules = cli.load_rules(args.rules)
    findings: List[Dict[str, Any]] = []
    not_read: List[str] = []
    suggestion = check_name(prof, rules, findings)
    check_categories(prof, rules, findings)
    hours = check_hours(prof, findings, not_read)
    check_basics(prof, rules, findings, not_read)
    cats = ([prof["primary_category"]] if prof.get("primary_category") else []) + list(prof.get("categories") or [])
    report = cli.build_report("profile_audit", args.profile,
                              {"name": prof.get("name") or "missing", "categories": len(cats),
                               "hours days stated": sum(1 for h in hours.values() if h != "MISSING"),
                               "photos": prof.get("photos", "not provided")},
                              not_read, findings, {"hours": hours, "suggested_name": suggestion})
    return cli.emit(report, args.format, render)


if __name__ == "__main__":
    cli.run(main)
