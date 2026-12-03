#!/usr/bin/env python3
"""
XML Sitemap Analyzer

Checks an XML sitemap (urlset or sitemap index) against the sitemaps.org
protocol and the Google sitemap guidelines: duplicates, invalid or future
lastmod dates, invalid changefreq/priority, relative URLs, parameterised URLs,
http entries on an https site, several hosts in one file, and the 50,000-URL /
50 MB limits (sitemaps.org protocol). Each finding quotes the entry and gives
the corrected XML element.

Usage:
    python3 sitemap_analyzer.py --file sitemap.xml
    python3 sitemap_analyzer.py --file sitemap.xml --format json --check-urls
    python3 sitemap_analyzer.py --sitemap https://example.com/sitemap.xml   (network)

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input (missing file,
XML that does not parse, or a root that is not <urlset>/<sitemapindex>).
"""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse

MAX_URLS = 50000
MAX_BYTES = 50 * 1024 * 1024
FREQS = ["always", "hourly", "daily", "weekly", "monthly", "yearly", "never"]


def local(tag):
    return tag.split("}")[-1]


def child(el, name):
    for c in el:
        if local(c.tag) == name:
            return (c.text or "").strip()
    return None


def parse_date(s):
    s = s.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y-%m-%dT%H:%M%z", "%Y-%m-%d"):
        try:
            d = datetime.strptime(re.sub(r"Z$", "+00:00", s), fmt)
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def guess_date(s):
    """Turn a non-W3C date (11/02/2026, 2026/11/02, 02.11.2026) into YYYY-MM-DD when unambiguous."""
    m = re.match(r"^(\d{4})[/.](\d{1,2})[/.](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if a > 12:
            return f"{y}-{b:02d}-{a:02d}"
        if b > 12:
            return f"{y}-{a:02d}-{b:02d}"
    return None


def analyse(entries, kind, size, today):
    F = []

    def add(rule, severity, loc, quote, problem, fix):
        F.append({"rule": rule, "severity": severity, "loc": loc, "quote": quote, "problem": problem, "fix": fix})

    tag = "sitemap" if kind == "sitemapindex" else "url"
    hosts = Counter(urlparse(e["loc"]).netloc.lower() for e in entries if urlparse(e["loc"]).netloc)
    main_host = hosts.most_common(1)[0][0] if hosts else ""
    https_site = sum(1 for e in entries if e["loc"].startswith("https://")) >= len(entries) / 2
    seen = {}
    for e in entries:
        loc = e["loc"]
        p = urlparse(loc)
        if loc in seen:
            add("duplicate", "medium", loc, f"<loc>{loc}</loc>", f"listed twice (first at entry {seen[loc]})",
                f"delete the second <{tag}> block for {loc}")
        seen.setdefault(loc, e["n"])
        if not p.scheme:
            fixed = f"https://{main_host or '[your-domain]'}{loc if loc.startswith('/') else '/' + loc}"
            add("relative-url", "high", loc, f"<loc>{loc}</loc>", "sitemap URLs must be absolute (sitemaps.org protocol)",
                f"<loc>{fixed}</loc>")
            continue
        if p.netloc.lower() != main_host and len(hosts) > 1:
            add("other-host", "high", loc, f"<loc>{loc}</loc>", f"host {p.netloc} differs from {main_host}; a sitemap "
                "may only list URLs on its own host (sitemaps.org protocol)",
                f"move it to {p.netloc}'s own sitemap, or <loc>{urlunparse(p._replace(netloc=main_host))}</loc>")
        if https_site and p.scheme == "http":
            add("http-url", "medium", loc, f"<loc>{loc}</loc>", "http:// entry in an https sitemap",
                f"<loc>https://{loc.split('://', 1)[1]}</loc>")
        if p.query and kind == "urlset":
            add("parameterised-url", "low", loc, f"<loc>{loc}</loc>", "query-string URL; list only canonical URLs",
                f"<loc>{urlunparse(p._replace(query='', fragment=''))}</loc>  (if that is the canonical)")
        lm = e.get("lastmod")
        if lm:
            d = parse_date(lm)
            if not d:
                g = guess_date(lm)
                add("invalid-lastmod", "low", loc, f"<lastmod>{lm}</lastmod>", "not W3C Datetime (YYYY-MM-DD)",
                    f"<lastmod>{g}</lastmod>" if g else "<lastmod>[YYYY-MM-DD of the last real change]</lastmod>")
            elif d.date() > today.date():
                add("future-lastmod", "medium", loc, f"<lastmod>{lm}</lastmod>", "date is in the future; engines "
                    "stop trusting lastmod that is wrong", "<lastmod>[YYYY-MM-DD of the last real change]</lastmod>")
        cf = e.get("changefreq")
        if cf is not None and cf.lower() not in FREQS:
            near = next((f for f in FREQS if f.startswith(cf.lower()[:3])), "weekly")
            add("invalid-changefreq", "low", loc, f"<changefreq>{cf}</changefreq>", f"must be one of {', '.join(FREQS)}",
                f"<changefreq>{near}</changefreq>  (or delete it: Google ignores changefreq, Google Search Central sitemap docs, 2023)")
        pr = e.get("priority")
        if pr is not None:
            try:
                ok = 0.0 <= float(pr) <= 1.0
            except ValueError:
                ok = False
            if not ok:
                add("invalid-priority", "low", loc, f"<priority>{pr}</priority>", "must be a number from 0.0 to 1.0",
                    "<priority>0.5</priority>  (or delete it: Google ignores priority, Google Search Central sitemap docs, 2023)")
    if len(entries) > MAX_URLS:
        add("too-many-urls", "critical", "", f"{len(entries)} entries", f"over {MAX_URLS} (sitemaps.org protocol)",
            f"split into {len(entries) // MAX_URLS + 1} files listed in a <sitemapindex>")
    if size and size > MAX_BYTES:
        add("too-large", "critical", "", f"{size / 1048576:.1f} MB", "over 50 MB uncompressed (sitemaps.org protocol)",
            "split into several files listed in a <sitemapindex>")
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    F.sort(key=lambda f: order[f["severity"]])
    return F, hosts


def main():
    ap = argparse.ArgumentParser(description="Check an XML sitemap for protocol and SEO problems, with corrected elements.")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--file", help="Local sitemap XML file")
    src.add_argument("--sitemap", help="Sitemap URL to fetch (network)")
    ap.add_argument("--check-urls", action="store_true", help="Also list every URL found")
    ap.add_argument("--today", help="Date to judge future/stale lastmod against (YYYY-MM-DD, default today)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    if args.file:
        try:
            data = Path(args.file).read_bytes()
        except OSError as exc:
            print(f"BLOCKED: cannot read {args.file}: {exc.strerror}", file=sys.stderr)
            return 2
    else:
        try:
            from urllib.request import Request, urlopen
            data = urlopen(Request(args.sitemap, headers={"User-Agent": "seo-audit-sitemap-analyzer"}), timeout=30).read()
        except Exception as exc:  # network adapter
            print(f"BLOCKED: cannot fetch {args.sitemap}: {exc}", file=sys.stderr)
            return 2
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        print(f"BLOCKED: {args.file or args.sitemap} is not well-formed XML ({exc})", file=sys.stderr)
        return 2
    kind = local(root.tag)
    if kind not in ("urlset", "sitemapindex"):
        print(f"BLOCKED: root element is <{kind}>, not <urlset> or <sitemapindex>", file=sys.stderr)
        return 2
    item = "url" if kind == "urlset" else "sitemap"
    entries, missing_loc = [], 0
    for n, el in enumerate((c for c in root if local(c.tag) == item), 1):
        loc = child(el, "loc")
        if not loc:
            missing_loc += 1
            continue
        entries.append({"n": n, "loc": loc, "lastmod": child(el, "lastmod"), "changefreq": child(el, "changefreq"),
                        "priority": child(el, "priority")})
    if not entries:
        print(f"BLOCKED: no <{item}><loc> entries found", file=sys.stderr)
        return 2
    today = datetime.strptime(args.today, "%Y-%m-%d").replace(tzinfo=timezone.utc) if args.today \
        else datetime.now(timezone.utc)
    F, hosts = analyse(entries, kind, len(data), today)
    if missing_loc:
        F.append({"rule": "missing-loc", "severity": "high", "loc": "", "quote": f"{missing_loc} <{item}> without <loc>",
                  "problem": "entry has no URL", "fix": f"add <loc>[absolute URL]</loc> or delete the empty <{item}>"})
    with_lm = sum(1 for e in entries if e.get("lastmod"))
    stale = sum(1 for e in entries if e.get("lastmod") and parse_date(e["lastmod"])
                and parse_date(e["lastmod"]) < today - timedelta(days=365))
    verdict = "PASS" if not F else f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}"
    seen, nxt = set(), []
    for f in F:
        if f["rule"] not in seen and len(nxt) < 3:
            seen.add(f["rule"])
            nxt.append(f"{f['rule']} ({sum(1 for g in F if g['rule'] == f['rule'])}): {f['fix']}")
    report = {"verdict": verdict,
              "read": {"source": args.file or args.sitemap, "type": kind, "entries": len(entries), "bytes": len(data),
                       "hosts": dict(hosts), "with_lastmod": with_lm, "lastmod_over_1_year": stale},
              "findings": F, "next_actions": nxt}
    if args.check_urls:
        report["urls"] = [e["loc"] for e in entries]
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if F else 0
    rd = report["read"]
    L = [verdict, f"Read {rd['source']}: <{kind}> with {rd['entries']} entries, {rd['bytes'] / 1024:.1f} KB, "
                  f"hosts: {', '.join(rd['hosts'])}; lastmod on {with_lm}/{len(entries)}"
                  + (f", {stale} older than a year (info only)" if stale else "")]
    for i, f in enumerate(F, 1):
        L.append(f"{i}. [{f['severity']}] {f['rule']}" + (f" {f['loc']}" if f["loc"] else ""))
        L.append(f"   Found: {f['quote']}")
        L.append(f"   Why:   {f['problem']}")
        L.append(f"   Fix:   {f['fix']}")
    if nxt:
        L += ["", "Next actions"] + [f"{i}. {a}" for i, a in enumerate(nxt, 1)]
    if args.check_urls:
        L += ["", "URLs"] + [f"  {u}" for u in report["urls"]]
    print("\n".join(L))
    return 1 if F else 0


if __name__ == "__main__":
    sys.exit(main())
