#!/usr/bin/env python3
"""
Section and hub mapper: groups sitemap URLs by first path segment, checks that each
real section has a hub page, and prints the hub -> spoke linking plan.

A sitemap lists pages, not links, so this tool cannot detect orphan pages or
measure link equity; it only checks structure. Crawl data is needed for orphans.

Usage:
    python3 link_mapper.py sitemap.xml
    python3 link_mapper.py --urls urls.txt --format json --min-section 3

Exit codes: 0 every section has a hub, 1 hubless sections found, 2 unusable input.
"min-section" (default 3 pages) is an internal heuristic for "big enough to need a hub".
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from urlsource import load_urls, UsageError, fail  # noqa: E402


def segs(url):
    return [s for s in urlparse(url).path.split('/') if s]


def main():
    ap = argparse.ArgumentParser(description="Map sitemap sections, hubs and the hub-to-spoke linking plan")
    ap.add_argument("input", nargs="?", help="sitemap.xml or URL list")
    ap.add_argument("--sitemap", "--urls", "--input", dest="file", help="same as the positional argument")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--hub-analysis", action="store_true", help="list every spoke under each hub (default: first 5)")
    ap.add_argument("--min-section", type=int, default=3, help="pages a section needs before a missing hub is flagged (default 3)")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    path = a.file or a.input
    if not path:
        fail("no input: pass a sitemap or URL list")
    try:
        urls, notes = load_urls(path)
    except UsageError as e:
        fail(str(e))

    sections = defaultdict(list)
    home = []
    for u in urls:
        s = segs(u)
        if s:
            sections[s[0].lower()].append(u)
        else:
            home.append(u)
    plan, findings = [], []
    for name, members in sorted(sections.items(), key=lambda kv: -len(kv[1])):
        hub = next((u for u in members if len(segs(u)) == 1 and not urlparse(u).query), None)
        spokes = sorted(u for u in members if u != hub)
        plan.append({"section": name, "pages": len(members), "hub": hub, "spokes": spokes})
        if hub is None and len(members) >= a.min_section:
            host = urlparse(members[0])
            findings.append({
                "rule": "missing-hub", "severity": "High", "section": name, "pages": len(members),
                "quote": members[:3],
                "detail": f"/{name}/ has {len(members)} pages but no /{name} or /{name}/ page in the sitemap",
                "fix": f"Publish {host.scheme}://{host.netloc}/{name}/ as a pillar page that links to all {len(members)} pages, "
                       f"and link each of them back up to it",
            })
    if not home:
        findings.append({"rule": "no-homepage", "severity": "Medium", "quote": [], "detail": "No homepage URL (path '/') in the sitemap",
                         "fix": "Add the homepage to the sitemap so hub links can start there"})
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": {"urls": len(urls), "sections": len(sections), "notes": notes},
                          "linking_plan": plan, "findings": findings,
                          "next_actions": [f["fix"] for f in findings[:3]]}, indent=2))
    else:
        print(f"Read {len(urls)} URL{"" if len(urls) == 1 else "s"} from {path}: {len(sections)} sections")
        for n in notes:
            print(f"  note: {n}")
        print("\nHub -> spoke plan (hub links down to every spoke; each spoke links up to the hub):")
        for p in plan:
            print(f"  /{p['section']}/  hub: {p['hub'] or 'MISSING'}  spokes: {len(p['spokes'])}")
            shown = p["spokes"] if a.hub_analysis else p["spokes"][:5]
            for sp in shown:
                print(f"      -> {sp}")
            if len(shown) < len(p["spokes"]):
                print(f"      ... {len(p['spokes']) - len(shown)} more (use --hub-analysis)")
        for f in findings:
            print(f"\n[{f['severity']}] {f['rule']}: {f['detail']}")
            for q in f["quote"]:
                print(f"    {q}")
            print(f"  Fix: {f['fix']}")
        if findings:
            print("\nNext actions:")
            for i, f in enumerate(findings[:3], 1):
                print(f"  {i}. {f['fix']}")
        print(f"\n{verdict}")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
