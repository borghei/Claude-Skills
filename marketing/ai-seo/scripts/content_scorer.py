#!/usr/bin/env python3
"""AI citability audit for one page (Markdown or HTML).

Checks structural and authority signals that make a passage easy for an AI
answer engine to lift and attribute. Every thresholds is an internal heuristic
(not a platform rule). Every failed check quotes the input and gives a fix.

Usage:
    python3 scripts/content_scorer.py page.md
    python3 scripts/content_scorer.py page.html --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

QWORDS = r"(what|how|why|when|where|who|is|can|do|does|should)"
FILLERS = (r"delve|landscape|crucial|leverage|robust|comprehensive|holistic|foster|facilitate|"
           r"utilize|furthermore|moreover|navigate|streamline|cutting-edge|game-changer|"
           r"paradigm|synergy|ecosystem|empower|transformative|seamless")
VAGUE = (r"many companies|studies show|experts say|leading brands|significantly improved|"
         r"a growing number|research shows|it is well known")
HEDGES = (r"it'?s important to note|it'?s worth mentioning|one might argue|in many cases|"
          r"it goes without saying|needless to say")


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def read_source(path):
    """Read a file, or stdin when path is "-"."""
    if path == "-":
        try:
            return sys.stdin.read()
        except UnicodeDecodeError:
            die("cannot read stdin as UTF-8 text")
    p = Path(path)
    if not p.is_file():
        die(f"file not found: {path}")
    try:
        return p.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError):
        die(f"cannot read {path} as UTF-8 text")


def html_to_markdown(raw):
    """Small HTML-to-Markdown pass so one set of checks serves both formats."""
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    for n in range(1, 7):
        t = re.sub(rf"(?is)<h{n}\b[^>]*>(.*?)</h{n}>", lambda m, n=n: "\n\n" + "#" * n + " " + m.group(1) + "\n\n", t)
    t = re.sub(r"(?is)<li\b[^>]*>", "\n- ", t)
    t = re.sub(r"(?is)</?(p|div|section|article|ul|ol|table|tr|br)\b[^>]*>", "\n", t)
    t = re.sub(r"(?is)</t[dh]>", " | ", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    t = html.unescape(t)
    return re.sub(r"[ \t]+", " ", t)


def snippet(s, n=90):
    s = re.sub(r"\s+", " ", s).strip()
    return s if len(s) <= n else s[:n - 3] + "..."


def analyze(raw):
    is_html = bool(re.search(r"(?i)<(html|body|h[1-6]|p|article)\b", raw))
    text = html_to_markdown(raw) if is_html else raw
    words = text.split()
    wc = len(words)
    h1 = re.search(r"^#\s+(.+)$", text, re.M)
    topic = h1.group(1).strip() if h1 else "<topic>"
    findings = []

    def add(check, group, quote, rule, fix):
        findings.append({"check": check, "group": group, "quote": quote, "rule": rule, "fix": fix})

    # Definition in the first 200 words
    first = " ".join(words[:200])
    if not re.search(r"[A-Z][^.\n]{2,80}\b(is an?|is the|are|refers to|means|is defined as)\b[^.\n]+\.", first):
        add("definition_in_first_200_words", "extractability", snippet(first),
            "an opening sentence of the form '<term> is <category> that <purpose>' within the first 200 words (heuristic)",
            f"Open with: \"{topic} is <what it is> that <what it does for whom>.\"")

    steps = re.findall(r"^\s*\d+[.)]\s+.+$", text, re.M)
    questions = re.findall(rf"^#{{2,3}}\s+{QWORDS}\b.*$", text, re.M | re.I)
    table_rows = re.findall(r"^\s*\|.*\|.*\|", text, re.M)
    h2s = re.findall(r"^##\s+.+$", text, re.M)
    if len(questions) < 2:
        add("faq_headings", "extractability", f"{len(questions)} question-style H2/H3 headings",
            "at least 2 headings phrased as the question a user asks (heuristic)",
            f"Rename a heading to a question, e.g. \"## What is {topic}?\" and answer it in the next 40-60 words.")
    if len(h2s) < 3:
        add("h2_sections", "extractability", f"{len(h2s)} H2 sections",
            "at least 3 self-contained H2 sections (heuristic)",
            "Split the page so each H2 answers one question without needing the sections above it.")
    if len(steps) < 3 and len(table_rows) < 4:
        add("list_or_table", "extractability", f"{len(steps)} numbered steps, {len(table_rows)} table rows",
            "at least 3 numbered steps or a table of 4+ rows (heuristic)",
            "Turn the main process into a numbered list (3+ steps) or the main comparison into a table.")

    stats = re.findall(r"[^.\n]*\b(?i:according to|per|based on|reported by|published by)\s+(?:the\s+)?[A-Z][^.\n]*\d[^.\n]*", text)
    if len(stats) < 1:
        add("attributed_statistics", "authority", "no sentence pairs a number with a named source",
            "at least 1 number with a named source and year (heuristic)",
            "Rewrite any bare figure as: \"According to <Publisher> (<year>), <figure>.\" with a link.")

    schema = re.search(r"application/ld\+json|schema\.org|\"@type\"", raw)
    if not schema:
        add("schema_markup", "extractability", "no JSON-LD or schema.org reference found",
            "JSON-LD for at least the page type (heuristic)",
            'Add: <script type="application/ld+json">{"@context":"https://schema.org","@type":"Article",'
            f'"headline":"{topic}","author":{{"@type":"Person","name":"<author>"}},'
            '"datePublished":"<YYYY-MM-DD>","dateModified":"<YYYY-MM-DD>"}</script>')

    if not re.search(r"(?i)\bwritten by\b|\bauthor\s*[:=]|name=[\"']author|rel=[\"']author|\bby\s+[A-Z][a-z]+\s+[A-Z][a-z]+", raw):
        add("author_attribution", "authority", "no byline, author meta or 'written by' found",
            "a named author on the page (heuristic)", "Add a byline under the H1: \"By <Full Name>, <role>\" linking to a bio page.")

    cites = re.findall(r"(?i)according to|source:|cited from|published in|reported by|\((?:19|20)\d{2}\)", text)
    if len(cites) < 3:
        add("source_citations", "authority", f"{len(cites)} citation cues ('according to', 'Source:', '(2024)')",
            "at least 3 cited sources (heuristic)", "Add 3 inline citations in the form \"(Publisher, year)\" linked to the source.")

    if not re.search(r"(?i)last updated|updated on|date(?:Published|Modified)|published (?:on )?\w+|\b20[2-3]\d\b", raw):
        add("recency_signal", "authority", "no date or 'last updated' text found",
            "a visible publish or update date (heuristic)", "Add \"Last updated: <Month YYYY>\" under the byline and match it in dateModified.")

    vague = [m.group(0) for m in re.finditer(rf"(?i)\b({VAGUE})\b", text)]
    for v in vague[:3]:
        add("vague_claim", "authority", snippet(v), "unattributed claims are not citable (heuristic)",
            f"Replace \"{v}\" with a named source and number, or delete the sentence.")

    fill = [m.group(0) for m in re.finditer(rf"(?i)\b({FILLERS})\b", text)]
    if len(fill) > 3 and len(fill) / max(wc, 1) * 1000 > 4:
        uniq = sorted(set(f.lower() for f in fill))
        add("filler_words", "style", ", ".join(uniq[:6]) + f" ({len(fill)} hits in {wc} words)",
            "more than 3 filler words and over 4 per 1000 words (heuristic)",
            f"Replace each with a plain verb, e.g. \"{uniq[0]}\" becomes a concrete word for what actually happens.")

    dashes = [m.start() for m in re.finditer(r"—|(?<=\w) -- (?=\w)", text)]
    if wc and len(dashes) / wc * 500 > 2:
        add("em_dash_overuse", "style", f"{len(dashes)} dashes in {wc} words",
            "more than 2 em-dashes per 500 words (heuristic)", "Replace most dashes with a period or comma.")

    for m in list(re.finditer(rf"(?i)\b({HEDGES})\b", text))[:3]:
        add("hedging", "style", snippet(text[m.start():m.end() + 60]),
            "hedging openers add words without information (heuristic)", f"Delete \"{m.group(0)}\" and start with the fact.")

    read = {"format": "html" if is_html else "markdown", "words": wc, "h2_sections": len(h2s),
            "question_headings": len(questions), "numbered_steps": len(steps), "table_rows": len(table_rows)}
    return read, findings


def main():
    ap = argparse.ArgumentParser(description="Audit a page for AI-search citability (heuristic checks, exit 1 on findings).")
    ap.add_argument("file", nargs="?", help="Markdown or HTML file, or - for stdin")
    ap.add_argument("--input", dest="input_opt", help="same as the positional file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    path = a.file or a.input_opt
    if not path:
        die("no input file given")
    p = Path(path)
    raw = read_source(path)
    if len(raw.split()) < 30:
        die(f"{path} has fewer than 30 words; nothing to audit")
    read, findings = analyze(raw)
    nxt = []
    for f in findings:
        if f["check"] not in [n["check"] for n in nxt]:
            nxt.append(f)
        if len(nxt) == 3:
            break
    verdict = "PASS" if not findings else f"FIX {len(findings)} issues"
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "file": str(p), "read": read, "findings": findings,
                          "next_actions": [n["fix"] for n in nxt]}, indent=2))
    else:
        print(f"Read {p}: {read['format']}, {read['words']} words, {read['h2_sections']} H2, "
              f"{read['question_headings']} question headings, {read['numbered_steps']} numbered steps, {read['table_rows']} table rows")
        for i, f in enumerate(findings, 1):
            print(f"\n{i}. [{f['group']}] {f['check']}\n   Found: {f['quote']}\n   Rule: {f['rule']}\n   Fix: {f['fix']}")
        if nxt:
            print("\nNext actions:")
            for i, n in enumerate(nxt, 1):
                print(f"  {i}. {n['fix']}")
        print(f"\n{verdict}")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
