#!/usr/bin/env python3
"""
On-Page Technical SEO Auditor

Audits saved HTML pages for the tag-level problems that stop a page from being
indexed or understood: missing/duplicate <title>, meta description, robots
noindex/nofollow, canonical (missing, relative, duplicated or on another host),
H1 count, images without alt, JSON-LD that does not parse or lacks @context or
@type, <html lang> and viewport. Every finding prints the exact tag as it
appears in the file (with its line) and the corrected tag to paste in its place.

Usage:
    python3 page_auditor.py page.html --url https://example.com/guides/page
    python3 page_auditor.py page1.html page2.html --format json

--url is the address the page is served at; it is used to judge the canonical
host and to write absolute canonical URLs. Without it the tool falls back to
og:url, and flags canonicals that point at staging, preview or CDN hosts.

Length bands for title (30-60 chars) and description (70-160) are heuristics:
search engines truncate by pixel width, not a published character limit.

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse, urljoin

SUSPECT_HOST = re.compile(r"(^|\.)(staging|stage|dev|test|qa|preview|uat|local|localhost)(\.|-|$)|localhost|"
                          r"\.local$|-cdn\.|^cdn\.|\.vercel\.app$|\.netlify\.app$|\.herokuapp\.com$|"
                          r"^\d{1,3}(\.\d{1,3}){3}$", re.I)


def clean(t):
    return re.sub(r"\s+", " ", unescape(t or "")).strip()


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.html_tag = None
        self.titles, self.metas, self.links, self.h1s, self.imgs, self.ldjson = [], [], [], [], [], []
        self.text = []
        self._title = self._h1 = self._ld = None
        self._skip = 0

    def raw(self):
        return self.get_starttag_text() or "", self.getpos()[0]

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v if v is not None else "") for k, v in attrs}
        raw, line = self.raw()
        if tag == "html":
            self.html_tag = (raw, line, a)
        elif tag == "title":
            self._title = [[], line]
        elif tag == "meta":
            self.metas.append((raw, line, a))
        elif tag == "link":
            self.links.append((raw, line, a))
        elif tag == "h1":
            self._h1 = [[], line, raw]
        elif tag == "img":
            self.imgs.append((raw, line, a))
        elif tag == "script" and a.get("type", "").lower().strip() == "application/ld+json":
            self._ld = [[], line]
        elif tag in ("script", "style", "noscript", "template"):
            self._skip += 1

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag == "title" and self._title:
            self.titles.append((clean("".join(self._title[0])), self._title[1]))
            self._title = None
        elif tag == "h1" and self._h1:
            self.h1s.append((clean(" ".join(self._h1[0])), self._h1[1], self._h1[2]))
            self._h1 = None
        elif tag == "script" and self._ld is not None:
            self.ldjson.append(("".join(self._ld[0]), self._ld[1]))
            self._ld = None
        elif tag in ("script", "style", "noscript", "template"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if self._ld is not None:
            self._ld[0].append(data)
            return
        if self._title is not None:
            self._title[0].append(data)
            return
        if self._skip:
            return
        if self._h1 is not None:
            self._h1[0].append(data)
        self.text.append(data)


def trim(text, limit):
    text = clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit + 1]
    ends = [m.end() for m in re.finditer(r"[.!?](?=\s)", cut) if m.end() >= limit * 0.4]
    if ends:
        return cut[:ends[-1]]
    return cut[:cut.rfind(" ")].rstrip(",;:—– ")


def alt_from_src(src):
    stem = Path(urlparse(src).path).stem
    stem = re.sub(r"(@\dx|\d{2,}x\d{2,}|[-_]v\d+\b|\bv\d+\b|final|copy|img|image|photo|screenshot|dsc|\b\d+\b)", " ",
                  stem, flags=re.I)
    stem = re.sub(r"\s+", " ", re.sub(r"[-_]+", " ", stem)).strip()
    return stem[:1].upper() + stem[1:] if stem else "[describe what the image shows]"


def set_attr(raw, name, value):
    """Return the tag with attribute `name` set to `value` (added or replaced)."""
    pat = re.compile(r"(\s" + name + r"\s*=\s*)(\"[^\"]*\"|'[^']*'|[^\s>]+)", re.I)
    if pat.search(raw):
        return pat.sub(lambda m: f'{m.group(1)}"{value}"', raw, count=1)
    return re.sub(r"^<(\w+)", lambda m: f'<{m.group(1)} {name}="{value}"', raw, count=1)


def repair_json(src):
    """Fix the common hand-edit errors; return (fixed_text, description) or (None, None)."""
    steps = []
    fixed = src
    new = re.sub(r",(\s*[}\]])", r"\1", fixed)
    if new != fixed:
        steps.append("removed trailing comma(s)")
        fixed = new
    new = fixed.replace("“", '"').replace("”", '"')
    if new != fixed:
        steps.append("replaced curly quotes")
        fixed = new
    new = re.sub(r"([{,]\s*)'([^'\"]+)'\s*:", r'\1"\2":', fixed)
    new = re.sub(r":\s*'([^'\"]*)'(\s*[,}\]])", r': "\1"\2', new)
    if new != fixed:
        steps.append("replaced single quotes")
        fixed = new
    new = re.sub(r"([{,]\s*)([A-Za-z@_][\w@]*)\s*:", r'\1"\2":', fixed)
    if new != fixed:
        steps.append("quoted bare keys")
        fixed = new
    new = re.sub(r"\"\s*\n(\s*)\"", '",\n\\1"', fixed)
    new = re.sub(r"([}\]])\s*\n(\s*)\"", r'\1,\n\2"', new)
    new = re.sub(r'("|\d|true|false|null|[}\]])([ \t]+)("[^"]*"\s*:)', r"\1,\2\3", new)
    if new != fixed:
        steps.append("added missing comma(s)")
        fixed = new
    try:
        json.loads(fixed)
        return fixed, ", ".join(steps)
    except json.JSONDecodeError:
        return None, None


def audit(path, raw, url):
    p = Page()
    p.feed(raw)
    p.close()
    lines = raw.splitlines()
    F = []

    def add(rule, severity, line, tag, problem, fix, note=""):
        F.append({"rule": rule, "severity": severity, "line": line, "tag": tag, "problem": problem,
                  "fix": fix, "note": note})

    metas = {}
    for r_, ln, a in p.metas:
        key = (a.get("name") or a.get("property") or "").lower()
        metas.setdefault(key, []).append((r_, ln, a))
    og_url = metas.get("og:url", [("", 0, {})])[0][2].get("content", "")
    page_url = url or og_url
    page_host = urlparse(page_url).netloc.lower() if page_url else ""
    h1_texts = [h[0] for h in p.h1s if h[0]]
    body = clean(" ".join(p.text))

    # title
    title_fix_text = trim(h1_texts[0], 60) if h1_texts else "[Primary keyword]: [what the page gives the reader]"
    if not p.titles:
        head_line = next((i + 1 for i, l in enumerate(lines) if re.search(r"<head\b", l, re.I)), 0)
        add("title-missing", "high", head_line, "(no <title> in <head>)", "the page has no title; search results "
            "will show a title the engine makes up", f"<title>{title_fix_text}</title>", "add inside <head>")
    else:
        t, ln = p.titles[0]
        if len(p.titles) > 1:
            add("title-duplicate", "medium", p.titles[1][1], f"<title>{p.titles[1][0]}</title>",
                f"{len(p.titles)} <title> tags; only one is used", "(delete this tag)", f"keep <title>{t}</title>")
        if not t:
            add("title-empty", "high", ln, "<title></title>", "empty title", f"<title>{title_fix_text}</title>")
        elif len(t) > 60:
            add("title-long", "medium", ln, f"<title>{t}</title>", f"{len(t)} characters; over 60 is usually cut off "
                "(heuristic)", f"<title>{trim(t, 60)}</title>")
        elif len(t) < 30:
            better = trim(f"{h1_texts[0]}" if h1_texts and len(h1_texts[0]) > len(t) else t, 60)
            if better != t:
                add("title-short", "low", ln, f"<title>{t}</title>", f"{len(t)} characters; under 30 (heuristic)",
                    f"<title>{better}</title>")

    # meta description
    descs = metas.get("description", [])
    first_p = next((s for s in re.split(r"(?<=[.!?])\s+", body) if len(s.split()) >= 8), "")
    if not descs:
        add("description-missing", "medium", 0, '(no <meta name="description">)', "no description; the engine "
            "picks a snippet", f'<meta name="description" content="{trim(first_p, 155) or "[70-160 characters]"}">',
            "add inside <head>")
    else:
        r_, ln, a = descs[0]
        c = clean(a.get("content", ""))
        if len(descs) > 1:
            add("description-duplicate", "medium", descs[1][1], descs[1][0], f"{len(descs)} meta descriptions",
                "(delete this tag)", f"keep {r_}")
        if len(c) > 160 or len(c) < 70:
            better = trim(c, 155) if len(c) > 160 else trim(first_p, 155)
            if better and better != c:
                add("description-length", "low", ln, r_, f"{len(c)} characters; outside 70-160 (heuristic)",
                    set_attr(r_, "content", better.replace('"', "&quot;")))

    # robots
    for key in ("robots", "googlebot"):
        for r_, ln, a in metas.get(key, []):
            c = a.get("content", "").lower()
            directives = {d.strip() for d in c.split(",")}
            if "noindex" in directives or "none" in directives:
                add("noindex", "critical", ln, r_, "tells search engines not to index this page",
                    f'<meta name="{key}" content="index, follow">',
                    "or delete the tag; keep noindex only if this page must stay out of search")
            elif "nofollow" in directives:
                add("nofollow", "medium", ln, r_, "tells search engines not to follow any link on the page",
                    f'<meta name="{key}" content="index, follow">')

    # canonical
    canon = [(r_, ln, a) for r_, ln, a in p.links if "canonical" in a.get("rel", "").lower().split()]
    if not canon:
        target = page_url or "https://[your-domain]/[this-path]"
        add("canonical-missing", "medium", 0, '(no <link rel="canonical">)', "no canonical; duplicate URLs "
            "(parameters, trailing slashes) compete with this one", f'<link rel="canonical" href="{target}">',
            "add inside <head>" + ("" if page_url else "; pass --url to fill the address"))
    else:
        if len(canon) > 1:
            add("canonical-duplicate", "high", canon[1][1], canon[1][0], f"{len(canon)} canonical tags; engines may "
                "ignore all of them", "(delete this tag)", f"keep {canon[0][0]}")
        r_, ln, a = canon[0]
        href = a.get("href", "").strip()
        ch = urlparse(href)
        if not href:
            add("canonical-empty", "high", ln, r_, "empty href", set_attr(r_, "href", page_url or "https://[your-domain]/[path]"))
        elif not ch.scheme:
            fixed = urljoin(page_url, href) if page_url else f"https://[your-domain]{href if href.startswith('/') else '/' + href}"
            add("canonical-relative", "medium", ln, r_, "relative canonical; use an absolute URL",
                set_attr(r_, "href", fixed))
        else:
            other = page_host and ch.netloc.lower() != page_host and \
                ch.netloc.lower().removeprefix("www.") != page_host.removeprefix("www.")
            suspect = not page_host and SUSPECT_HOST.search(ch.netloc)
            if other or suspect:
                good_host = page_host or "[your-domain]"
                cpath = ch.path or "/"
                fixed = f"{urlparse(page_url).scheme or 'https'}://{good_host}{cpath}"
                if page_url and urlparse(page_url).path not in ("", "/") and urlparse(page_url).path != cpath:
                    fixed = page_url
                why = (f"canonical points to another host ({ch.netloc}, page is on {page_host}): engines will index "
                       f"that host instead of this page" if other else
                       f"canonical points to {ch.netloc}, which looks like a staging/preview/CDN host")
                add("canonical-other-host", "critical", ln, r_, why, set_attr(r_, "href", fixed),
                    "" if page_host else "pass --url to confirm the live host")
            if ch.scheme == "http" and (page_url.startswith("https") if page_url else True):
                add("canonical-http", "medium", ln, r_, "canonical uses http://",
                    set_attr(r_, "href", "https://" + href.split("://", 1)[1]))

    # H1
    if not p.h1s:
        add("h1-missing", "high", 0, "(no <h1>)", "no H1 heading",
            f"<h1>{p.titles[0][0] if p.titles and p.titles[0][0] else '[main heading]'}</h1>",
            "add as the first heading in <body>")
    for text, ln, r_ in p.h1s[1:]:
        add("h1-duplicate", "medium", ln, f"{r_}{text}</h1>", f"{len(p.h1s)} H1 headings; keep one per page",
            f"{re.sub(r'^<h1', '<h2', r_, flags=re.I)}{text}</h2>")

    # images
    for r_, ln, a in p.imgs:
        if "alt" not in a:
            add("img-alt-missing", "medium", ln, r_, "image without alt attribute",
                set_attr(r_, "alt", alt_from_src(a.get("src", ""))),
                "check the alt describes the image; use alt=\"\" only for decoration")

    # JSON-LD
    for src, ln in p.ldjson:
        if not src.strip():
            add("jsonld-empty", "high", ln, '<script type="application/ld+json"></script>', "empty JSON-LD block",
                "(delete the block or add the markup)")
            continue
        try:
            data = json.loads(src)
        except json.JSONDecodeError as e:
            err_line = ln + src[:e.pos].count("\n")
            bad = lines[err_line - 1].strip() if 0 < err_line <= len(lines) else ""
            fixed, how = repair_json(src)
            add("jsonld-invalid", "high", err_line, bad or src.strip()[:80],
                f"JSON-LD does not parse ({e.msg} at line {err_line}); engines ignore the whole block",
                ("Replace the block with:\n" + json.dumps(json.loads(fixed), indent=2, ensure_ascii=False))
                if fixed else "Fix the syntax at the quoted line (commas, quotes, brackets) and validate the block",
                f"auto-repair: {how}" if fixed else "")
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        if isinstance(data, dict) and "@context" not in data:
            add("jsonld-context", "high", ln, src.strip()[:80], "JSON-LD without @context",
                '"@context": "https://schema.org"', "add as the first key of the object")
        for it in items:
            if isinstance(it, dict) and "@type" not in it:
                add("jsonld-type", "high", ln, json.dumps(it)[:80], "JSON-LD object without @type",
                    '"@type": "[Article|Product|Organization|...]"')

    # html lang, viewport
    if p.html_tag is None or not p.html_tag[2].get("lang"):
        r_ = p.html_tag[0] if p.html_tag else "<html>"
        add("html-lang", "low", p.html_tag[1] if p.html_tag else 0, r_, "no lang attribute",
            set_attr(r_, "lang", "en"), "use the page's language code; 'en' assumed")
    if not metas.get("viewport"):
        add("viewport-missing", "medium", 0, '(no <meta name="viewport">)', "no viewport; mobile rendering is zoomed out",
            '<meta name="viewport" content="width=device-width, initial-scale=1">', "add inside <head>")

    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    F.sort(key=lambda f: (order[f["severity"]], f["line"]))
    return {"file": path, "url": page_url or None,
            "read": {"titles": len(p.titles), "meta_descriptions": len(descs), "canonicals": len(canon),
                     "h1": len(p.h1s), "images": len(p.imgs), "jsonld_blocks": len(p.ldjson),
                     "words": len(body.split()), "page_host": page_host or None},
            "findings": F}


def main():
    ap = argparse.ArgumentParser(description="Audit saved HTML pages for tag-level SEO problems; print the tag and its fix.")
    ap.add_argument("pages", nargs="+", help="One or more saved .html files")
    ap.add_argument("--url", default="", help="Live URL of the page (single page); used for canonical host checks")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    results = []
    for path in args.pages:
        try:
            data = Path(path).read_bytes()
        except OSError as exc:
            print(f"BLOCKED: cannot read {path}: {exc.strerror}", file=sys.stderr)
            return 2
        raw = data.decode("utf-8", errors="replace")
        if b"\x00" in data[:4096] or not re.search(r"<(html|head|body|title|meta|h1|p|div)\b", raw, re.I):
            print(f"BLOCKED: {path} is not an HTML page (no <html>, <head> or <body> markup)", file=sys.stderr)
            return 2
        results.append(audit(path, raw, args.url if len(args.pages) == 1 else ""))
    total = sum(len(r["findings"]) for r in results)
    verdict = "PASS" if not total else f"FIX {total} issue{'s' if total != 1 else ''}"
    top = sorted((f for r in results for f in r["findings"]),
                 key=lambda f: {"critical": 0, "high": 1, "medium": 2, "low": 3}[f["severity"]])
    seen, nxt = set(), []
    for f in top:
        if f["rule"] not in seen:
            seen.add(f["rule"])
            where = f" (line {f['line']})" if f["line"] else ""
            first = f["fix"].splitlines()[0][:120]
            verb = "" if not first.startswith("<") else "add " if f["tag"].startswith("(no") else "replace with "
            nxt.append(f"{f['rule']}{where}: {verb}{first.rstrip(':')}")
        if len(nxt) == 3:
            break
    report = {"verdict": verdict, "pages": results, "next_actions": nxt}
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if total else 0
    L = [verdict]
    for r in results:
        rd = r["read"]
        L.append(f"Read {r['file']}: {rd['titles']} title, {rd['meta_descriptions']} description, {rd['canonicals']} "
                 f"canonical, {rd['h1']} H1, {rd['images']} images, {rd['jsonld_blocks']} JSON-LD block(s), "
                 f"{rd['words']} words; page host: {rd['page_host'] or 'unknown (pass --url)'}")
        for i, f in enumerate(r["findings"], 1):
            L.append(f"{i}. [{f['severity']}] {f['rule']}" + (f" (line {f['line']})" if f["line"] else ""))
            L.append(f"   Tag:       {f['tag']}")
            L.append(f"   Why:       {f['problem']}")
            fix = f["fix"].splitlines()
            L.append(f"   Change to: {fix[0]}")
            L += [f"              {x}" for x in fix[1:]]
            if f["note"]:
                L.append(f"   Note:      {f['note']}")
        L.append("")
    if nxt:
        L.append("Next actions")
        L += [f"{i}. {a}" for i, a in enumerate(nxt, 1)]
    print("\n".join(L).rstrip())
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
