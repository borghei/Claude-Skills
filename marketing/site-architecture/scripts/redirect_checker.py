#!/usr/bin/env python3
"""
URL checker for migrations: URL hygiene per URL, and (opt-in) live redirect chains.

Default is offline: patterns only, no network. Add --live to send HEAD requests and
follow redirects (this is the only network use).

Usage:
    python3 redirect_checker.py urls.txt
    python3 redirect_checker.py --url https://example.com/Old_Page --format json
    python3 redirect_checker.py urls.txt --live

Exit codes: 0 no findings, 1 findings, 2 unusable input.
Thresholds (3 levels max, 2 hops max) are internal heuristics from SKILL.md.
"""
import argparse
import http.client
import json
import re
import ssl
import sys
from pathlib import Path
from urllib.parse import urlparse, urljoin, urlunparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from urlsource import valid_url, fail  # noqa: E402


def check_patterns(url):
    p = urlparse(url)
    segs = [s for s in p.path.split('/') if s]
    out = []

    def add(rule, sev, detail, fix):
        out.append({"rule": rule, "severity": sev, "quote": url, "detail": detail, "fix": fix})

    if p.scheme == 'http':
        add("no-https", "High", "URL uses http://", f"Redirect to https://{url[7:]}")
    if len(segs) > 3:
        add("deep-url", "Medium", f"{len(segs)} path levels (heuristic max 3)",
            f"Flatten to /{segs[0]}/{segs[-1]} and 301 the old URL")
    if p.path != p.path.lower():
        add("uppercase", "Medium", "path has uppercase characters (duplicate-URL risk)",
            f"301 to {urlunparse(p._replace(path=p.path.lower().replace('_', '-')))}")
    if '_' in p.path:
        add("underscore", "Low", "path uses underscores (not word separators for Google)",
            f"301 to {urlunparse(p._replace(path=p.path.lower().replace('_', '-')))}")
    if p.query:
        add("query-params", "Medium", f"query string '{p.query}'",
            f"Canonicalise to {urlunparse(p._replace(query=''))} or block the parameter")
    if re.search(r'\.(php|asp|aspx|jsp|cgi)$', p.path, re.I):
        clean = re.sub(r'\.(php|asp|aspx|jsp|cgi)$', '', p.path, flags=re.I) or '/'
        add("legacy-extension", "Low", "legacy file extension", f"Serve {clean} and 301 the old path")
    if '//' in p.path:
        add("double-slash", "Medium", "double slash in path", f"301 to {urlunparse(p._replace(path=re.sub('/+', '/', p.path)))}")
    if re.search(r'/\d{4,}', p.path):
        add("numeric-id", "Low", "numeric ID in path", "Use a descriptive slug and 301 the ID URL to it")
    return segs, out


def follow(url, max_hops=10):
    chain, findings, seen, cur = [], [], set(), url
    for hop in range(1, max_hops + 1):
        if cur in seen:
            findings.append({"rule": "redirect-loop", "severity": "High", "quote": cur,
                             "detail": f"loop at {cur}", "fix": "Break the loop: point the last redirect at a 200 page"})
            break
        seen.add(cur)
        p = urlparse(cur)
        try:
            conn = (http.client.HTTPSConnection(p.netloc, timeout=10, context=ssl.create_default_context())
                    if p.scheme == 'https' else http.client.HTTPConnection(p.netloc, timeout=10))
            conn.request('HEAD', (p.path or '/') + ('?' + p.query if p.query else ''), headers={'User-Agent': 'Architecture-Audit/1.0'})
            r = conn.getresponse()
            status, loc = r.status, r.getheader('Location', '')
            conn.close()
        except Exception as e:
            chain.append({"hop": hop, "url": cur, "status": "error", "error": str(e)})
            findings.append({"rule": "unreachable", "severity": "High", "quote": cur, "detail": f"request failed: {e}",
                             "fix": "Check DNS/TLS for this host, then re-run"})
            break
        chain.append({"hop": hop, "url": cur, "status": status})
        if status in (301, 302, 303, 307, 308) and loc:
            if status in (302, 303, 307):
                findings.append({"rule": "temporary-redirect", "severity": "High", "quote": cur,
                                 "detail": f"{status} at hop {hop} (temporary)", "fix": "Use 301 (or 308) if the move is permanent"})
            cur = urljoin(cur, loc)
        else:
            if status >= 400:
                findings.append({"rule": "bad-status", "severity": "High", "quote": cur, "detail": f"final status {status}",
                                 "fix": "Redirect to the nearest live page or restore the page"})
            break
    hops = max(len(chain) - 1, 0)
    if hops > 2:
        findings.append({"rule": "long-chain", "severity": "High", "quote": url,
                         "detail": f"{hops} hops (heuristic max 2)", "fix": f"Point {url} straight at {chain[-1]['url']} with one 301"})
    return {"hops": hops, "final_url": chain[-1]["url"] if chain else url, "chain": chain}, findings


def main():
    ap = argparse.ArgumentParser(description="Check URLs for architecture issues; --live also follows redirects")
    ap.add_argument("input", nargs="?", help="file with one URL per line")
    ap.add_argument("--file", "--input", dest="file", help="same as the positional argument")
    ap.add_argument("--url", help="single URL")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--live", action="store_true", help="send HEAD requests and follow redirects (network)")
    ap.add_argument("--patterns-only", action="store_true", help="legacy no-op: offline is the default")
    a = ap.parse_args()
    if a.patterns_only and a.live:
        fail("--patterns-only and --live contradict each other")
    fmt = "json" if a.json else a.format
    path = a.file or a.input
    if a.url:
        raw = [a.url]
    elif path:
        fp = Path(path)
        if not fp.exists():
            fail(f"{path}: file not found")
        try:
            text = fp.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            fail(f"{path}: cannot read as UTF-8 text")
        raw = [l.strip() for l in text.splitlines() if l.strip() and not l.strip().startswith('#')]
    else:
        fail("no input: pass a URL file or --url")
    if not raw:
        fail("no URLs in input")
    urls = [u for u in raw if valid_url(u)]
    bad = [u for u in raw if not valid_url(u)]
    if not urls:
        fail(f"no valid http(s) URLs found ({len(raw)} lines read, first: {raw[0][:60]!r})")

    results, sl = [], {"with": [], "without": []}
    for u in urls:
        segs, issues = check_patterns(u)
        p = urlparse(u)
        if segs:
            (sl["with"] if p.path.endswith('/') else sl["without"]).append(u)
        r = {"url": u, "depth": len(segs), "issues": issues}
        if a.live:
            r["redirect"], extra = follow(u)
            issues.extend(extra)
        results.append(r)
    global_issues = []
    for u in bad:
        global_issues.append({"rule": "not-a-url", "severity": "Medium", "quote": u, "detail": "line is not an http(s) URL with a host",
                              "fix": f"Write it as https://<host>/<path>, or remove the line"})
    if sl["with"] and sl["without"]:
        minor = sl["with"] if len(sl["with"]) < len(sl["without"]) else sl["without"]
        global_issues.append({"rule": "trailing-slash", "severity": "Medium", "quote": minor[0],
                              "detail": f"{len(sl['with'])} URLs end in '/', {len(sl['without'])} do not",
                              "fix": f"Choose one convention and 301 the minority, starting with {minor[0]}"})
    total = sum(len(r["issues"]) for r in results) + len(global_issues)
    clean = sum(1 for r in results if not r["issues"])
    verdict = "PASS" if total == 0 else f"FIX {total} issue{'s' if total != 1 else ''}"
    allf = global_issues + [i for r in results for i in r["issues"]]
    order = {"High": 0, "Medium": 1, "Low": 2}
    top = sorted(allf, key=lambda f: order[f["severity"]])[:3]
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": {"urls": len(urls), "skipped": len(bad), "live": a.live},
                          "clean_urls": clean, "global_issues": global_issues, "results": results,
                          "next_actions": [f["fix"] for f in top]}, indent=2))
    else:
        print(f"Read {len(urls)} URLs ({'live redirect check' if a.live else 'offline pattern check'}); {clean} clean")
        for g in global_issues:
            print(f"[{g['severity']}] {g['rule']}: {g['detail']} -- {g['quote']}\n  Fix: {g['fix']}")
        for r in results:
            if r["issues"]:
                print(f"\n{r['url']}")
                for i in r["issues"]:
                    print(f"  [{i['severity']}] {i['rule']}: {i['detail']}\n    Fix: {i['fix']}")
            if a.live and r["redirect"]["hops"]:
                print(f"  {r['redirect']['hops']} hops -> {r['redirect']['final_url']}")
        if top:
            print("\nNext actions:")
            for i, f in enumerate(top, 1):
                print(f"  {i}. {f['fix']}")
        print(f"\n{verdict}")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
