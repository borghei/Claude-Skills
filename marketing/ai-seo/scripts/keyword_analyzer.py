#!/usr/bin/env python3
"""Classify keywords by search intent and say how to shape a page for AI answers.

Intent comes from matched words in the keyword (quoted in the output). A keyword
with no intent word is reported as unclassified, never guessed. The priority is
an internal heuristic from intent and question form, not a measured AI Overview
rate; volume and difficulty are only echoed from your CSV.

Usage:
    python3 scripts/keyword_analyzer.py --keywords keywords.csv
    python3 scripts/keyword_analyzer.py --keyword "what is cloud cost optimization" --format json

Exit codes: 0 every keyword classified, 1 some keyword unclassified, 2 unusable input.
"""
import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

INTENT = {
    "informational": r"what is|what are|how to|how do|how does|why is|why do|guide|tutorial|explain|definition|meaning|examples?|overview|difference between",
    "commercial": r"best|top|reviews?|comparison|vs|versus|alternatives?|compare|which|ratings?|recommended",
    "transactional": r"buy|purchase|price|pricing|how much|discount|deal|coupon|order|subscribe|sign up|free trial|download|get started",
    "navigational": r"login|log in|sign in|dashboard|account|support|contact|official|docs|documentation",
}
FORMATS = {
    "informational": ("Definition block, then numbered steps", "Article + BreadcrumbList",
                      "Heading \"{q}\" with a 40-60 word direct answer under it."),
    "commercial": ("Comparison table with a stated pick", "Product + Review (or ItemList)",
                   "Heading \"{q}\" followed by a table: option, best for, price, limit."),
    "transactional": ("Pricing table and plan details", "Product with Offer",
                      "Heading \"{q}\" with the price in the first sentence and a plan table."),
    "navigational": ("Short answer linking the official page", "Organization or WebSite",
                     "A one-sentence answer for \"{q}\" that links the exact destination URL."),
}
QUESTION = re.compile(r"^(what|how|why|when|where|who|which|can|does|do|is|are)\b", re.I)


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


def analyze_keyword(kw, volume=None, difficulty=None):
    low = kw.lower().strip().rstrip("?")
    hits = {}
    for intent, pat in INTENT.items():
        found = re.findall(rf"\b({pat})\b", low)
        if found:
            hits[intent] = found
    question = bool(QUESTION.match(low)) or kw.strip().endswith("?")
    if hits:
        intent = "informational" if question and "informational" in hits else max(hits, key=lambda k: len(hits[k]))
        signal = hits[intent]
    elif question:
        intent, signal = "informational", [low.split()[0]]
    else:
        intent, signal = "unclassified", []
    r = {"keyword": kw, "intent": intent, "matched_terms": signal, "question_form": question}
    if intent == "unclassified":
        r["priority"] = "Unclassified"
        r["fix"] = f"Add an intent word to \"{kw}\" (what is / how to / best / pricing / login) or drop it from the list."
    else:
        prim, schema, tmpl = FORMATS[intent]
        r["priority"] = "High" if intent in ("informational", "commercial") and question else \
            "Medium" if intent in ("informational", "commercial") else "Low"
        r["recommended_format"] = {"content": prim, "schema": schema}
        q = kw.strip().rstrip("?")
        q = q[:1].upper() + q[1:]
        if intent == "informational" and question and not re.match(r"how to\b", q, re.I):
            q += "?"
        r["fix"] = tmpl.format(q=q)
    if volume is not None:
        r["volume"] = volume
    if difficulty is not None:
        r["difficulty"] = difficulty
    return r


def load_csv(path):
    raw = read_source(path)
    if not raw.strip():
        die(f"{path} is empty")
    if raw.lstrip()[:1] in "{[":
        die(f"{path} looks like JSON, not a keyword list (CSV or one keyword per line)")
    rows = list(csv.reader(io.StringIO(raw)))
    head = [c.strip().lower() for c in rows[0]]
    kcol = next((head.index(n) for n in ("keyword", "query", "term") if n in head), None)
    body = rows[1:] if kcol is not None else rows
    kcol = kcol or 0
    col = lambda names: next((head.index(n) for n in names if n in head), None)
    vcol, dcol = col(("volume", "search_volume", "search volume")), col(("difficulty", "kd"))
    out, skipped = [], 0
    num = lambda s: int(s.replace(",", "")) if s and re.fullmatch(r"[\d,]+", s.strip()) else None
    for r in body:
        if len(r) <= kcol or not r[kcol].strip():
            skipped += 1
            continue
        if not re.search(r"[A-Za-z]{2}", r[kcol]) or r[kcol].strip()[:1] in "{[<":
            die(f"not a keyword: \"{r[kcol].strip()[:40]}\" (expected words, one keyword per row)")
        out.append((r[kcol].strip(), num(r[vcol]) if vcol is not None and len(r) > vcol else None,
                    num(r[dcol]) if dcol is not None and len(r) > dcol else None))
    return out, skipped


def main():
    ap = argparse.ArgumentParser(description="Classify keyword intent and recommend an AI-answer page format.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--keywords", help="CSV with a keyword/query/term column, or one keyword per line; - for stdin")
    g.add_argument("--keyword", help="single keyword")
    ap.add_argument("--input", help="alias for --keywords")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--sort", choices=["priority", "ai_score", "volume", "keyword"], default="priority",
                    help="ai_score is kept as an alias of priority")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    skipped = 0
    if a.keyword is not None:
        if not a.keyword.strip():
            die("empty keyword")
        items = [(a.keyword, None, None)]
    else:
        path = a.keywords or a.input
        if not path:
            die("give --keywords FILE or --keyword TEXT")
        p = path
        items, skipped = load_csv(p)
        if not items:
            die(f"no keywords found in {path}")
    res = [analyze_keyword(*i) for i in items]
    order = {"High": 0, "Medium": 1, "Low": 2, "Unclassified": 3}
    if a.sort == "volume":
        res.sort(key=lambda r: -(r.get("volume") or 0))
    elif a.sort == "keyword":
        res.sort(key=lambda r: r["keyword"].lower())
    else:
        res.sort(key=lambda r: order[r["priority"]])
    bad = [r for r in res if r["intent"] == "unclassified"]
    verdict = "PASS" if not bad else f"FIX {len(bad)} unclassified keyword{'s' if len(bad) != 1 else ''}"
    top = [r["fix"] for r in res if r["priority"] == "High"][:3] or [r["fix"] for r in res][:3]
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": {"keywords": len(res), "rows_skipped": skipped},
                          "heuristic_note": "intent from matched words; priority is an internal heuristic, not a measured AI Overview rate",
                          "keywords": res, "next_actions": top}, indent=2))
    else:
        print(f"Read {len(res)} keywords ({skipped} blank rows skipped). Priority is a heuristic from intent + question form.\n")
        print(f"{'Keyword':<42}{'Intent':<15}{'Priority':<13}Matched")
        for r in res:
            print(f"{r['keyword'][:40]:<42}{r['intent']:<15}{r['priority']:<13}{', '.join(r['matched_terms']) or '-'}")
        print("\nFix per keyword:")
        for r in res:
            print(f"  - {r['keyword']}: {r['fix']}")
        print("\nNext actions:")
        for i, t in enumerate(top, 1):
            print(f"  {i}. {t}")
        print(f"\n{verdict}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
