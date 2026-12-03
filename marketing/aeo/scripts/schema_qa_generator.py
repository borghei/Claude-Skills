#!/usr/bin/env python3
"""
schema_qa_generator.py — Generate JSON-LD FAQ / QAPage / HowTo schema from content.

Reads a markdown or HTML file; extracts Q&A pairs (or how-to steps); emits
JSON-LD schema ready to embed in <head>.

Detection patterns:
  - FAQ: Q&A patterns (Q: ... A: ...) or heading-followed-by-paragraph
  - QAPage: single Q&A
  - HowTo: numbered steps under # How to ... heading

Stdlib only. The schema is built only from pairs found in the file; nothing is invented.

Usage:
    python3 schema_qa_generator.py article.md
    python3 schema_qa_generator.py article.md --schema-type FAQPage --format json
    python3 schema_qa_generator.py --content faq.md --output schema.html      # legacy form

Exit codes: 0 schema generated, 1 content has no extractable Q&A or steps (fix printed),
2 unusable input (missing, empty, unreadable, under 20 words).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any


# Q&A heading patterns: H2/H3 questions followed by content
RE_HEADING_QA = re.compile(
    r"^#{2,3}[ \t]+([^\n]*\?)[ \t]*\n+((?:(?!#{1,6}[ \t]).+\n?)+)",
    re.MULTILINE,
)
# Q: / A: pattern
RE_QA_PATTERN = re.compile(
    r"(?:^|\n)(?:\*\*)?Q(?:uestion)?:?\s*[:\-]?\s*(.+?)(?:\*\*)?\n+(?:\*\*)?A(?:nswer)?:?\s*[:\-]?\s*(.+?)(?=\n+(?:Q(?:uestion)?:|\n#|\Z))",
    re.IGNORECASE | re.DOTALL,
)
# How-to step heading
RE_HOWTO_STEP = re.compile(
    r"^#{2,4}[ \t]+Step[ \t]+\d+:?[ \t]*([^\n]+?)[ \t]*\n+((?:(?!#{1,6}[ \t]).+\n?)+)",
    re.IGNORECASE | re.MULTILINE,
)
# How-to overall heading
RE_HOWTO_HEADING = re.compile(r"^#\s+How\s+to\s+(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


@dataclass
class QAPair:
    question: str
    answer: str


@dataclass
class HowToStep:
    name: str
    text: str


def clean_text(text: str) -> str:
    """Strip markdown formatting; trim whitespace."""
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)  # bold
    text = re.sub(r"\*([^*]+)\*", r"\1", text)  # italic
    text = re.sub(r"`([^`]+)`", r"\1", text)  # inline code
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)  # links
    text = re.sub(r"\s+", " ", text)  # collapse whitespace
    return text.strip()


def html_to_markdown(text: str) -> str:
    """Minimal conversion so HTML pages use the same extractors."""
    t = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<h([1-6])\b[^>]*>(.*?)</h\1>", lambda m: "\n\n" + "#" * int(m.group(1)) + " " + re.sub(r"<[^>]+>", "", m.group(2)).strip() + "\n\n", t, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"</(p|li|div)>", "\n\n", t, flags=re.IGNORECASE)
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\n{3,}", "\n\n", t)


def cap_sentences(text: str, limit: int) -> str:
    """Trim to `limit` chars at a sentence boundary instead of mid-word."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > 40 else cut.rsplit(" ", 1)[0] + "..."


def extract_qa_pairs(text: str) -> list[QAPair]:
    pairs: list[QAPair] = []
    # Pattern 1: H2/H3 questions
    for m in RE_HEADING_QA.finditer(text):
        question = clean_text(m.group(1))
        answer = cap_sentences(clean_text(m.group(2)), 500)  # cap answer at 500 chars
        if question and answer and len(question) < 200 and not any(p.question.lower() == question.lower() for p in pairs):
            pairs.append(QAPair(question=question, answer=answer))
    # Pattern 2: Q: / A:
    for m in RE_QA_PATTERN.finditer(text):
        question = clean_text(m.group(1).rstrip("?") + "?")
        answer = cap_sentences(clean_text(m.group(2)), 500)
        if question and answer and len(question) < 200:
            # Avoid duplicates
            if not any(p.question.lower() == question.lower() for p in pairs):
                pairs.append(QAPair(question=question, answer=answer))
    return pairs


def extract_howto_steps(text: str) -> tuple[str, list[HowToStep]]:
    """Returns (howto_title, steps)."""
    howto_match = RE_HOWTO_HEADING.search(text)
    if not howto_match:
        return "", []
    title = clean_text(howto_match.group(1))
    steps: list[HowToStep] = []
    for m in RE_HOWTO_STEP.finditer(text):
        name = clean_text(m.group(1))
        step_text = cap_sentences(clean_text(m.group(2)), 400)
        steps.append(HowToStep(name=name, text=step_text))
    return title, steps


def build_faq_schema(pairs: list[QAPair]) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": p.question,
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": p.answer,
                },
            }
            for p in pairs
        ],
    }


def build_qapage_schema(pair: QAPair) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "QAPage",
        "mainEntity": {
            "@type": "Question",
            "name": pair.question,
            "acceptedAnswer": {
                "@type": "Answer",
                "text": pair.answer,
            },
        },
    }


def build_howto_schema(title: str, steps: list[HowToStep]) -> dict[str, Any]:
    return {
        "@context": "https://schema.org",
        "@type": "HowTo",
        "name": f"How to {title}",
        "step": [
            {
                "@type": "HowToStep",
                "name": s.name,
                "text": s.text,
            }
            for s in steps
        ],
    }


def auto_detect_schema_type(pairs: list[QAPair], howto_steps: list[HowToStep]) -> str:
    if len(howto_steps) >= 3:
        return "HowTo"
    if len(pairs) >= 3:
        return "FAQPage"
    if len(pairs) == 1:
        return "QAPage"
    if len(pairs) == 2:
        return "FAQPage"
    return "none"


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Generate JSON-LD FAQPage / QAPage / HowTo from Q&A or steps found in a content file",
        epilog="Exit codes: 0 generated, 1 nothing extractable, 2 unusable input.")
    p.add_argument("input", nargs="?", help="markdown or HTML file")
    p.add_argument("--content", help="legacy alias for the positional input")
    p.add_argument("--schema-type", choices=["FAQPage", "QAPage", "HowTo", "auto"], default="auto")
    p.add_argument("--format", choices=["text", "json", "json-ld", "html", "wrapped-json"], default="text",
                   help="text: verdict + paste-ready <script> block; json: report with schema; legacy json-ld (schema only), html (script tag only), wrapped-json (= json)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write output to this file")
    return p.parse_args()


def emit(args: argparse.Namespace, out: str) -> None:
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)


def main() -> int:
    args = parse_args()
    src = args.input or args.content
    if not src:
        print("error: give a markdown or HTML file", file=sys.stderr)
        return 2
    try:
        text = Path(src).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {src}: {e}", file=sys.stderr)
        return 2
    if len(text.split()) < 20:
        print(f"error: {src} has under 20 words; nothing to extract from", file=sys.stderr)
        return 2
    if Path(src).suffix.lower() in (".html", ".htm") or re.search(r"<h[1-6]\b", text):
        text = html_to_markdown(text)

    pairs = extract_qa_pairs(text)
    howto_title, howto_steps = extract_howto_steps(text)
    want_json = args.json or args.format in ("json", "wrapped-json")

    schema_type = args.schema_type
    if schema_type == "auto":
        schema_type = auto_detect_schema_type(pairs, howto_steps)
    ok = {"FAQPage": bool(pairs), "QAPage": bool(pairs), "HowTo": bool(howto_steps)}.get(schema_type, False)
    if not ok:
        heads = re.findall(r"^#{2,3}\s+(.+?)\s*$", text, flags=re.MULTILINE)[:2]
        fix = ('Turn a heading into a question and answer it directly beneath, e.g. "## ' +
               (heads[0].rstrip("?") + '?' if heads else "What is <topic>?") + '" followed by a one-to-three sentence answer; '
               'or add "# How to <task>" with "## Step 1: <verb> <object>" sections.')
        msg = f"no {schema_type if schema_type != 'none' else 'Q&A or how-to'} content found in {src}"
        if want_json:
            emit(args, json.dumps({"verdict": f"BLOCKED: {msg}", "schema_type": schema_type, "qa_pairs_read": len(pairs),
                                   "howto_steps_read": len(howto_steps), "fix": fix}, indent=2))
        else:
            emit(args, f"BLOCKED: {msg}\nRead 0 usable Q&A pairs, {len(howto_steps)} how-to steps.\nFix: {fix}")
        return 1

    if schema_type == "FAQPage":
        schema = build_faq_schema(pairs)
    elif schema_type == "QAPage":
        schema = build_qapage_schema(pairs[0])
    else:
        schema = build_howto_schema(howto_title, howto_steps)
    snippet = f'<script type="application/ld+json">\n{json.dumps(schema, indent=2)}\n</script>'
    n = len(howto_steps) if schema_type == "HowTo" else (1 if schema_type == "QAPage" else len(pairs))

    if args.format == "json-ld":
        out = json.dumps(schema, indent=2)
    elif args.format == "html":
        out = snippet
    elif want_json:
        out = json.dumps({"verdict": f"PASS {schema_type} with {n} item(s)", "schema_type": schema_type, "items": n,
                          "qa_pairs_read": len(pairs), "howto_steps_read": len(howto_steps), "schema": schema, "snippet": snippet}, indent=2)
    else:
        out = (f"# {schema_type} schema for {src}\n\nRead {len(pairs)} Q&A pair(s) and {len(howto_steps)} how-to step(s); "
               f"used {n}.\n\nPaste into the page <head>:\n\n```html\n{snippet}\n```\n\n"
               "Note: the markup must match text visible on the page. Google retired FAQ rich results in 2026 (see SKILL.md), so the visible Q&A matters more than this markup.\n\n"
               f"PASS {schema_type} with {n} item(s)")
    emit(args, out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
