#!/usr/bin/env python3
"""SERP snippet checker: title, meta description and URL, with rewrites.

Display limits are heuristics: Google truncates by pixel width (about 580-600 px for titles,
roughly 155-160 characters for descriptions) and may rewrite either. Character counts are
used here as the stand-in.

Usage:
    python3 scripts/serp_simulator.py --title "Cloud Cost Guide" --description "..." --url /guides/cloud --keyword "cloud cost"
    python3 scripts/serp_simulator.py --file page.md --format json     # frontmatter title/description, or HTML <title>/<meta>

Exit codes: 0 no findings, 1 findings, 2 unusable input (no title, unreadable file).
"""
import argparse
import json
import re
import sys
from pathlib import Path

TITLE_MAX, TITLE_MIN = 60, 30
DESC_MAX, DESC_MIN, DESC_MOBILE = 160, 70, 120


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def cut(text, n):
    if len(text) <= n:
        return text
    return text[:n - 1].rsplit(' ', 1)[0].rstrip(' ,;:-') + "…"


def from_file(fp):
    if not fp.is_file():
        die(f"{fp} not found")
    try:
        t = fp.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        die(f"{fp} is not readable UTF-8 text")
    title = desc = ""
    m = re.search(r'<title[^>]*>(.*?)</title>', t, re.I | re.S)
    if m:
        title = re.sub(r'\s+', ' ', m.group(1)).strip()
        d = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']*)', t, re.I)
        desc = d.group(1).strip() if d else ""
    else:
        fm = re.match(r'^---\s*\n(.*?)\n---', t, re.S)
        if fm:
            for line in fm.group(1).splitlines():
                k, _, v = line.partition(":")
                if k.strip().lower() == "title":
                    title = v.strip().strip('"\'')
                if k.strip().lower() == "description":
                    desc = v.strip().strip('"\'')
        if not title:
            h = re.search(r'^#\s+(.+)$', t, re.M)
            title = h.group(1).strip() if h else ""
    return title, desc


def check(title, desc, url, kw):
    f = []

    def add(rule, quote, threshold, fix):
        f.append({"rule": rule, "quote": quote, "threshold": threshold, "fix": fix})

    if len(title) > TITLE_MAX:
        add("title_too_long", f'"{title}" ({len(title)} chars)', f"<= {TITLE_MAX} chars (heuristic for ~600px)",
            f'Shorten to: "{cut(title, TITLE_MAX)}"')
    elif len(title) < TITLE_MIN:
        add("title_too_short", f'"{title}" ({len(title)} chars)', f">= {TITLE_MIN} chars (heuristic)",
            "Add the benefit or audience, e.g. " + (f'"{title}: <specific benefit>".'))
    if kw:
        pos = title.lower().find(kw.lower())
        if pos < 0:
            add("title_keyword_missing", f'"{title}"', f'contains "{kw}"', f'Rewrite as "{kw.title()}: {cut(title, 40)}"')
        elif pos > 30:
            add("title_keyword_late", f'"{title}" (keyword at char {pos})', "keyword within first 30 chars (heuristic)",
                f'Move it to the front: "{kw.title()}: {cut(title.replace(title[pos:pos+len(kw)], "").strip(" :-|"), 35)}"')
    if not desc:
        add("description_missing", "no meta description", "present, 70-160 chars",
            "Write one that states the benefit, includes the keyword and ends with an action.")
    else:
        if len(desc) > DESC_MAX:
            add("description_too_long", f'"{desc}" ({len(desc)} chars)', f"<= {DESC_MAX} chars (heuristic)", f'Trim to: "{cut(desc, DESC_MAX)}"')
        elif len(desc) < DESC_MIN:
            add("description_too_short", f'"{desc}" ({len(desc)} chars)', f">= {DESC_MIN} chars (heuristic)",
                "Extend to 120-155 chars with the benefit and a call to action.")
        if kw and kw.lower() not in desc.lower():
            add("description_keyword_missing", f'"{desc}"', f'contains "{kw}" (Google bolds matched terms)', f'Work "{kw}" into the first sentence.')
    path = url.split('?')[0]
    segs = [s for s in re.sub(r'^https?://[^/]+', '', path).split('/') if s]
    if '?' in url:
        add("url_params", url, "clean path without query string", f"Use a canonical path such as /{'/'.join(segs)}" if segs else "Use a clean path.")
    if '_' in path:
        add("url_underscores", url, "hyphens, not underscores (Google guidance)", f"Use {path.replace('_', '-')}")
    if len(segs) > 4:
        add("url_depth", f"{len(segs)} path segments in {url}", "<= 4 segments (heuristic)", "Flatten the path, e.g. /" + "/".join(segs[:1] + segs[-1:]))
    if len(path) > 75:
        add("url_long", f"{len(path)} chars: {path}", "<= 75 chars (heuristic)", "Drop stop words from the slug.")
    return f, segs


def main():
    p = argparse.ArgumentParser(description="Check a SERP snippet (title, description, URL)")
    p.add_argument("--title")
    p.add_argument("--description")
    p.add_argument("--url", default="")
    p.add_argument("--file", help="markdown (frontmatter/H1) or HTML file to read title and description from")
    p.add_argument("--keyword")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    title, desc, url = a.title or "", a.description or "", a.url
    if a.file:
        ft, fd = from_file(Path(a.file))
        title, desc = title or ft, desc or fd
        url = url or "/" + Path(a.file).stem
    if not title.strip():
        die("no title: pass --title or a --file that has a title")
    if not url:
        die("no URL: pass --url (the check cannot judge a URL it was not given)")
    f, segs = check(title.strip(), desc.strip(), url, a.keyword)
    n = len(f)
    verdict = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"
    preview = {"url": " › ".join(segs) or "/", "title": cut(title, TITLE_MAX), "description_desktop": cut(desc, DESC_MAX),
               "description_mobile": cut(desc, DESC_MOBILE)}
    top = [x["fix"] for x in f[:3]]
    if a.json or a.format == "json":
        print(json.dumps({"read": {"title_chars": len(title), "description_chars": len(desc), "url": url}, "preview": preview,
                          "findings": f, "next_actions": top, "verdict": verdict}, indent=2))
    else:
        print(f"Read title ({len(title)} chars), description ({len(desc)} chars), url {url}\n")
        print(f"  {preview['url']}\n  {preview['title']}\n  {preview['description_desktop']}\n  (mobile) {preview['description_mobile']}")
        for i, x in enumerate(f, 1):
            print(f"\n{i}. {x['rule']}\n   found: {x['quote']}\n   rule:  {x['threshold']}\n   fix:   {x['fix']}")
        if top:
            print("\nNext actions:")
            for i, x in enumerate(top, 1):
                print(f"  {i}. {x}")
        print(f"\n{verdict}")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
