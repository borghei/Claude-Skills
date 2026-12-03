#!/usr/bin/env python3
"""
Sitemap analyzer: URL depth, URL hygiene and duplicate-after-normalisation checks.

Reads an XML sitemap (or a plain list of URLs). URL depth is the number of path
segments; it approximates, but is not, click depth from the homepage.

Usage:
    python3 sitemap_analyzer.py sitemap.xml
    python3 sitemap_analyzer.py --file sitemap.xml --format json --depth-report

Exit codes: 0 no findings, 1 findings, 2 unusable input.
Thresholds are internal heuristics from SKILL.md (4+ levels deep, one trailing-slash
convention, lowercase, hyphens), not measured Google limits.
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import urlparse, urlunparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from urlsource import load_urls, UsageError, fail  # noqa: E402


def nurl(n):
    return f"{n} URL" + ("" if n == 1 else "s")


def segs(url):
    return [s for s in urlparse(url).path.split('/') if s]


def fix_url(url):
    """Lowercase path, hyphens for underscores, query dropped."""
    p = urlparse(url)
    path = p.path.lower().replace('_', '-')
    return urlunparse((p.scheme, p.netloc, path, '', '', ''))


def analyze(urls):
    findings = []
    depth = Counter(len(segs(u)) for u in urls)
    examples = defaultdict(list)
    for u in urls:
        d = len(segs(u))
        if len(examples[d]) < 3:
            examples[d].append(u)

    def add(rule, severity, offenders, detail, fix):
        findings.append({"rule": rule, "severity": severity, "count": len(offenders),
                         "quote": offenders[:3], "detail": detail, "fix": fix})

    deep = [u for u in urls if len(segs(u)) >= 4]
    if deep:
        s = segs(deep[0])
        flat = f"/{s[0]}/{s[-1]}"
        add("deep-url", "High", deep,
            f"{len(deep)} of {nurl(len(urls))} ({round(len(deep)/len(urls)*100,1)}%) are 4+ path levels deep (SKILL.md heuristic: 3 max)",
            f"Flatten, e.g. {urlparse(deep[0]).path} -> {flat} (301 the old URL); keep a middle directory only if it is a real ranking page")

    upper = [u for u in urls if urlparse(u).path != urlparse(u).path.lower()]
    if upper:
        add("uppercase", "Medium", upper, f"uppercase path characters in {nurl(len(upper))}",
            f"Lowercase and 301: {upper[0]} -> {fix_url(upper[0])}")

    under = [u for u in urls if '_' in urlparse(u).path]
    if under:
        add("underscore", "Low", under, f"underscores in {nurl(len(under))} (not word separators for Google)",
            f"Use hyphens and 301: {under[0]} -> {fix_url(under[0])}")

    params = [u for u in urls if urlparse(u).query]
    if params:
        add("query-params", "Medium", params, f"query parameters on {nurl(len(params))}",
            f"Add rel=canonical to the clean URL or drop from sitemap: {urlunparse(urlparse(params[0])._replace(query=''))}")

    with_sl = [u for u in urls if urlparse(u).path.endswith('/') and urlparse(u).path != '/']
    without = [u for u in urls if urlparse(u).path not in ('', '/') and not urlparse(u).path.endswith('/')]
    if with_sl and without:
        major, minor, want = (without, with_sl, "no trailing slash") if len(without) >= len(with_sl) else (with_sl, without, "trailing slash")
        u = minor[0]
        target = u.rstrip('/') if want == "no trailing slash" else u + '/'
        add("trailing-slash", "Medium", minor,
            f"{nurl(len(with_sl))} ending in '/', {len(without)} do not; majority convention is {want}",
            f"Pick {want} and 301 the {len(minor)} others, e.g. {u} -> {target}")

    hosts = Counter(urlparse(u).netloc.lower() for u in urls)
    if len(hosts) > 1:
        top = hosts.most_common(1)[0][0]
        other = [u for u in urls if urlparse(u).netloc.lower() != top]
        add("multiple-hosts", "High", other, f"URLs span {len(hosts)} hosts: {', '.join(sorted(hosts))}",
            f"A sitemap should list one host; move the {nurl(len(other))} on other hosts to their own sitemap or remove them")

    schemes = {urlparse(u).scheme for u in urls}
    if 'http' in schemes and 'https' in schemes:
        http = [u for u in urls if u.startswith('http://')]
        add("mixed-scheme", "High", http, f"http:// on {nurl(len(http))} alongside https://",
            f"Use https only: {http[0]} -> https://{http[0][7:]}")

    norm = defaultdict(list)
    for u in urls:
        p = urlparse(u)
        norm[(p.netloc.lower(), p.path.lower().rstrip('/') or '/')].append(u)
    dups = [v for v in norm.values() if len(set(v)) > 1 or len(v) > 1]
    if dups:
        flat = [x for v in dups for x in v]
        add("duplicates", "High", flat,
            f"{len(dups)} URL groups differ only by case, trailing slash or are listed twice, e.g. {dups[0][0]} and {dups[0][1]}",
            f"Keep one canonical form and remove the other from the sitemap: keep {dups[0][0]}")
    return depth, examples, findings


def main():
    ap = argparse.ArgumentParser(description="Analyze a sitemap (or URL list) for architecture issues")
    ap.add_argument("input", nargs="?", help="sitemap.xml or URL list")
    ap.add_argument("--file", "--input", dest="file", help="same as the positional argument")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--depth-report", action="store_true", help="include example URLs per depth")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    path = a.file or a.input
    if not path:
        fail("no input: pass a sitemap file")
    try:
        urls, notes = load_urls(path)
    except UsageError as e:
        fail(str(e))
    depth, examples, findings = analyze(urls)
    order = {"High": 0, "Medium": 1, "Low": 2}
    findings.sort(key=lambda f: order[f["severity"]])
    sections = Counter(segs(u)[0] for u in urls if segs(u))
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": {"urls": len(urls), "notes": notes},
                          "depth_distribution": dict(sorted(depth.items())),
                          "sections": dict(sections.most_common(20)), "findings": findings,
                          "next_actions": [f["fix"] for f in findings[:3]]}, indent=2))
    else:
        print(f"Read {nurl(len(urls))} from {path}")
        for n in notes:
            print(f"  note: {n}")
        print("URL depth (path segments; approximates, not click depth):")
        for d in sorted(depth):
            print(f"  depth {d}: {depth[d]} ({round(depth[d]/len(urls)*100,1)}%)")
            if a.depth_report:
                for u in examples[d]:
                    print(f"      {u}")
        print("Top sections: " + ", ".join(f"/{k}/ {v}" for k, v in sections.most_common(8)))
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
