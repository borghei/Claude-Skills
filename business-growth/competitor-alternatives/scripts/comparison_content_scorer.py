#!/usr/bin/env python3
"""Comparison Content Checker

Reads a real comparison page (Markdown, HTML or plain text) and checks it
against the quality rules in SKILL.md. Every finding quotes what was found
(or says it is missing) and gives a concrete fix. No score or grade: the
checks are internal heuristics, not a validated ranking model.

Exit codes: 0 = no findings, 1 = findings, 2 = unusable input.

Usage:
    python comparison_content_scorer.py page.md --competitor "Acme"
    python comparison_content_scorer.py page.html --competitor "Acme" --keyword "acme alternative" --format json
"""
import argparse
import html as htmllib
import json
import os
import re
import sys

MIN_WORDS = 100          # below this the file is not treated as a page
THIN_WORDS = 600         # heuristic: shorter pages rarely carry paragraph-level comparison

AGGRESSIVE = ["worst", "terrible", "garbage", "scam", "sucks", "awful", "useless",
              "pathetic", "trash", "horrible", "rip-off", "ripoff", "junk"]
ABSOLUTES = ["the only", "#1", "best-in-class", "best in class", "unbeatable", "unmatched",
             "industry-leading", "number one", "the best"]
CTA_RE = re.compile(r"\b(start (your )?(free )?trial|get started|try [\w ]{0,20}free|book (a )?demo|"
                    r"request (a )?demo|sign up|start free|try it free|talk to sales)\b", re.I)
RISK_RE = re.compile(r"(free trial|no credit card|no cc|money-back|cancel anytime|free plan|free forever)", re.I)
DATE_RE = re.compile(r"(as of|last updated|updated)[:\s]+(\w+ )?\d{0,2},? ?(20\d\d)", re.I)


def parse_page(raw: str, is_html: bool) -> dict:
    page = {"title": "", "meta": "", "h1": "", "headings": [], "paragraphs": [],
            "quotes": [], "links": 0, "text": ""}
    if is_html:
        m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
        page["title"] = htmllib.unescape(m.group(1)).strip() if m else ""
        m = re.search(r'<meta[^>]+name=["\']description["\'][^>]*content=["\'](.*?)["\']', raw, re.I | re.S)
        page["meta"] = htmllib.unescape(m.group(1)).strip() if m else ""
        body = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
        for lvl, txt in re.findall(r"(?is)<h([1-6])[^>]*>(.*?)</h\1>", body):
            t = re.sub(r"<[^>]+>", "", txt).strip()
            page["headings"].append((int(lvl), htmllib.unescape(t)))
        h1 = [t for l, t in page["headings"] if l == 1]
        page["h1"] = h1[0] if h1 else ""
        page["links"] = len(re.findall(r"(?i)<a\s[^>]*href=", body))
        for q in re.findall(r"(?is)<blockquote[^>]*>(.*?)</blockquote>", body):
            page["quotes"].append(htmllib.unescape(re.sub(r"<[^>]+>", " ", q)).strip())
        for p in re.findall(r"(?is)<p[^>]*>(.*?)</p>", body):
            page["paragraphs"].append(htmllib.unescape(re.sub(r"<[^>]+>", "", p)).strip())
        page["text"] = htmllib.unescape(re.sub(r"<[^>]+>", " ", body))
        page["text"] = re.sub(r"\s+", " ", page["text"]).strip()
        return page
    fm = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if fm:
        for line in fm.group(1).splitlines():
            k, _, v = line.partition(":")
            if k.strip().lower() == "title":
                page["title"] = v.strip().strip("\"'")
            elif k.strip().lower() in ("description", "meta_description"):
                page["meta"] = v.strip().strip("\"'")
        raw = raw[fm.end():]
    block = []
    for line in raw.splitlines():
        h = re.match(r"^(#{1,6})\s+(.*)$", line)
        if h:
            page["headings"].append((len(h.group(1)), h.group(2).strip()))
            continue
        if line.startswith(">"):
            page["quotes"].append(line.lstrip("> ").strip())
        if line.strip() == "":
            if block:
                page["paragraphs"].append(" ".join(block))
                block = []
        elif not line.lstrip().startswith(("|", "-", "*", ">")):
            block.append(line.strip())
    if block:
        page["paragraphs"].append(" ".join(block))
    h1 = [t for l, t in page["headings"] if l == 1]
    page["h1"] = h1[0] if h1 else ""
    page["links"] = len(re.findall(r"\]\(https?://", raw)) + len(re.findall(r"(?i)<a\s[^>]*href=", raw))
    page["text"] = re.sub(r"\s+", " ", re.sub(r"[#>*|`]", " ", raw)).strip()
    return page


def heading_has(page, *words):
    for _, t in page["headings"]:
        if any(w in t.lower() for w in words):
            return t
    return None


def check_page(page: dict, competitor: str, keyword: str) -> list:
    """Return findings: dicts with id, rule, severity (1-3), evidence, fix."""
    f = []
    comp = competitor.lower()
    kw = keyword.lower()
    text = page["text"]
    low = text.lower()
    words = len(text.split())

    def add(cid, rule, sev, evidence, fix):
        f.append({"id": cid, "rule": rule, "severity": sev, "evidence": evidence, "fix": fix})

    # Honesty
    best = heading_has(page, "best for", "who should", "who it", "who is it for")
    credits = re.search(rf"{re.escape(comp)}[^.]{{0,60}}(is (the )?(better|best|stronger)|strength|excels|wins)", low) \
        or re.search(rf"(choose|pick|stay with) {re.escape(comp)}", low)
    if not (best and credits):
        add("competitor-strengths", "Acknowledges competitor strengths (internal heuristic)", 3,
            "no sentence crediting " + competitor + " with a strength or a 'choose " + competitor + " if' line",
            f"Add a section 'Who {competitor} is best for' with 2-3 bullets, e.g. 'Choose {competitor} if you need <their verified strength>, as of <Month Year>.'")
    if not re.search(r"(not ideal for|where we (fall short|lose)|our limitations?|we are not the (best|right)|"
                     r"not the right (fit|choice)|we don't (yet )?(offer|support))", low):
        add("own-limitations", "States own limitations", 3,
            "no sentence admitting where your product is a poor fit",
            "Add a row 'Not ideal for: <honest limitation, e.g. teams needing an on-premise deployment>' to the who-it-is-for table.")
    for w in AGGRESSIVE:
        m = re.search(rf"\b{re.escape(w)}\b", low)
        if m:
            s = max(0, m.start() - 30)
            add("aggressive-language", "No disparaging language", 3,
                f"\"...{text[s:m.end()+30].strip()}...\"",
                f"Replace '{w}' with a verifiable, dated statement, e.g. 'Support replies took 3 days in our March test (source: <link>)'.")
            break
    for w in ABSOLUTES:
        m = re.search(re.escape(w), low)
        if m:
            s = max(0, m.start() - 30)
            add("unsourced-superlative", "Superlatives need a source", 2,
                f"\"...{text[s:m.end()+30].strip()}...\"",
                "Cut it, or attach the source and date: 'rated 4.6/5 on <review site>, <month year>'.")
            break
    # Depth
    first = low[:1500]
    if not re.search(r"tl;?dr|in short|summary|at a glance|the short version", first):
        add("tldr", "TL;DR near the top", 2, "no 'TL;DR' / summary in the first 1500 characters",
            f"Open with: 'TL;DR: <Your product> is better if <need 1>; {competitor} is better if <their strength>. Biggest differences: <A> and <B>.'")
    long_paras = [p for p in page["paragraphs"] if len(p.split()) >= 30]
    if len(long_paras) < 4:
        add("paragraph-depth", "Paragraph comparison, not just tables (internal heuristic: 4+ paragraphs of 30+ words)", 2,
            f"{len(long_paras)} paragraph(s) of 30+ words found; {words} words total" + (f" (under {THIN_WORDS})" if words < THIN_WORDS else ""),
            "Write one paragraph per dimension (features, pricing, support, integrations): how each product handles it and who it matters to.")
    elif words < THIN_WORDS:
        add("thin-page", "Page length (internal heuristic)", 1, f"{words} words, under {THIN_WORDS}",
            "Expand the weakest dimension with a concrete scenario and a dated pricing example.")
    ph = heading_has(page, "pricing", "price", "cost")
    if not (ph and re.search(r"[$€£]\s?\d", text)):
        add("pricing", "Pricing comparison with figures", 2,
            "pricing heading " + ("found" if ph else "missing") + ", currency figures " + ("found" if re.search(r"[$€£]\s?\d", text) else "missing"),
            "Add a 'Pricing' section with tier prices side by side and a worked total, e.g. 'For 10 users: $X/mo vs $Y/mo, as of <Month Year>'.")
    if not heading_has(page, "migrat", "switch"):
        add("migration", "Migration section", 2, "no heading mentioning migration or switching",
            f"Add 'Switching from {competitor}': what transfers, what to reconfigure, support offered, typical time.")
    if not heading_has(page, "scenario", "use case", "when to choose", "example"):
        add("use-cases", "Use-case scenarios", 1, "no heading for scenarios or use cases",
            "Add 2 scenarios: 'A 10-person agency that needs X picks A; a 200-seat firm that needs Y picks B.'")
    # SEO
    if kw not in page["h1"].lower():
        add("kw-h1", "Target keyword in H1", 2,
            f"H1: \"{page['h1']}\"" if page["h1"] else "no H1 found", f"Set the H1 to include \"{keyword}\", e.g. '# {keyword}: honest comparison'.")
    if not page["title"]:
        add("title-tag", "Title tag present", 2, "no <title> or front-matter title in the file",
            f"Add title: \"{keyword}: Detailed Comparison <Year>\" (front matter or <title>).")
    elif kw not in page["title"].lower():
        add("title-tag", "Target keyword in title tag", 2, f"title: \"{page['title']}\"",
            f"Rewrite as \"{keyword}: Detailed Comparison <Year>\".")
    if not page["meta"]:
        add("meta-description", "Meta description present", 1, "no meta description / front-matter description in the file",
            f"Add description: \"{keyword} - key differences and who each product is best for.\"")
    elif kw not in page["meta"].lower():
        add("meta-description", "Target keyword in meta description", 1, f"description: \"{page['meta']}\"",
            f"Include \"{keyword}\" in the description.")
    if not heading_has(page, "faq", "frequently asked", "questions"):
        add("faq", "FAQ section", 1, "no FAQ heading", f"Add '## FAQ' answering 3 real questions, e.g. 'Can I export my data from {competitor}?'")
    if not DATE_RE.search(text):
        add("last-updated", "Visible last-updated date", 2, "no 'Last updated: <Month Year>' or 'as of <Month Year>' found",
            "Add 'Last updated: <Month Year>' under the H1 and change it only when facts change.")
    # Trust
    if not page["quotes"]:
        add("testimonial", "Switcher testimonial", 2, "no quote block (blockquote or '>' line)",
            "Add a quote from a customer who switched, formatted as '> \"<quote>\" - Name, Title, Company'.")
    else:
        q = " ".join(page["quotes"])
        if not re.search(r"\d", q):
            add("quote-metrics", "Testimonial has a specific metric", 1, f"quote: \"{q[:80]}\"",
                "Ask the customer for one number (hours saved, cost change) and put it in the quote.")
        if not re.search(r"[-—–]\s*[A-Z][a-z]+ [A-Z][a-z]+,?\s", q + " "):
            add("quote-attribution", "Quote attributed with name and role", 2, f"quote: \"{q[:80]}\"",
                "Append '- Name, Title, Company' to each quote or drop it.")
    if page["links"] < 2 and not re.search(r"source:", low):
        add("sources", "Claims cite sources (internal heuristic: 2+ links or 'Source:' lines)", 2,
            f"{page['links']} link(s) found", "Link each pricing and feature claim to the public page it came from, with the date checked.")
    # Conversion
    cta = list(CTA_RE.finditer(text))
    if not cta:
        add("cta", "Call to action present", 3, "no CTA phrase (start trial, book demo, get started...)",
            "Add a button 'Start your free trial' under the TL;DR and after the migration section.")
    else:
        if cta[0].start() > len(text) * 0.3:
            add("cta-early", "CTA near the top (first 30%)", 2, f"first CTA \"{cta[0].group(0)}\" at {int(cta[0].start()/len(text)*100)}% of the text",
                "Move a CTA directly under the TL;DR.")
        if len(cta) < 2:
            add("cta-repeat", "CTA repeated after major sections", 1, "1 CTA found", "Repeat the CTA after the pricing and migration sections.")
    if not RISK_RE.search(text):
        add("risk-reversal", "Risk reversal near the CTA", 1, "no free trial / no credit card / money-back wording",
            "Add under the CTA: 'Free 14-day trial, no credit card' (use only terms you really offer).")
    return f


def format_text(res: dict) -> str:
    L = [res["verdict"], "",
         f"Read: {res['read']['words']} words, {res['read']['headings']} headings, "
         f"{res['read']['paragraphs']} paragraphs, {res['read']['quotes']} quotes, {res['read']['links']} links "
         f"({res['file']}; competitor: {res['competitor']}; keyword: {res['keyword']})", ""]
    for i, x in enumerate(res["findings"], 1):
        L += [f"{i}. [{x['id']}] {x['rule']}", f"   Found: {x['evidence']}", f"   Fix: {x['fix']}"]
    if res["next_actions"]:
        L += ["", "Next actions (by impact):"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", res["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Check a comparison page (md/html/txt) against SKILL.md quality rules.")
    ap.add_argument("input_file", nargs="?", help="comparison page file (.md, .html, .txt)")
    ap.add_argument("--input", dest="input_opt", help="same as the positional file")
    ap.add_argument("--competitor", required=True, help="competitor name the page covers")
    ap.add_argument("--keyword", help='target keyword (default: "<competitor> alternative")')
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input_file
    if not path:
        print("BLOCKED: no input file given", file=sys.stderr); return 2
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, UnicodeDecodeError) as e:
        print(f"BLOCKED: cannot read {path}: {e}", file=sys.stderr); return 2
    is_html = bool(re.search(r"(?i)<(html|body|h1|p)[\s>]", raw))
    page = parse_page(raw, is_html)
    words = len(page["text"].split())
    if words < MIN_WORDS:
        print(f"BLOCKED: {path} has {words} words; need a full comparison page (>= {MIN_WORDS})", file=sys.stderr); return 2
    keyword = a.keyword or f"{a.competitor} alternative"
    findings = check_page(page, a.competitor, keyword)
    findings.sort(key=lambda x: -x["severity"])
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    res = {"verdict": verdict, "file": os.path.basename(path), "competitor": a.competitor, "keyword": keyword,
           "read": {"words": words, "headings": len(page["headings"]), "paragraphs": len(page["paragraphs"]),
                    "quotes": len(page["quotes"]), "links": page["links"]},
           "findings": findings,
           "next_actions": [f"{x['id']}: {x['fix']}" for x in findings[:3]]}
    if a.format == "json" or a.json:
        print(json.dumps(res, indent=2))
    else:
        print(format_text(res))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
