#!/usr/bin/env python3
"""
aeo_content_auditor.py - check markdown/HTML content for the structures LLM answers tend to quote.

Each check is pass / fail (no blended score: a presence check cannot rank pages). Every failed
check quotes the page and gives a paste-ready fix. The checks are heuristics from this skill's
references, not a measurement of whether any LLM will cite the page.

Usage:
    python3 aeo_content_auditor.py article.md
    python3 aeo_content_auditor.py ./content --format json
    python3 aeo_content_auditor.py --path article.md          # legacy form

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, under 30 words, no .md/.html files).
"""

from __future__ import annotations

import argparse
import datetime
import json
import re
import sys
from pathlib import Path

RE_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)
RE_HTML_HEADING = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.IGNORECASE | re.DOTALL)
RE_MD_TABLE = re.compile(r"^\|.+\|\s*\n\|[\s\-:|]+\|\s*$", re.MULTILINE)
RE_HTML_TABLE = re.compile(r"<table\b", re.IGNORECASE)
RE_NUMBERED = re.compile(r"^\s*\d+[.)]\s+\S", re.MULTILINE)
RE_HTML_OL = re.compile(r"<ol\b", re.IGNORECASE)
RE_STEP_HEADING = re.compile(r"^#{1,4}\s+Step\s+\d+", re.IGNORECASE | re.MULTILINE)
RE_STAT = re.compile(r"\b\d+(?:\.\d+)?\s?%|[$€£]\s?\d[\d,.]*|\b\d{1,3}(?:,\d{3})+\b")
RE_SOURCE = re.compile(r"according to|\bsource:|cited from|\bper the\b|\bsurvey\b|\bstudy\b|\]\(https?://|<a\s[^>]*href", re.IGNORECASE)
RE_FRESH = re.compile(r"\b(?:last updated|updated on|updated|published on|published|date)\s*[:\-]?\s*(?:\d{4}-\d{2}-\d{2}|[A-Z][a-z]+ \d{1,2},? \d{4})", re.IGNORECASE)
RE_FRESH_TAG = re.compile(r"<time\b[^>]*datetime=|dateModified|datePublished", re.IGNORECASE)
RE_PDF = re.compile(r"[\w./:%-]+\.pdf\b", re.IGNORECASE)
RE_MD_IMG = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)")
RE_HTML_IMG = re.compile(r"<img\b[^>]*>", re.IGNORECASE)
RE_ALT = re.compile(r"\balt\s*=\s*([\"'])(.*?)\1", re.IGNORECASE)
QUESTION_START = re.compile(r"^(what|how|why|when|where|which|who|can|does|do|is|are|should)\b", re.IGNORECASE)
EXTS = (".md", ".markdown", ".html", ".htm")


def strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s)).strip()


def visible_text(text: str) -> str:
    t = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", t, flags=re.DOTALL | re.IGNORECASE)
    return strip_tags(t)


def headings_of(text: str) -> list[tuple[int, str]]:
    out = [(len(m.group(1)), m.group(2)) for m in RE_HEADING.finditer(text)]
    out += [(int(m.group(1)), strip_tags(m.group(2))) for m in RE_HTML_HEADING.finditer(text)]
    return out


def opening_paragraph(text: str) -> str:
    body = re.sub(r"^---\n.*?\n---\n", "", text, flags=re.DOTALL)
    body = re.sub(r"<(script|style|head)\b.*?</\1>", " ", body, flags=re.DOTALL | re.IGNORECASE)
    for block in re.split(r"\n\s*\n|</p>|</h\d>", body):
        b = strip_tags(block).strip()
        if b and not b.startswith(("#", "|", "-", "*", "!", "```")) and len(b.split()) >= 4:
            return b
    return ""


def first_sentence(s: str) -> str:
    m = re.match(r"(.+?[.!?])(\s|$)", s)
    return (m.group(1) if m else s)[:200]


def sentences_with_stats(text: str) -> list[str]:
    flat = re.sub(r"^#{1,6}\s+[^\n]*\n", "", text, flags=re.MULTILINE)
    flat = visible_text(flat)
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", flat) if RE_STAT.search(s)]


def check(rule: str, ok: bool, evidence: str, fix: str, source: str = "heuristic from references/llm-content-structuring.md") -> dict:
    return {"rule": rule, "passed": ok, "evidence": evidence, "fix": "" if ok else fix, "basis": source}


def audit(path: str, text: str) -> dict:
    words = len(visible_text(text).split())
    heads = headings_of(text)
    title = next((h for lv, h in heads if lv == 1), "") or (heads[0][1] if heads else "")
    topic = re.sub(r"^(what is|what are|how to)\s+", "", title, flags=re.IGNORECASE).rstrip("?").strip() or "your topic"
    first = opening_paragraph(text)
    checks: list[dict] = []

    # 1 definition
    what_is_head = any(re.match(r"what (is|are)\b", h, re.I) for _, h in heads[:4])
    defn = bool(re.match(r"^(?:\*\*)?[A-Z][\w\s/&'-]{1,60}?(?:\*\*)?\s+(?:is|are|refers to|means)\s+", first[:200]))
    checks.append(check(
        "definition-first", what_is_head or defn,
        f'opening: "{first_sentence(first)}"' if first else "no opening paragraph found",
        f'Start with a one-sentence definition, e.g. "{topic[:1].upper()}{topic[1:]} is <what it is> that <what it does for whom>."'))

    # 2 table
    tables = len(RE_MD_TABLE.findall(text)) + len(RE_HTML_TABLE.findall(text))
    cmp_words = re.search(r"\b(vs\.?|versus|compare|comparison|alternatives?|best|pricing|price)\b", title + " " + " ".join(h for _, h in heads), re.I)
    if tables == 0 and (cmp_words or words > 600):
        checks.append(check("comparison-table", False, "0 tables" + (f' (comparison wording in headings)' if cmp_words else f" in {words} words"),
                            f"Add a table: | Option | Price | Best for |\n|---|---|---|\n| {topic} | <value> | <use case> |"))
    else:
        checks.append(check("comparison-table", True, f"{tables} table(s)" if tables else "no comparison content, not applicable", ""))

    # 3 steps (only when the page is a how-to)
    howto = re.search(r"\bhow to\b|\bsteps?\b|\bguide\b|\bsetup\b|\bset up\b|\btutorial\b", title + " " + " ".join(h for _, h in heads), re.I)
    steps = len(RE_NUMBERED.findall(text)) + len(RE_STEP_HEADING.findall(text)) + len(RE_HTML_OL.findall(text))
    if howto and steps < 3:
        checks.append(check("numbered-steps", False, f'procedural heading "{title}" but {steps} numbered step(s)',
                            f'Write the procedure as numbered steps: "1. <verb> <object>." through "N. ..." (3 or more).'))
    else:
        checks.append(check("numbered-steps", True, f"{steps} step(s)" if steps else "not a how-to page, not applicable", ""))

    # 4 sourced statistics
    stat_sents = sentences_with_stats(text)
    unsourced = [s for s in stat_sents if not RE_SOURCE.search(s)]
    if not stat_sents:
        checks.append(check("sourced-numbers", False, "0 numeric claims (%, currency, large counts)",
                            f'Add at least one measured figure with its source: "According to <source> (<year>), <N>% of <group> <do X>."'))
    elif unsourced:
        checks.append(check("sourced-numbers", False, f'{len(unsourced)} of {len(stat_sents)} numeric claims lack a source, e.g. "{unsourced[0][:160]}"',
                            'Attach the source and year to the sentence: "<claim> (<source>, <year>)" or link it.'))
    else:
        checks.append(check("sourced-numbers", True, f"{len(stat_sents)} numeric claim(s), all sourced", ""))

    # 5 structure
    qh = [h for lv, h in heads if lv >= 2 and (h.endswith("?") or QUESTION_START.match(h))]
    if words >= 300 and len(heads) < 3:
        checks.append(check("headings", False, f"{len(heads)} heading(s) in {words} words",
                            "Break the page into sections with one H2 per question a reader asks, then a direct answer under each."))
    else:
        checks.append(check("headings", True, f"{len(heads)} heading(s), {len(qh)} phrased as questions", ""))
    if words >= 300 and heads and not qh:
        checks.append(check("question-headings", False, "no H2/H3 phrased as a question: " + ", ".join(f'"{h}"' for _, h in heads[1:3]),
                            f'Rename one heading as the question readers ask, e.g. "What is {topic}?", and answer it in the first sentence beneath.'))

    # 6 freshness
    fresh = bool(RE_FRESH.search(text) or RE_FRESH_TAG.search(text))
    checks.append(check("visible-date", fresh, "date found" if fresh else "no 'Last updated' date",
                        f"Add a visible line near the top: Last updated: {datetime.date.today().isoformat()}"))

    # 7 extractability
    imgs = [(m.group(1), m.group(2)) for m in RE_MD_IMG.finditer(text)]
    noalt = [src for alt, src in imgs if not alt.strip()]
    for tag in RE_HTML_IMG.findall(text):
        a = RE_ALT.search(tag)
        imgs.append(("", tag))
        if not (a and a.group(2).strip()):
            noalt.append(re.search(r"src\s*=\s*[\"']([^\"']+)", tag).group(1) if re.search(r"src\s*=", tag) else tag[:60])
    if noalt:
        checks.append(check("image-alt", False, f'{len(noalt)} of {len(imgs)} image(s) without alt text, e.g. "{noalt[0]}"',
                            'Add alt text that states the content of the image, e.g. alt="Bar chart: <metric> by <group>".', "accessibility and text extraction"))
    pdfs = sorted(set(RE_PDF.findall(text)))
    if pdfs:
        checks.append(check("pdf-only-content", False, f'links to PDF: "{pdfs[0]}"',
                            "Publish the key content of the PDF as an HTML section on the page and link the PDF as a download.", "text extraction"))

    if words < 300:
        checks.append(check("depth", False, f"{words} words", "Pages under 300 words rarely hold a definition, evidence and a next step; expand to answer the follow-up questions.", "heuristic, not a benchmark"))

    failed = [c for c in checks if not c["passed"]]
    return {"path": path, "words": words, "headings": len(heads), "checks": checks, "failed": len(failed)}


def collect(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    return sorted(p for p in root.rglob("*") if p.suffix.lower() in EXTS and not any(part.startswith(".") for part in p.relative_to(root).parts))


def render_text(results: list[dict], skipped: list[str]) -> str:
    total = sum(r["failed"] for r in results)
    out = ["# AEO content audit", "", f"Read {len(results)} file(s), {sum(r['words'] for r in results)} words."]
    for s in skipped:
        out.append(f"Skipped: {s}")
    out.append("")
    for r in results:
        out.append(f"## {r['path']} ({r['words']} words, {r['headings']} headings): {r['failed']} to fix")
        for c in r["checks"]:
            if c["passed"]:
                out.append(f"- PASS {c['rule']}: {c['evidence']}")
        for i, c in enumerate([c for c in r["checks"] if not c["passed"]], 1):
            out.append(f"- FIX {c['rule']}: {c['evidence']}")
            out.append(f"  Fix: {c['fix']}  _(basis: {c['basis']})_")
        out.append("")
    ranked = [(c["rule"], r["path"]) for r in results for c in r["checks"] if not c["passed"]][:3]
    if ranked:
        out.append("## Next actions")
        for i, (rule, p) in enumerate(ranked, 1):
            out.append(f"{i}. {p}: fix {rule}")
        out.append("")
    out.append("PASS" if total == 0 else f"FIX {total} issue{'s' if total != 1 else ''}")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Check content for AEO structures (definition, table, steps, sourced numbers, headings, date, alt text).",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="markdown/HTML file or directory")
    ap.add_argument("--path", help="legacy alias for the positional input")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write output to this file")
    a = ap.parse_args()
    target = a.input or a.path
    if not target:
        print("error: give a file or directory to audit", file=sys.stderr)
        return 2
    root = Path(target)
    if not root.exists():
        print(f"error: path not found: {target}", file=sys.stderr)
        return 2
    results, skipped = [], []
    for p in collect(root):
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            skipped.append(f"{p} ({type(e).__name__})")
            continue
        if len(visible_text(text).split()) < 30:
            skipped.append(f"{p} (under 30 words)")
            continue
        results.append(audit(str(p), text))
    if not results:
        print("error: nothing to audit: " + ("; ".join(skipped) if skipped else f"no .md/.html files under {target}"), file=sys.stderr)
        return 2
    total = sum(r["failed"] for r in results)
    if a.json or a.format == "json":
        out = json.dumps({"verdict": "PASS" if total == 0 else f"FIX {total}", "files": results, "skipped": skipped}, indent=2)
    else:
        out = render_text(results, skipped)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
