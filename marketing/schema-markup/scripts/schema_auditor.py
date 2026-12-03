#!/usr/bin/env python3
"""Schema Coverage Auditor.

Audits HTML pages (files and/or directories) for JSON-LD coverage: which
types each page carries, which expected for its page type are missing, and
whether any block fails to parse. Page type is a HEURISTIC guess from the
file name and visible text; the report says which signal was used so you can
override it by judgment.

Usage:
    python3 scripts/schema_auditor.py site/ pages/about.html
    python3 scripts/schema_auditor.py --directory ./site --format json
    python3 scripts/schema_auditor.py --files a.html b.html          # legacy flags

Exit codes: 0 every page covered, 1 gaps found, 2 no readable HTML input.
FAQPage and HowTo are never reported as "missing": Google retired both rich
results (HowTo Sept 2023, FAQ May 2026) and needs no special schema for its
AI features (Search Central, 2026). Present markup gets an Info note only.
"""

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPT_RE = re.compile(r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)

RECOMMENDED_SCHEMA = {
    "homepage": ["Organization", "WebSite"],
    "blog_post": ["Article", "BreadcrumbList"],
    "faq": ["Article", "BreadcrumbList"],
    "howto": ["Article", "BreadcrumbList"],
    "product": ["Product", "BreadcrumbList"],
    "about": ["Organization", "BreadcrumbList"],
    "contact": ["LocalBusiness", "BreadcrumbList"],
    "event": ["Event", "BreadcrumbList"],
    "author": ["Person", "BreadcrumbList"],
    "content": ["Article", "BreadcrumbList"],
}
# Article subtypes satisfy an "Article" expectation.
EQUIVALENT = {"Article": {"Article", "BlogPosting", "NewsArticle", "TechArticle"},
              "LocalBusiness": {"LocalBusiness", "Restaurant", "Store", "ProfessionalService"}}

RETIRED_RICH_RESULTS = {
    "FAQPage": "FAQ rich results removed from Google Search (May 2026)",
    "HowTo": "HowTo rich results removed from Google Search (Sept 2023)",
}

GEN_HINT = {
    "Organization": 'python3 scripts/schema_generator.py --type Organization --name "<name>" --url "<https url>"',
    "WebSite": 'python3 scripts/schema_generator.py --type WebSite --name "<site>" --url "<https url>"',
    "Article": 'python3 scripts/schema_generator.py --type Article --title "<h1>" --author "<name>" --date <YYYY-MM-DD>',
    "BreadcrumbList": 'python3 scripts/schema_generator.py --type BreadcrumbList --breadcrumbs "Home|<url>" "<Page>|<url>"',
    "Product": 'python3 scripts/schema_generator.py --type Product --title "<name>" --image "<url>"',
    "LocalBusiness": 'python3 scripts/schema_generator.py --type LocalBusiness --name "<name>" --street ... --city ... --country <CC>',
    "Event": 'python3 scripts/schema_generator.py --type Event --title "<name>" --date <ISO> --location "<venue>"',
    "Person": 'python3 scripts/schema_generator.py --type Person --author "<name>"',
}


def _walk(data, types):
    if isinstance(data, list):
        for item in data:
            _walk(item, types)
    elif isinstance(data, dict):
        if "@graph" in data:
            _walk(data["@graph"], types)
        t = data.get("@type")
        if t:
            types.extend(t if isinstance(t, list) else [t])


def extract_schema_types(html):
    """Return (types, invalid_blocks) where invalid_blocks quotes the bad JSON."""
    types, invalid = [], []
    for raw in SCRIPT_RE.findall(html):
        try:
            _walk(json.loads(raw.strip()), types)
        except json.JSONDecodeError as e:
            invalid.append(f"{e.msg} line {e.lineno}: {raw.strip()[:50]!r}")
    return [str(t) for t in types], invalid


def classify_page_type(filepath, html):
    """Heuristic page type. Returns (type, signal)."""
    name = filepath.stem.lower()
    rules = [("product", ("product", "pricing", "shop")), ("blog_post", ("blog", "post", "article")),
             ("faq", ("faq",)), ("about", ("about",)), ("contact", ("contact",)),
             ("howto", ("how", "guide", "tutorial")), ("event", ("event",)), ("author", ("author", "team"))]
    if name in ("index", "home", "homepage"):
        return "homepage", f"file name '{filepath.name}'"
    for ptype, keys in rules:
        if any(k in name for k in keys):
            return ptype, f"file name '{filepath.name}'"
    if re.search(r"Frequently Asked", html, re.I):
        return "faq", "text 'Frequently Asked'"
    if re.search(r"\bStep\s+\d", html, re.I):
        return "howto", "text 'Step N'"
    return "content", "no signal; default"


def audit_page(filepath, html):
    types, invalid = extract_schema_types(html)
    ptype, signal = classify_page_type(filepath, html)
    expected = RECOMMENDED_SCHEMA[ptype]
    found = set(types)
    missing = [e for e in expected if not (found & EQUIVALENT.get(e, {e}))]
    issues = []
    for bad in invalid:
        issues.append({"severity": "Critical", "rule": "invalid_json", "quote": bad,
                       "fix": "fix the JSON syntax, then run scripts/schema_validator.py on the page"})
    if not types and not invalid:
        issues.append({"severity": "High", "rule": "no_schema", "quote": f"{filepath.name}: 0 JSON-LD blocks",
                       "fix": "add JSON-LD: " + "; ".join(GEN_HINT[m] for m in expected[:1])})
    for m in missing:
        if not types and not invalid:
            continue
        issues.append({"severity": "High" if m in ("Article", "Product") else "Medium", "rule": "missing_schema",
                       "quote": f"found [{', '.join(types) or 'none'}]; {ptype} page (by {signal}) expects {m}",
                       "fix": GEN_HINT[m]})
    for t in types:
        if t in RETIRED_RICH_RESULTS:
            issues.append({"severity": "Info", "rule": "retired_rich_result", "quote": t,
                           "fix": f"optional: {RETIRED_RICH_RESULTS[t]}; keep it valid or remove it, no score impact"})
    return {"file": str(filepath), "page_type": ptype, "page_type_signal": signal, "found_schema": types,
            "expected_schema": expected, "missing_schema": missing, "issues": issues}


def collect(args_paths):
    files, skipped = [], []
    for raw in args_paths:
        p = Path(raw)
        if p.is_dir():
            found = sorted(list(p.glob("**/*.html")) + list(p.glob("**/*.htm")))
            if not found:
                skipped.append(f"{raw}: directory holds no .html/.htm files")
            files.extend(found)
        elif p.is_file():
            files.append(p)
        else:
            skipped.append(f"{raw}: not found")
    return files, skipped


def main():
    ap = argparse.ArgumentParser(description="Audit JSON-LD coverage across HTML pages")
    ap.add_argument("paths", nargs="*", help="HTML files and/or directories")
    ap.add_argument("--directory", help="directory of HTML files (legacy flag)")
    ap.add_argument("--files", nargs="+", help="HTML files (legacy flag)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--report", choices=["coverage", "issues", "summary"], default="issues",
                    help="summary hides per-page detail; issues (default) and coverage show it")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    inputs = list(a.paths) + ([a.directory] if a.directory else []) + (a.files or [])
    if not inputs:
        print("Error: give HTML files or directories to audit", file=sys.stderr)
        return 2
    files, skipped = collect(inputs)
    pages = []
    for f in files:
        try:
            html = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            skipped.append(f"{f}: unreadable as UTF-8 text")
            continue
        if not html.strip():
            skipped.append(f"{f}: empty file")
            continue
        if not re.search(r"<\s*(html|head|body|div|p|h1|script|!doctype)\b", html, re.I):
            skipped.append(f"{f}: does not look like HTML")
            continue
        pages.append(audit_page(f, html))
    if not pages:
        print("Error: no readable HTML pages. " + "; ".join(skipped), file=sys.stderr)
        return 2

    with_schema = sum(1 for r in pages if r["found_schema"])
    type_counts, missing_counts = {}, {}
    for r in pages:
        for t in r["found_schema"]:
            type_counts[t] = type_counts.get(t, 0) + 1
        for m in r["missing_schema"]:
            missing_counts[m] = missing_counts.get(m, 0) + 1
    actionable = [i for r in pages for i in r["issues"] if i["severity"] != "Info"]
    summary = {"pages_read": len(pages), "pages_skipped": len(skipped), "with_schema": with_schema,
               "without_schema": len(pages) - with_schema,
               "coverage_rate_pct": round(with_schema / len(pages) * 100, 1),
               "schema_types_found": type_counts, "most_missing": dict(sorted(missing_counts.items(), key=lambda x: -x[1])[:5])}
    verdict = "PASS" if not actionable else f"FIX {len(actionable)} issues"
    # at most three next actions, ranked by how many pages each fix touches
    next_actions = [f"Add {t} on {n} page(s): {GEN_HINT[t]}" for t, n in sorted(missing_counts.items(), key=lambda x: -x[1])[:3]]
    bad = [r["file"] for r in pages if any(i["rule"] == "invalid_json" for i in r["issues"])]
    if bad:
        next_actions.insert(0, f"Fix unparseable JSON-LD in {', '.join(bad)}")
        next_actions = next_actions[:3]
    out = {"verdict": verdict, "summary": summary, "skipped": skipped, "next_actions": next_actions, "pages": pages}
    if fmt == "json":
        print(json.dumps(out, indent=2))
    else:
        print(f"Read {len(pages)} page(s); skipped {len(skipped)}. Coverage {with_schema}/{len(pages)} ({summary['coverage_rate_pct']}%)")
        for s in skipped:
            print(f"  skipped: {s}")
        for t, n in sorted(type_counts.items(), key=lambda x: -x[1]):
            print(f"  {t}: {n} page(s)")
        if a.report != "summary":
            for r in pages:
                print(f"\n{r['file']}  type={r['page_type']} (heuristic: {r['page_type_signal']})  found=[{', '.join(r['found_schema']) or 'none'}]")
                for i in r["issues"]:
                    print(f"  [{i['severity']}] {i['rule']}: {i['quote']}\n      fix: {i['fix']}")
        if next_actions:
            print("\nNext actions:")
            for n, act in enumerate(next_actions, 1):
                print(f"  {n}. {act}")
        print(f"\n{verdict}")
    return 0 if not actionable else 1


if __name__ == "__main__":
    sys.exit(main())
