#!/usr/bin/env python3
"""Schema JSON-LD Generator.

Builds paste-ready JSON-LD from the values you pass. It never invents data:
a required value you do not supply stops the run (exit 2) and names the flag;
optional blocks (ratings, geo, sameAs ...) appear only when you supply them.
The result is checked with the validator in this folder before printing.

Usage:
    python3 scripts/schema_generator.py --type Article --title "My Post" --author "Jane Doe" --date 2026-03-01
    python3 scripts/schema_generator.py --type FAQPage --questions "What is X?|X is ..." --format json
    python3 scripts/schema_generator.py --list-types

Exit codes: 0 generated, 2 missing/invalid input or unsupported type.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schema_validator import validate_schema_block, DATE_RE  # noqa: E402

SUPPORTED_TYPES = {
    "Article": "Blog posts, news, guides",
    "FAQPage": "Visible Q&A pairs (no Google rich result since May 2026)",
    "HowTo": "Step-by-step tutorials (no Google rich result since Sept 2023)",
    "Product": "Product pages with a price",
    "Organization": "Company/brand homepage",
    "Person": "Author or team member pages",
    "LocalBusiness": "Business with a street address",
    "BreadcrumbList": "Navigation breadcrumb trail",
    "Event": "Events with dates and a location",
    "WebSite": "Site name/URL (sitelinks search box retired Nov 2024)",
}

REQUIRED = {
    "Article": ["title", "author", "date"],
    "FAQPage": ["questions"],
    "HowTo": ["title", "steps"],
    "Product": ["title", "image"],
    "Organization": ["name", "url"],
    "Person": ["author"],
    "LocalBusiness": ["name", "street", "city", "country"],
    "BreadcrumbList": ["breadcrumbs"],
    "Event": ["title", "date", "location"],
    "WebSite": ["name", "url"],
}
FLAG = {"title": "--title", "author": "--author", "date": "--date", "questions": "--questions",
        "steps": "--steps", "image": "--image", "name": "--name", "url": "--url", "street": "--street",
        "city": "--city", "country": "--country", "breadcrumbs": "--breadcrumbs", "location": "--location"}


class InputError(Exception):
    pass


def put(d, k, v):
    if v not in (None, "", []):
        d[k] = v


def build(t, a):
    s = {"@context": "https://schema.org", "@type": t}
    if t == "Article":
        s["headline"] = a["title"]
        put(s, "description", a.get("description"))
        author = {"@type": "Person", "name": a["author"]}
        put(author, "url", a.get("author_url"))
        s["author"] = author
        s["datePublished"] = a["date"]
        s["dateModified"] = a.get("modified") or a["date"]
        put(s, "image", a.get("image"))
        if a.get("publisher"):
            pub = {"@type": "Organization", "name": a["publisher"]}
            if a.get("logo"):
                pub["logo"] = {"@type": "ImageObject", "url": a["logo"]}
            s["publisher"] = pub
    elif t == "FAQPage":
        s["mainEntity"] = [{"@type": "Question", "name": q["q"],
                            "acceptedAnswer": {"@type": "Answer", "text": q["a"]}} for q in a["questions"]]
    elif t == "HowTo":
        s["name"] = a["title"]
        put(s, "description", a.get("description"))
        put(s, "totalTime", a.get("time"))
        put(s, "image", a.get("image"))
        s["step"] = [{"@type": "HowToStep", "name": x["q"], "text": x["a"]} for x in a["steps"]]
    elif t == "Product":
        s["name"] = a["title"]
        s["image"] = a["image"]
        put(s, "description", a.get("description"))
        if a.get("brand"):
            s["brand"] = {"@type": "Brand", "name": a["brand"]}
        if a.get("price"):
            offer = {"@type": "Offer", "price": a["price"], "priceCurrency": a["currency"]}
            put(offer, "availability", a.get("availability"))
            put(offer, "url", a.get("url"))
            s["offers"] = offer
        if a.get("rating"):
            s["aggregateRating"] = {"@type": "AggregateRating", "ratingValue": a["rating"], "reviewCount": a["reviews"]}
    elif t == "Organization":
        s["name"], s["url"] = a["name"], a["url"]
        put(s, "logo", a.get("logo"))
        put(s, "description", a.get("description"))
        put(s, "sameAs", a.get("same_as"))
        if a.get("email"):
            s["contactPoint"] = {"@type": "ContactPoint", "contactType": "customer service", "email": a["email"]}
    elif t == "Person":
        s["name"] = a["author"]
        put(s, "url", a.get("url"))
        put(s, "jobTitle", a.get("job_title"))
        if a.get("company"):
            s["worksFor"] = {"@type": "Organization", "name": a["company"]}
        put(s, "sameAs", a.get("same_as"))
    elif t == "LocalBusiness":
        s["name"] = a["name"]
        put(s, "url", a.get("url"))
        put(s, "telephone", a.get("phone"))
        put(s, "image", a.get("image"))
        addr = {"@type": "PostalAddress", "streetAddress": a["street"], "addressLocality": a["city"],
                "addressCountry": a["country"]}
        put(addr, "addressRegion", a.get("region"))
        put(addr, "postalCode", a.get("postal_code"))
        s["address"] = addr
        if a.get("lat") is not None and a.get("lng") is not None:
            s["geo"] = {"@type": "GeoCoordinates", "latitude": a["lat"], "longitude": a["lng"]}
    elif t == "BreadcrumbList":
        s["itemListElement"] = [{"@type": "ListItem", "position": i + 1, "name": b["q"], "item": b["a"]}
                                for i, b in enumerate(a["breadcrumbs"])]
    elif t == "Event":
        s["name"] = a["title"]
        s["startDate"] = a["date"]
        put(s, "endDate", a.get("end_date"))
        place = {"@type": "Place", "name": a["location"]}
        put(place, "address", a.get("address"))
        s["location"] = place
        put(s, "description", a.get("description"))
        if a.get("organizer"):
            s["organizer"] = {"@type": "Organization", "name": a["organizer"]}
    elif t == "WebSite":
        s["name"], s["url"] = a["name"], a["url"]
        if a.get("search_url"):
            s["potentialAction"] = {"@type": "SearchAction",
                                    "target": {"@type": "EntryPoint", "urlTemplate": a["search_url"]},
                                    "query-input": "required name=search_term_string"}
    return s


def pairs(items, flag, sep="|"):
    out = []
    for it in items:
        parts = it.split(sep, 1)
        if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
            raise InputError(f"{flag} item must look like 'Left{sep}Right', got: {it!r}")
        out.append({"q": parts[0].strip(), "a": parts[1].strip()})
    return out


def check_values(a):
    for k in ("date", "modified", "end_date"):
        v = a.get(k)
        if v and not DATE_RE.match(v):
            raise InputError(f"--{k.replace('_', '-')} {v!r} is not ISO 8601 (use YYYY-MM-DD or YYYY-MM-DDThh:mm:ss+00:00)")
    for k in ("url", "image", "logo", "author_url", "search_url"):
        v = a.get(k)
        if v and not v.startswith(("http://", "https://")):
            raise InputError(f"--{k.replace('_', '-')} {v!r} must be an absolute http(s) URL")
    if a.get("price"):
        try:
            float(a["price"])
        except ValueError:
            raise InputError(f"--price {a['price']!r} must be a number like 49.00")
        if not a.get("currency") or not re.fullmatch(r"[A-Z]{3}", a["currency"]):
            raise InputError("--price needs --currency as a 3-letter ISO 4217 code (e.g. EUR)")
    if bool(a.get("rating")) != bool(a.get("reviews")):
        raise InputError("--rating and --reviews must be given together (real figures from your page)")
    for k in ("rating", "reviews"):
        if a.get(k):
            try:
                float(a[k])
            except ValueError:
                raise InputError(f"--{k} {a[k]!r} must be a number")
    if (a.get("lat") is None) != (a.get("lng") is None):
        raise InputError("--lat and --lng must be given together")


def main():
    p = argparse.ArgumentParser(description="Generate JSON-LD from the values you supply (no invented data)")
    p.add_argument("--type", help="Schema type; see --list-types")
    p.add_argument("--list-types", action="store_true")
    for f in ("title", "name", "author", "author-url", "description", "url", "image", "date", "modified", "end-date",
              "publisher", "logo", "brand", "price", "currency", "availability", "rating", "reviews", "email",
              "phone", "job-title", "company", "street", "city", "region", "postal-code", "country", "location",
              "address", "organizer", "search-url", "time"):
        p.add_argument("--" + f)
    p.add_argument("--lat", type=float)
    p.add_argument("--lng", type=float)
    p.add_argument("--same-as", nargs="+", help="official profile URLs")
    p.add_argument("--questions", nargs="+", help="'Question|Answer' pairs, text visible on the page")
    p.add_argument("--steps", nargs="+", help="'Step title|Step text' pairs")
    p.add_argument("--breadcrumbs", nargs="+", help="'Name|https://url' items, home first")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    ns = p.parse_args()
    fmt = "json" if ns.json else ns.format

    if ns.list_types:
        if fmt == "json":
            print(json.dumps(SUPPORTED_TYPES, indent=2))
        else:
            for t, d in SUPPORTED_TYPES.items():
                print(f"{t:<16} {d}")
        return 0
    try:
        if not ns.type:
            raise InputError("--type is required (see --list-types)")
        if ns.type not in REQUIRED:
            raise InputError(f"unsupported type {ns.type!r}; choose one of: {', '.join(REQUIRED)}")
        a = {k: v for k, v in vars(ns).items() if v is not None}
        if ns.questions:
            a["questions"] = pairs(ns.questions, "--questions")
        if ns.steps:
            a["steps"] = pairs(ns.steps, "--steps")
        if ns.breadcrumbs:
            a["breadcrumbs"] = pairs(ns.breadcrumbs, "--breadcrumbs")
        missing = [FLAG[k] for k in REQUIRED[ns.type] if not a.get(k)]
        if missing:
            raise InputError(f"{ns.type} needs {', '.join(missing)} (values are never invented)")
        check_values(a)
        schema = build(ns.type, a)
    except InputError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2

    issues = [i for i in validate_schema_block(schema) if i["severity"] in ("Critical", "High", "Medium")]
    notes = [f"{i['path']}: {i['detail']} (fix: {i['fix']})" for i in issues]
    html = '<script type="application/ld+json">\n' + json.dumps(schema, indent=2, ensure_ascii=False) + "\n</script>"
    if fmt == "json":
        print(json.dumps({"type": ns.type, "jsonld": schema, "html": html, "validator_notes": notes}, indent=2,
                         ensure_ascii=False))
    else:
        print(f"<!-- {ns.type} JSON-LD: paste into <head> -->")
        print(html)
        if notes:
            print("\nOptional fields not supplied (validator notes):")
            for n in notes:
                print(f"  - {n}")
        print(f"\nGENERATED {ns.type} from your values. Check it at https://search.google.com/test/rich-results before deploying.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
