#!/usr/bin/env python3
"""
Marketplace listing optimizer for Amazon, Etsy and Shopify.

Reads your listing JSON and checks it against per-platform field limits (kept in
references/platform-limits.json, every figure overridable), keyword coverage across the
fields the marketplace indexes, wasted or duplicated keywords, risky claims (lists in
references/claims.json, overridable) and title formula. Ends in a verdict and a paste-ready
revised title and keyword field built only from your own title, brand, keywords and tags.

Listing JSON keys: platform, title, brand, bullets (list), description, keywords (Amazon
backend search terms, or Etsy/Shopify tags; also accepted as backend_keywords, search_terms
or tags), images (a count or a list), price, attributes (object), target_keywords (list,
most important first), seo_title and seo_description (Shopify).

Usage:
    python3 listing_optimizer.py listing.json
    python3 listing_optimizer.py listing.json --format json
    python3 listing_optimizer.py listing.json --limits my_limits.json --claims my_claims.json

Exit codes: 0 clean, 1 findings, 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
import json
import re
import sys
from pathlib import Path

from listing_checks import (check_claims, check_coverage, check_limits, check_missing, coverage, field_texts)
from listing_common import *  # noqa: F401,F403
from listing_common import InputError, MAX_ACTIONS, RANK, load_claims, load_json, load_limits, merge_limits, parse_listing
from listing_revise import check_title, check_wasted, revise_keywords, revise_title


def next_actions(findings):
    groups = {}
    for f in findings:
        groups.setdefault(f["rule"], []).append(f)
    text = {
        "claim": "Remove the {n} restricted claim(s) first; they can get the listing suppressed.",
        "over-limit": "Fix the {n} over-limit field(s); the platform truncates or rejects them.",
        "missing-field": "Supply the {n} missing field(s) or attribute(s); the listing is filtered on them.",
        "keyword-coverage": "Paste the revised title and cover the {n} unindexed target keyword(s).",
        "title-formula": "Correct the {n} title formula issue(s); the revised title already applies them.",
        "wasted-keyword": "Replace the {n} wasted keyword entries with the revised keyword field.",
    }
    return [text[r].format(n=len(groups[r])) for r in sorted(groups, key=lambda r: RANK[r])][:MAX_ACTIONS]


def run(args):
    base = load_limits(args.limits_base, None)
    if args.limits:
        base = merge_limits(base, _limits_override(args.limits))
    categories = load_claims(args.claims)
    listing = parse_listing(load_json(args.path, "listing file"), args.platform, base)
    plat = listing["platform"]
    lim = base[plat]
    for key in ("title_max", "indexed_fields", "required_fields", "source"):
        if key not in lim:
            raise InputError(f"limits for '{plat}' are missing '{key}'")
    texts = field_texts(listing, lim)
    cov = coverage(listing, texts)
    missing, absent = check_missing(listing, lim, plat)
    findings = (check_claims(listing, categories) + check_limits(listing, lim, plat) + missing
                + check_coverage(listing, cov, lim, plat) + check_title(listing, lim, plat)
                + check_wasted(listing, lim, plat, texts))
    findings.sort(key=lambda f: RANK[f["rule"]])
    rebuild = any(f["where"].split("[")[0] in ("title",) for f in findings) or any(not c["covered"] for c in cov)
    title, dropped, rebuilt = revise_title(listing, lim, categories, rebuild)
    kwrev = revise_keywords(listing, lim, plat, title, categories)
    not_read = []
    if listing["targets"] is None:
        not_read.append("target_keywords (keyword coverage not checked)")
    if listing["attributes"] is None:
        not_read.append("attributes (attribute check skipped)")
    for f in absent:
        if f not in ("keywords",):
            not_read.append(f)
    if "keywords" in absent:
        not_read.append(lim.get("keywords_field", "keywords"))
    n = len(findings)
    return {
        "verdict": "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}",
        "exit": 0 if n == 0 else 1,
        "read": {"file": str(args.path), "platform": plat,
                 "fields": sorted(k for k, v in {"title": 1, "brand": listing["brand"], "bullets": listing["bullets"],
                                                  "description": listing["description"], "keywords": listing["keywords"],
                                                  "images": listing["images"], "price": listing["price"],
                                                  "attributes": listing["attributes"]}.items() if v not in (None, [], {}, "")),
                 "target_keywords": len(listing["targets"] or [])},
        "not_read": not_read,
        "findings": findings,
        "coverage": cov,
        "revised": {"title": title, "title_chars": len(title), "original_title": listing["title"],
                    "title_unplaced": dropped, "title_rebuilt": rebuilt, "keyword_field": kwrev},
        "next_actions": next_actions(findings),
        "limits_source": lim["source"],
    }


def _limits_override(path):
    data = load_json(path, "limits file")
    plats = data.get("platforms") if isinstance(data, dict) else None
    if not isinstance(plats, dict):
        raise InputError("limits file needs a top-level 'platforms' object")
    return plats


def render_text(rep):
    r = rep["read"]
    L = [rep["verdict"], "",
         f"Read {r['file']}: platform: {r['platform']}, fields: {len(r['fields'])} ({', '.join(r['fields'])}), target keywords: {r['target_keywords']}"]
    if rep["not_read"]:
        L.append("Not read (missing): " + "; ".join(rep["not_read"]))
    L.append(f"Limits: {rep['limits_source']}. Check the current guidelines; override with --limits.")
    if rep["findings"]:
        L += ["", "Findings:"]
        for i, f in enumerate(rep["findings"], 1):
            L += [f"  {i}. [{f['rule']}] {f['where']}: {f['quote']}",
                  f"     rule: {f['rule_text']}" + "",
                  f"     fix:  {f['fix']}"]
    if rep["coverage"]:
        L += ["", "Keyword coverage (indexed fields):"]
        for c in rep["coverage"]:
            where = ", ".join(c["words_in"]) if c["covered"] else "NOT COVERED"
            kind = "exact phrase" if c["exact_in"] else ("words only" if c["covered"] else "")
            L.append(f"  {c['keyword']}: {where}" + (f" ({kind})" if kind else ""))
    rv = rep["revised"]
    L += ["", f"Revised title (paste-ready, {rv['title_chars']} chars" + ("" if rv["title_rebuilt"] else ", unchanged: no title issue found") + "):", f"  {rv['title']}"]
    if rv["title_unplaced"]:
        L.append("  did not fit: " + "; ".join(rv["title_unplaced"]))
    kf = rv["keyword_field"]
    L += ["", f"Revised {kf['field']} (paste-ready, {kf['size']}):", f"  {kf['value'] or '(nothing to add)'}"]
    for n in kf["notes"]:
        L.append(f"  note: {n}")
    if rep["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit an Amazon, Etsy or Shopify listing and draft a revised title and keyword field.")
    ap.add_argument("path", nargs="?", help="listing JSON file")
    ap.add_argument("--input", dest="input_opt", help="listing JSON file (same as the positional argument)")
    ap.add_argument("--platform", choices=["amazon", "etsy", "shopify"], help="override the platform in the file")
    ap.add_argument("--limits", help="JSON file overriding limits, same shape as references/platform-limits.json")
    ap.add_argument("--claims", help="JSON file with extra or replacement claim categories, same shape as references/claims.json")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", dest="as_json", action="store_true", help="alias for --format json")
    args = ap.parse_args(argv)
    args.path = args.path or args.input_opt
    args.limits_base = None
    try:
        if not args.path:
            raise InputError("no listing file given (pass a path or --input)")
        rep = run(args)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        print(f"BLOCKED: unusable input ({exc.__class__.__name__}: {exc})", file=sys.stderr)
        return 2
    if args.as_json or args.format == "json":
        print(json.dumps(rep, indent=2, ensure_ascii=False))
    else:
        print(render_text(rep))
    return rep["exit"]


if __name__ == "__main__":
    sys.exit(main())

