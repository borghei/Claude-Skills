#!/usr/bin/env python3
"""Schema Markup Validator.

Validates JSON-LD (a .json file or the <script type="application/ld+json">
blocks of an HTML page) against required/recommended fields, nested types,
placeholders, dates and absolute URLs. Every finding quotes the offending
value and gives a concrete fix.

Usage:
    python3 scripts/schema_validator.py page.html
    python3 scripts/schema_validator.py schema.json --format json
    python3 scripts/schema_validator.py --html page.html     # legacy flags still work

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
Rule source: Google Search Central structured-data docs (checked 2026); the
required/recommended lists are an internal summary, not a copy of Google's
tables. Re-check the live Search Gallery before promising a rich result.
"""

import argparse
import json
import re
import sys
from pathlib import Path

# required = fields this tool treats as blocking; recommended = widens eligibility.
SCHEMA_REQUIREMENTS = {
    "Article": {"required": ["headline", "author", "datePublished"],
                "recommended": ["dateModified", "image", "publisher", "description"], "rich_result": True},
    "BlogPosting": {"required": ["headline", "author", "datePublished"],
                    "recommended": ["dateModified", "image", "publisher", "description"], "rich_result": True},
    "NewsArticle": {"required": ["headline", "author", "datePublished"],
                    "recommended": ["dateModified", "image", "publisher", "description"], "rich_result": True},
    "FAQPage": {"required": ["mainEntity"], "recommended": [], "rich_result": False,
                "nested": {"mainEntity": ("Question", ["name", "acceptedAnswer"])}},
    "HowTo": {"required": ["name", "step"], "recommended": ["image", "totalTime", "description"],
              "rich_result": False, "nested": {"step": ("HowToStep", ["name", "text"])}},
    "Product": {"required": ["name", "image"], "recommended": ["description", "offers", "aggregateRating", "review"],
                "rich_result": True, "nested": {"offers": ("Offer", ["price", "priceCurrency"])}},
    "Organization": {"required": ["name", "url"], "recommended": ["logo", "sameAs", "description", "contactPoint"],
                     "rich_result": False},
    "Person": {"required": ["name"], "recommended": ["url", "sameAs", "jobTitle", "image"], "rich_result": False},
    "LocalBusiness": {"required": ["name", "address"],
                      "recommended": ["telephone", "openingHoursSpecification", "geo", "image", "url"], "rich_result": True},
    "BreadcrumbList": {"required": ["itemListElement"], "recommended": [], "rich_result": True,
                       "nested": {"itemListElement": ("ListItem", ["position", "name"])}},
    "VideoObject": {"required": ["name", "description", "thumbnailUrl", "uploadDate"],
                    "recommended": ["duration", "contentUrl", "embedUrl"], "rich_result": True},
    "Event": {"required": ["name", "startDate", "location"],
              "recommended": ["endDate", "description", "image", "offers", "organizer"], "rich_result": True},
    "WebSite": {"required": ["name", "url"], "recommended": ["potentialAction"], "rich_result": False},
    "Course": {"required": ["name", "description", "provider"], "recommended": ["offers", "hasCourseInstance"],
               "rich_result": True},
    "SoftwareApplication": {"required": ["name", "operatingSystem"],
                            "recommended": ["offers", "aggregateRating", "applicationCategory"], "rich_result": True},
    "Review": {"required": ["itemReviewed", "reviewRating", "author"], "recommended": ["datePublished", "reviewBody"],
               "rich_result": True},
    "JobPosting": {"required": ["title", "description", "datePosted", "hiringOrganization"],
                   "recommended": ["validThrough", "employmentType", "jobLocation", "baseSalary"], "rich_result": True},
    "Dataset": {"required": ["name", "description"], "recommended": ["url", "creator", "license", "distribution"],
                "rich_result": True},
}

FIX_HINT = {
    "headline": "headline = the visible page title",
    "author": 'author = {"@type": "Person", "name": "<real author>", "url": "<author page>"}',
    "datePublished": 'datePublished = "YYYY-MM-DD" (ISO 8601)',
    "dateModified": "dateModified = the last real edit date, >= datePublished",
    "image": 'image = an absolute https:// URL of a crawlable image on the page',
    "publisher": 'publisher = {"@type": "Organization", "name": "<name>", "logo": {"@type": "ImageObject", "url": "<https logo>"}}',
    "offers": 'offers = {"@type": "Offer", "price": "<number>", "priceCurrency": "<ISO 4217>"}',
    "sameAs": 'sameAs = ["<Wikidata URL>", "<LinkedIn URL>", ...] official profiles only',
    "address": 'address = {"@type": "PostalAddress", "streetAddress": ..., "addressLocality": ..., "postalCode": ..., "addressCountry": ...}',
}

PLACEHOLDER_RE = re.compile(r"^\s*\[[^\]]*\]\s*$|\b(lorem ipsum|example\.com|your[- ]company|todo|tbd)\b", re.I)
SCRIPT_RE = re.compile(r'<script\b[^>]*type\s*=\s*["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.S | re.I)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$")
DATE_FIELDS = ("datePublished", "dateModified", "uploadDate", "datePosted", "validThrough", "startDate", "endDate")


class UsageError(Exception):
    pass


def extract_jsonld_from_html(html):
    blocks = []
    for raw in SCRIPT_RE.findall(html):
        raw = raw.strip()
        try:
            blocks.append(json.loads(raw))
        except json.JSONDecodeError as e:
            blocks.append({"_parse_error": f"{e.msg} at line {e.lineno} col {e.colno}", "_raw": raw[:80]})
    return blocks


def _issue(severity, rule, path, detail, fix, quote=None):
    d = {"severity": severity, "rule": rule, "path": path, "detail": detail, "fix": fix}
    if quote is not None:
        d["quote"] = quote
    return d


def _empty(v):
    return v is None or v == "" or v == [] or v == {}


def _types(schema):
    t = schema.get("@type", "")
    return t if isinstance(t, list) else ([t] if t else [])


def validate_schema_block(schema, path="root"):
    issues = []
    if not isinstance(schema, dict):
        return [_issue("Critical", "not_object", path, "JSON-LD block is not an object",
                       'wrap it as {"@context": "https://schema.org", "@type": ...}', quote=str(schema)[:60])]
    if "_parse_error" in schema:
        return [_issue("Critical", "json_parse_error", path, f"JSON does not parse: {schema['_parse_error']}",
                       "fix the syntax (trailing commas, unquoted keys, smart quotes)", quote=schema.get("_raw"))]
    ctx = schema.get("@context", "")
    if "@graph" in schema or "@type" in schema:
        if "schema.org" not in str(ctx) and path == "root":
            issues.append(_issue("Critical", "missing_context", path, "@context does not point to schema.org",
                                 'add "@context": "https://schema.org"', quote=str(ctx) or None))
    if "@graph" in schema:
        graph = schema["@graph"]
        if not isinstance(graph, list):
            return issues + [_issue("Critical", "bad_graph", path, "@graph must be an array", "wrap items in [ ]")]
        for i, item in enumerate(graph):
            issues.extend(validate_schema_block(item, f"{path}.@graph[{i}]"))
        return issues
    types = _types(schema)
    if not types:
        return issues + [_issue("Critical", "missing_type", path, "no @type", 'add "@type": "<Article|Product|...>"')]
    known = [t for t in types if t in SCHEMA_REQUIREMENTS]
    if not known:
        return issues + [_issue("Low", "unknown_type", path, f"type {types} has no rules in this tool",
                                "check it at validator.schema.org", quote=str(types))]
    reqs = SCHEMA_REQUIREMENTS[known[0]]
    st = known[0]
    for f in reqs["required"]:
        if _empty(schema.get(f)):
            issues.append(_issue("Critical", "missing_required", f"{path}.{f}", f"{st} needs '{f}'",
                                 FIX_HINT.get(f, f"add '{f}' with the real value from the page")))
    for f in reqs["recommended"]:
        if _empty(schema.get(f)):
            issues.append(_issue("Medium", "missing_recommended", f"{path}.{f}", f"{st} should have '{f}'",
                                 FIX_HINT.get(f, f"add '{f}' with the real value from the page")))
    for f, (ntype, nreq) in reqs.get("nested", {}).items():
        v = schema.get(f)
        if _empty(v):
            continue
        for i, item in enumerate(v if isinstance(v, list) else [v]):
            if not isinstance(item, dict):
                issues.append(_issue("High", "bad_nested", f"{path}.{f}[{i}]", f"{f} items must be {ntype} objects",
                                     f'use {{"@type": "{ntype}", ...}}', quote=str(item)[:60]))
                continue
            for rf in nreq:
                if _empty(item.get(rf)):
                    issues.append(_issue("High", "missing_nested_required", f"{path}.{f}[{i}].{rf}",
                                         f"{ntype} needs '{rf}'", f"add '{rf}' to each {ntype}"))
    dp, dm = schema.get("datePublished"), schema.get("dateModified")
    if isinstance(dp, str) and isinstance(dm, str) and DATE_RE.match(dp) and DATE_RE.match(dm) and dm[:10] < dp[:10]:
        issues.append(_issue("High", "date_order", path, f"dateModified {dm} is before datePublished {dp}",
                             f'set dateModified to {dp} or later', quote=f"{dm} < {dp}"))
    for f in DATE_FIELDS:
        v = schema.get(f)
        if isinstance(v, str) and v and not DATE_RE.match(v):
            issues.append(_issue("High", "bad_date", f"{path}.{f}", f"{f} is not ISO 8601",
                                 'use "YYYY-MM-DD" or "YYYY-MM-DDThh:mm:ss+00:00"', quote=v))
    for k, v in schema.items():
        if k.startswith("@"):
            continue
        if v == "":
            issues.append(_issue("Medium", "empty_value", f"{path}.{k}", f"'{k}' is an empty string",
                                 f"fill '{k}' with real content or delete the key", quote='""'))
        elif isinstance(v, str) and PLACEHOLDER_RE.search(v):
            issues.append(_issue("High", "placeholder", f"{path}.{k}", f"'{k}' still holds placeholder text",
                                 "replace with the real value from the page", quote=v[:60]))
    for f in ("image", "thumbnailUrl", "logo", "url"):
        v = schema.get(f)
        url = v if isinstance(v, str) else (v.get("url") if isinstance(v, dict) else None)
        if isinstance(url, str) and url and not url.startswith(("http://", "https://")) and not PLACEHOLDER_RE.search(url):
            issues.append(_issue("High", "relative_url", f"{path}.{f}", f"'{f}' URL is not absolute",
                                 f'use "https://<your-domain>{url if url.startswith("/") else "/" + url}"', quote=url))
    return issues


def load_blocks(path, kind):
    fp = Path(path)
    if not fp.is_file():
        raise UsageError(f"{path}: file not found")
    try:
        text = fp.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as e:
        raise UsageError(f"{path}: unreadable ({e.__class__.__name__})")
    if not text.strip():
        raise UsageError(f"{path}: file is empty")
    if kind == "auto":
        kind = "html" if re.search(r"<\s*(html|head|body|script|!doctype)", text, re.I) else "json"
    if kind == "html":
        blocks = extract_jsonld_from_html(text)
        if not blocks:
            return [], "html"
        return blocks, "html"
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise UsageError(f"{path}: not JSON or HTML with JSON-LD ({e.msg} line {e.lineno})")
    return (data if isinstance(data, list) else [data]), "json"


def validate(path, kind="auto"):
    blocks, kind = load_blocks(path, kind)
    results, findings = [], []
    if not blocks:
        findings.append(_issue("High", "no_jsonld", "page", "no <script type=\"application/ld+json\"> block found",
                               "add JSON-LD, e.g.: python3 scripts/schema_generator.py --type Article --title ... --author ... --date ..."))
    for i, b in enumerate(blocks):
        iss = validate_schema_block(b)
        t = b.get("@type", "@graph" if isinstance(b, dict) and "@graph" in b else "unknown") if isinstance(b, dict) else "unknown"
        results.append({"index": i, "type": t, "issue_count": len(iss), "issues": iss})
        findings.extend(iss)
    actionable = [f for f in findings if f["severity"] in ("Critical", "High", "Medium")]
    return {"source": str(path), "format_read": kind, "blocks_read": len(blocks), "results": results, "page_findings": [f for f in findings if f["rule"] == "no_jsonld"],
            "findings": len(actionable), "verdict": "PASS" if not actionable else f"FIX {len(actionable)} issues"}


def main():
    p = argparse.ArgumentParser(description="Validate JSON-LD structured data (file or HTML page)")
    p.add_argument("input", nargs="?", help="JSON-LD file or HTML page (auto-detected)")
    p.add_argument("--file", help="JSON-LD file (legacy flag)")
    p.add_argument("--html", help="HTML page (legacy flag)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    src, kind = (a.html, "html") if a.html else (a.file, "json") if a.file else (a.input, "auto")
    if not src:
        print("Error: give a file path (JSON-LD or HTML)", file=sys.stderr)
        return 2
    try:
        out = validate(src, kind)
    except UsageError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    if fmt == "json":
        print(json.dumps(out, indent=2))
    else:
        print(f"Read {out['blocks_read']} JSON-LD block(s) from {out['source']} ({out['format_read']})")
        for r in out["results"]:
            print(f"\nBlock {r['index'] + 1}: {r['type']} - {r['issue_count']} issue(s)")
            for i in r["issues"]:
                q = f" [value: {i['quote']}]" if "quote" in i else ""
                print(f"  [{i['severity']}] {i['path']}: {i['detail']}{q}\n      fix: {i['fix']}")
        for i in out["page_findings"]:
            print(f"\n[{i['severity']}] {i['path']}: {i['detail']}\n      fix: {i['fix']}")
        print(f"\n{out['verdict']}")
    return 0 if out["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
