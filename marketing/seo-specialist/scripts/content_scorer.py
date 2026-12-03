#!/usr/bin/env python3
"""On-page SEO content checker for a markdown or HTML article.

Reports findings (quoted from the input, with a threshold and a fix). No composite
score: a pass-rate over unweighted checks cannot discriminate good from bad copy.

Usage:
    python3 scripts/content_scorer.py article.md --keyword "cloud cost optimization"
    python3 scripts/content_scorer.py article.md --keyword "seo audit" --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, under 50 words).
Thresholds are internal heuristics unless a source is named.
"""
import argparse
import json
import re
import sys
from pathlib import Path

MIN_WORDS_READABLE = 50


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def split_frontmatter(text):
    m = re.match(r'^---\s*\n(.*?)\n---\s*\n', text, re.DOTALL)
    if not m:
        return {}, text
    fm = {}
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if v:
            fm[k.strip().lower()] = v.strip().strip('"').strip("'")
    return fm, text[m.end():]


def html_to_md(text):
    """Reduce HTML to markdown-like text so one set of checks serves both."""
    fm = {}
    t = re.search(r'<title[^>]*>(.*?)</title>', text, re.I | re.S)
    if t:
        fm["title"] = re.sub(r'\s+', ' ', t.group(1)).strip()
    d = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\']([^"\']*)', text, re.I)
    if d:
        fm["description"] = d.group(1).strip()
    schema = bool(re.search(r'application/ld\+json', text, re.I))
    text = re.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', text, flags=re.I | re.S)
    for n in range(6, 0, -1):
        text = re.sub(rf'<h{n}[^>]*>(.*?)</h{n}>', lambda m, n=n: "\n" + "#" * n + " " + re.sub(r'<[^>]+>', '', m.group(1)) + "\n", text, flags=re.I | re.S)
    text = re.sub(r'<img[^>]*alt=["\']([^"\']*)["\'][^>]*>', r'![\1](img)', text, flags=re.I)
    text = re.sub(r'<img[^>]*>', '![](img)', text, flags=re.I)
    text = re.sub(r'<a[^>]+href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', r'[\2](\1)', text, flags=re.I | re.S)
    text = re.sub(r'<li[^>]*>', '\n- ', text, flags=re.I)
    text = re.sub(r'<[^>]+>', ' ', text)
    return fm, text, schema


def words_of(text):
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", text)


def analyze(raw, keyword, is_html):
    schema = False
    if is_html:
        fm, body, schema = html_to_md(raw)
    else:
        fm, body = split_frontmatter(raw)
        schema = bool(re.search(r'application/ld\+json|schema\.org', raw, re.I))
    clean = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', body)
    clean = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', clean)
    prose = re.sub(r'^#+\s.*$', '', clean, flags=re.M)
    words = words_of(prose)
    wc = len(words)
    h1s = re.findall(r'^#\s+(.+)$', body, re.M)
    h2s = re.findall(r'^##\s+(.+)$', body, re.M)
    links = re.findall(r'(?<!!)\[[^\]]*\]\(([^)]+)\)', body)
    imgs = re.findall(r'!\[([^\]]*)\]\(', body)
    findings = []

    def add(rule, quote, threshold, fix):
        findings.append({"rule": rule, "quote": quote, "threshold": threshold, "fix": fix})

    if len(h1s) != 1:
        add("single_h1", f"{len(h1s)} H1 headings" + (f": {h1s}" if h1s else ""),
            "exactly 1 H1 (convention)", "Keep one H1 that names the page topic; demote the others to H2.")
    if wc < 300:
        add("thin_content", f"{wc} words", "300+ words for an indexable article (internal heuristic)",
            "Expand with the questions searchers ask on this topic or merge the page into a stronger one.")
    if len(h2s) >= 1 and wc / len(h2s) > 350:
        add("heading_spacing", f"~{round(wc / len(h2s))} words per H2 ({len(h2s)} H2s)",
            "under 350 words per section (internal heuristic)", "Add an H2 every 200-300 words.")
    if len(h2s) == 0 and wc >= 300:
        add("no_subheadings", f"{wc} words, 0 H2 headings", "at least 1 H2 per 350 words (heuristic)",
            "Break the text into sections with descriptive H2s.")
    desc = fm.get("description")
    if desc is None:
        add("meta_description_missing", "no description in frontmatter or <meta>", "present",
            "Add a 120-160 character description that contains the keyword and a reason to click.")
    elif not 70 <= len(desc) <= 160:
        add("meta_description_length", f'"{desc}" ({len(desc)} chars)',
            "70-160 chars; Google may rewrite or truncate outside this (heuristic)",
            "Rewrite to 120-155 characters." if len(desc) > 160 else "Extend to at least 120 characters with the benefit and a call to action.")
    no_alt = [i for i in imgs if not i.strip()]
    if no_alt:
        add("image_alt_missing", f"{len(no_alt)} of {len(imgs)} images have empty alt text", "alt on every image",
            "Describe each image in a short phrase: ![what the image shows](file.png).")
    if wc >= 600 and not imgs:
        add("no_images", f"{wc} words, 0 images", "1+ image in a 600+ word article (heuristic)", "Add a diagram or screenshot with descriptive alt text.")
    if wc >= 300 and len(links) < 2:
        add("few_links", f"{len(links)} links", "2+ links (internal and a reference) (heuristic)",
            "Link to two related pages on your site with descriptive anchor text.")
    if keyword:
        kw = keyword.lower().strip()
        title = fm.get("title") or (h1s[0] if h1s else "")
        if kw not in title.lower():
            add("keyword_in_title", f'title/H1: "{title}"', f'contains "{keyword}"',
                f'Rewrite the title to lead with the keyword, e.g. "{keyword.title()}: {title}"' if title else "Add a title containing the keyword.")
        first = " ".join(words[:100]).lower()
        if kw not in first:
            add("keyword_first_100_words", f'"{" ".join(words[:12])}..."', f'"{keyword}" within the first 100 words (convention)',
                "Name the topic in the opening paragraph.")
        occ = len(re.findall(re.escape(kw), prose.lower()))
        density = occ * len(kw.split()) / max(wc, 1) * 100
        if occ == 0:
            add("keyword_absent", f'0 occurrences of "{keyword}" in {wc} words', "at least 1", "Use the exact phrase in a heading and the intro.")
        elif density > 3:
            add("keyword_stuffing", f'{occ} occurrences in {wc} words = {density:.1f}%', "under 3% (heuristic; no official limit)",
                f"Cut repeats to about {max(1, int(wc * 0.02 / len(kw.split())))} and use variants.")
        if h2s and not any(kw in h.lower() for h in h2s):
            add("keyword_in_h2", f"H2s: {h2s[:4]}", f'one H2 mentions "{keyword}" or a close variant',
                f'Rename one section, e.g. "## {keyword.title()}: what to do first".')
    return {"words": wc, "h1": len(h1s), "h2": len(h2s), "links": len(links), "images": len(imgs),
            "schema_found": schema, "keyword": keyword, "findings": findings}


def main():
    p = argparse.ArgumentParser(description="Check an article for on-page SEO problems")
    p.add_argument("file")
    p.add_argument("--keyword", help="target keyword (enables keyword checks)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fp = Path(a.file)
    if not fp.is_file():
        die(f"{fp} not found")
    try:
        raw = fp.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        die(f"{fp} is not readable UTF-8 text")
    if len(words_of(raw)) < MIN_WORDS_READABLE:
        die(f"{fp} has under {MIN_WORDS_READABLE} words; nothing to analyze")
    is_html = fp.suffix.lower() in (".html", ".htm") or bool(re.search(r'<html|<body', raw[:2000], re.I))
    r = analyze(raw, a.keyword, is_html)
    r["file"] = str(fp)
    n = len(r["findings"])
    r["verdict"] = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"
    r["next_actions"] = [f["fix"] for f in r["findings"][:3]]
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print(f"Read {fp}: {r['words']} words, {r['h1']} H1, {r['h2']} H2, {r['links']} links, {r['images']} images"
              + ("" if a.keyword else " (no --keyword: keyword checks skipped)"))
        for i, f in enumerate(r["findings"], 1):
            print(f"\n{i}. {f['rule']}\n   found: {f['quote']}\n   rule:  {f['threshold']}\n   fix:   {f['fix']}")
        if r["next_actions"]:
            print("\nNext actions:")
            for i, x in enumerate(r["next_actions"], 1):
                print(f"  {i}. {x}")
        print(f"\n{r['verdict']}")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
