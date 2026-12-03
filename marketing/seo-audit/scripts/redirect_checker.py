#!/usr/bin/env python3
"""
Redirect Checker

Two modes:

  --map FILE   Offline. Reads a redirect map exported from a crawler, CMS or
               server config (CSV: source,status,target; a header row is
               optional) and finds chains, loops, temporary redirects used for
               permanent moves, redirects to dead pages and https->http hops.
               Prints a corrected map you can paste back.
  --url / --file
               Network adapter. Follows live redirects hop by hop with HEAD
               requests. Add --patterns-only to skip the network and only check
               the URL strings (http, uppercase path, query parameters).

Usage:
    python3 redirect_checker.py --map redirects.csv
    python3 redirect_checker.py --map redirects.csv --format json
    python3 redirect_checker.py --url https://example.com/old-page
    python3 redirect_checker.py --file urls.txt --patterns-only

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input (or every live
check failed to connect).
"""

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse, urljoin, urlunparse

REDIRECT = {301, 302, 303, 307, 308}


# ----------------------------------------------------------------- offline map

def read_map(text):
    rows, bad = [], []
    for n, rec in enumerate(csv.reader(io.StringIO(text)), 1):
        rec = [c.strip() for c in rec]
        if not rec or not any(rec) or rec[0].startswith("#"):
            continue
        if n == 1 and not any(c.isdigit() for c in "".join(rec[1:2])):
            continue  # header
        if len(rec) < 2:
            bad.append((n, ",".join(rec), "needs source,status[,target]"))
            continue
        src, status = rec[0], rec[1]
        tgt = rec[2] if len(rec) > 2 else ""
        if not status.isdigit() or not (100 <= int(status) <= 599):
            bad.append((n, ",".join(rec), f"status '{status}' is not an HTTP code"))
            continue
        st = int(status)
        if st in REDIRECT and not tgt:
            bad.append((n, ",".join(rec), f"{st} with no target"))
            continue
        rows.append({"line": n, "source": src, "status": st, "target": urljoin(src, tgt) if tgt else ""})
    return rows, bad


def key(u):
    p = urlparse(u)
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path or "/", "", p.query, ""))


def analyse_map(rows):
    by_src = {}
    for r in rows:
        by_src.setdefault(key(r["source"]), r)
    F, fixed = [], {}

    def add(rule, severity, r, quote, problem, fix_row):
        F.append({"rule": rule, "severity": severity, "line": r["line"], "quote": quote, "problem": problem,
                  "fix": fix_row})

    for r in rows:
        if r["status"] not in REDIRECT:
            continue
        chain, seen, cur, loop = [r["source"]], {key(r["source"])}, r, False
        while cur and cur["status"] in REDIRECT:
            nxt = cur["target"]
            chain.append(nxt)
            if key(nxt) in seen:
                loop = True
                break
            seen.add(key(nxt))
            cur = by_src.get(key(nxt))
        final = by_src.get(key(chain[-1]))
        final_status = final["status"] if final and not loop else (None if not loop else "loop")
        status = 301 if r["status"] in (301, 302, 303) else 308
        if loop:
            add("redirect-loop", "critical", r, " -> ".join(chain), "the chain returns to a URL it already visited; "
                "the page never loads", f"{r['source']},{status},[live URL that replaces it]")
            fixed[r["line"]] = (r["source"], status, "[live URL that replaces it]")
            continue
        target = chain[-1]
        if final_status and final_status >= 400:
            add("redirect-to-dead", "high", r, " -> ".join(chain) + f" ({final_status})",
                f"ends on a {final_status} page", f"{r['source']},{status},[live replacement for {target}]")
            fixed[r["line"]] = (r["source"], status, f"[live replacement for {target}]")
            continue
        insecure = urlparse(r["source"]).scheme == "https" and urlparse(target).scheme == "http"
        if insecure:
            target = "https://" + target.split("://", 1)[1]
        if len(chain) > 2:
            add("redirect-chain", "high", r, " -> ".join(chain), f"{len(chain) - 1} hops; each hop costs a round trip "
                "and crawl budget (keep to 1)", f"{r['source']},{status},{target}")
        if insecure:
            add("https-to-http", "high", r, f"{r['source']} -> {chain[-1]}", "redirects a secure URL to http://",
                f"{r['source']},{status},{target}")
        if r["status"] in (302, 303, 307):
            add("temporary-redirect", "medium", r, f"{r['source']},{r['status']},{r['target']}",
                f"{r['status']} is temporary: search engines keep the old URL indexed",
                f"{r['source']},{status},{target}  (if the move is permanent)")
        path = urlparse(target).path
        if path != path.lower():
            add("uppercase-target", "low", r, target, "mixed-case path creates duplicate URLs on case-sensitive servers",
                f"{r['source']},{status},{target.replace(path, path.lower())}  (if the lowercase URL serves the page)")
        fixed[r["line"]] = (r["source"], status, target)
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    F.sort(key=lambda f: (order[f["severity"]], f["line"]))
    corrected = ["source,status,target"] + [
        ",".join(str(x) for x in fixed.get(r["line"], (r["source"], r["status"], r["target"]))) for r in rows]
    return F, corrected


# ----------------------------------------------------------------- live and pattern checks

def normalize_url(url):
    return url if url.startswith(("http://", "https://")) else "https://" + url


def pattern_issues(url):
    out = []
    p = urlparse(url)
    if p.scheme == "http":
        out.append({"rule": "no-https", "severity": "high", "quote": url, "problem": "URL uses http://",
                    "fix": "https://" + url.split("://", 1)[1]})
    if p.path != p.path.lower():
        out.append({"rule": "uppercase-path", "severity": "medium", "quote": url,
                    "problem": "mixed-case path creates duplicate URLs on case-sensitive servers",
                    "fix": urlunparse(p._replace(path=p.path.lower())) + "  (301 the mixed-case URL to it)"})
    if p.query:
        out.append({"rule": "url-parameters", "severity": "low", "quote": url,
                    "problem": f"query string '{p.query}' can create duplicate URLs",
                    "fix": f'<link rel="canonical" href="{urlunparse(p._replace(query="", fragment=""))}"> on the page'})
    return out


def live_check(url, max_hops):
    import http.client
    import ssl
    chain, issues, cur, seen = [], [], url, set()
    for hop in range(max_hops + 1):
        if cur in seen:
            issues.append({"rule": "redirect-loop", "severity": "critical", "quote": " -> ".join(c["url"] for c in chain),
                           "problem": "redirect loop", "fix": f"{url} -> [live URL] in one 301"})
            break
        seen.add(cur)
        p = urlparse(cur)
        try:
            conn = (http.client.HTTPSConnection(p.netloc, timeout=10, context=ssl.create_default_context())
                    if p.scheme == "https" else http.client.HTTPConnection(p.netloc, timeout=10))
            conn.request("HEAD", (p.path or "/") + (f"?{p.query}" if p.query else ""),
                         headers={"User-Agent": "seo-audit-redirect-checker"})
            resp = conn.getresponse()
            status, loc = resp.status, resp.getheader("Location", "")
            conn.close()
        except Exception as exc:  # network adapter: report, do not crash
            chain.append({"url": cur, "status": "error"})
            return chain, issues, str(exc)
        chain.append({"url": cur, "status": status})
        if status in REDIRECT and loc:
            nxt = urljoin(cur, loc)
            if status in (302, 307):
                issues.append({"rule": "temporary-redirect", "severity": "medium", "quote": f"{cur} ({status})",
                               "problem": "temporary redirect", "fix": f"301 {cur} -> {nxt} (if permanent)"})
            cur = nxt
        else:
            break
    if len(chain) > 2:
        issues.append({"rule": "redirect-chain", "severity": "high", "quote": " -> ".join(c["url"] for c in chain),
                       "problem": f"{len(chain) - 1} hops", "fix": f"301 {url} -> {chain[-1]['url']} directly"})
    if chain and isinstance(chain[-1]["status"], int) and chain[-1]["status"] >= 400:
        issues.append({"rule": "redirect-to-dead", "severity": "high", "quote": chain[-1]["url"],
                       "problem": f"ends on {chain[-1]['status']}", "fix": f"301 {url} -> [live replacement]"})
    return chain, issues, None


# ----------------------------------------------------------------- CLI

def emit(report, fmt):
    if fmt == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return
    L = [report["verdict"], report["read"]]
    for i, f in enumerate(report["findings"], 1):
        L.append(f"{i}. [{f['severity']}] {f['rule']}" + (f" (row {f['line']})" if f.get("line") else ""))
        L.append(f"   Found:  {f['quote']}")
        L.append(f"   Why:    {f['problem']}")
        L.append(f"   Fix:    {f['fix']}")
    for b in report.get("unparsed", []):
        L.append(f"   unparsed row {b['line']}: {b['row']} ({b['why']})")
    if report.get("corrected_map") and report["findings"]:
        L += ["", "Corrected map (paste back)"] + report["corrected_map"]
    if report.get("next_actions"):
        L += ["", "Next actions"] + [f"{i}. {a}" for i, a in enumerate(report["next_actions"], 1)]
    print("\n".join(L))


def next_actions(F):
    seen, out = set(), []
    for f in F:
        if f["rule"] not in seen and len(out) < 3:
            seen.add(f["rule"])
            n = sum(1 for g in F if g["rule"] == f["rule"])
            out.append(f"Fix {n} {f['rule']} row(s), e.g. {f['fix']}")
    return out


def main():
    ap = argparse.ArgumentParser(description="Find redirect chains, loops and temporary redirects (offline map or live).")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--map", help="CSV redirect map: source,status,target (offline)")
    src.add_argument("--url", help="Single URL to check live (network)")
    src.add_argument("--file", help="Text file, one URL per line, to check live (network)")
    ap.add_argument("--patterns-only", action="store_true", help="With --url/--file: check URL strings only, no network")
    ap.add_argument("--max-hops", type=int, default=10, help="Live mode: hops to follow (default 10)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format

    if args.map:
        try:
            text = Path(args.map).read_text(encoding="utf-8-sig", errors="replace")
        except OSError as exc:
            print(f"BLOCKED: cannot read {args.map}: {exc.strerror}", file=sys.stderr)
            return 2
        rows, bad = read_map(text)
        if not rows:
            print(f"BLOCKED: {args.map} has no source,status,target rows ({len(bad)} unparsable)", file=sys.stderr)
            return 2
        F, corrected = analyse_map(rows)
        n_redirects = sum(1 for r in rows if r["status"] in REDIRECT)
        report = {"verdict": "PASS" if not F else f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}",
                  "read": f"Read {args.map}: {len(rows)} rows ({n_redirects} redirects), {len(bad)} unparsable",
                  "findings": F, "unparsed": [{"line": n, "row": r_, "why": w} for n, r_, w in bad],
                  "corrected_map": corrected, "next_actions": next_actions(F)}
        emit(report, fmt)
        return 1 if F else 0

    urls = [args.url] if args.url else []
    if args.file:
        try:
            urls = [u.strip() for u in Path(args.file).read_text(encoding="utf-8").splitlines()
                    if u.strip() and not u.startswith("#")]
        except OSError as exc:
            print(f"BLOCKED: cannot read {args.file}: {exc.strerror}", file=sys.stderr)
            return 2
    urls = [normalize_url(u) for u in urls if urlparse(normalize_url(u)).netloc]
    if not urls:
        print("BLOCKED: no URLs to check", file=sys.stderr)
        return 2
    F, errors, chains = [], [], {}
    for u in urls:
        F += pattern_issues(u)
        if not args.patterns_only:
            chain, issues, err = live_check(u, args.max_hops)
            chains[u] = chain
            F += issues
            if err:
                errors.append(f"{u}: {err}")
    if not args.patterns_only and len(errors) == len(urls):
        print(f"BLOCKED: no URL could be reached ({errors[0]})", file=sys.stderr)
        return 2
    report = {"verdict": "PASS" if not F else f"FIX {len(F)} issue{'s' if len(F) != 1 else ''}",
              "read": f"Checked {len(urls)} URL(s)" + (" (patterns only, no network)" if args.patterns_only
                                                       else f", {len(errors)} unreachable"),
              "findings": F, "chains": chains, "unreachable": errors, "next_actions": next_actions(F)}
    emit(report, fmt)
    return 1 if F else 0


if __name__ == "__main__":
    sys.exit(main())
