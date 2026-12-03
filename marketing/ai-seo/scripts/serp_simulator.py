#!/usr/bin/env python3
"""Show which passage of a page best answers a query, as an AI answer engine might lift it.

Ranks paragraphs, lists, tables and sections by word overlap with the query plus
a small block-type bonus. A block with no query-term overlap is never shown.
This is a term-overlap simulation, not a model of any specific platform.

Usage:
    python3 scripts/serp_simulator.py --content page.md --query "what is cloud cost optimization"
    python3 scripts/serp_simulator.py --content page.html --query "how to reduce AWS costs" --format json

Exit codes: 0 a strong extractable answer exists, 1 none (finding + fix), 2 unusable input.
"""
import argparse
import html
import json
import re
import sys
from pathlib import Path

STOP = set("a an the of to in on for and or is are was be it its with by as at from that this what how why when where who which do does can i you your we".split())
MIN_RELEVANCE = 50  # share of query terms (percent) a block must contain to count as an answer (heuristic)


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


def terms(s):
    return [t for t in re.findall(r"[a-z0-9]+", s.lower()) if t not in STOP]


def to_markdown(raw):
    if not re.search(r"(?i)<(html|body|h[1-6]|p|article)\b", raw):
        return raw
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", raw)
    for n in range(1, 7):
        t = re.sub(rf"(?is)<h{n}\b[^>]*>(.*?)</h{n}>", lambda m, n=n: "\n\n" + "#" * n + " " + m.group(1) + "\n\n", t)
    t = re.sub(r"(?is)<li\b[^>]*>", "\n- ", t)
    t = re.sub(r"(?is)</?(p|div|section|article|ul|ol|br)\b[^>]*>", "\n\n", t)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return html.unescape(re.sub(r"[ \t]+", " ", t))


def blocks_of(text):
    """Yield (kind, heading, text) for paragraphs, lists and tables under their nearest heading."""
    heading, out = "(top of page)", []
    for chunk in re.split(r"\n\s*\n", text):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.match(r"^#{1,6}\s+(.+?)\s*(\n|$)", chunk)
        if m:
            heading = m.group(1)
            chunk = chunk[m.end():].strip()
            if not chunk:
                continue
        lines = chunk.splitlines()
        if sum(1 for l in lines if re.match(r"^\s*\d+[.)]\s+", l)) >= 2:
            kind = "numbered_steps"
        elif sum(1 for l in lines if re.match(r"^\s*[-*]\s+", l)) >= 2:
            kind = "bullet_list"
        elif sum(1 for l in lines if l.strip().startswith("|")) >= 3:
            kind = "table"
        elif re.search(r"\b(is an?|is the|refers to|means|is defined as)\b", chunk[:300]):
            kind = "definition"
        else:
            kind = "paragraph"
        out.append((kind, heading, chunk))
    return out


BONUS = {"definition": 15, "numbered_steps": 12, "table": 10, "bullet_list": 5, "paragraph": 0}


def simulate(text, query, top):
    q = set(terms(query))
    scored = []
    for kind, heading, chunk in blocks_of(text):
        words = chunk.split()
        toks = set(terms(chunk + " " + heading))
        hit = q & toks
        if not hit:
            continue
        rel = round(len(hit) / len(q) * 100)
        pen = -20 if len(words) < 15 else (-10 if len(words) > 300 else 0)
        score = rel + (BONUS[kind] if rel >= MIN_RELEVANCE else 0) + pen  # ordering key only, never shown
        clean = re.sub(r"\s+", " ", chunk)
        snip = clean if len(clean) <= 300 else (clean[:300].rsplit(". ", 1)[0] + "." if ". " in clean[:300] else clean[:297] + "...")
        scored.append({"heading": heading, "block_type": kind, "words": len(words), "query_terms_matched": sorted(hit),
                       "relevance_pct": rel, "_order": score, "snippet": snip})
    scored.sort(key=lambda b: -b["_order"])
    seen, res = set(), []
    for b in scored:
        k = b["snippet"][:100]
        if k not in seen:
            seen.add(k)
            res.append(b)
    for i, b in enumerate(res, 1):
        b["rank"] = i
        del b["_order"]
    return res[:top], len(scored)


def main():
    ap = argparse.ArgumentParser(description="Simulate which passage answers a query (term-overlap heuristic).")
    ap.add_argument("--content", help="Markdown or HTML file, or - for stdin")
    ap.add_argument("--input", help="alias for --content")
    ap.add_argument("--query", required=True)
    ap.add_argument("--top", type=int, default=3, help="blocks to show (default 3)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    fmt = "json" if a.json else a.format
    path = a.content or a.input
    if not path:
        die("give --content FILE")
    p = Path(path)
    if not terms(a.query):
        die("query has no searchable words")
    if a.top < 1:
        die("--top must be at least 1")
    raw = read_source(path)
    text = to_markdown(raw)
    if len(text.split()) < 20:
        die(f"{path} has fewer than 20 words")
    res, matched = simulate(text, a.query, a.top)
    best = res[0] if res else None
    ok = bool(best and best["relevance_pct"] >= MIN_RELEVANCE)
    fix = None
    if not ok:
        fix = (f"No block contains at least {MIN_RELEVANCE}% of the query terms. Add a heading \"{a.query.strip().rstrip('?').capitalize()}\" "
               "followed by a 40-60 word answer that repeats those terms.")
    verdict = "PASS" if ok else "FIX 1 issue: page has no extractable answer for this query"
    if fmt == "json":
        print(json.dumps({"verdict": verdict, "query": a.query, "file": str(p),
                          "read": {"words": len(text.split()), "blocks_matching_query": matched},
                          "blocks": res, "fix": fix, "next_actions": [fix] if fix else []}, indent=2))
    else:
        print(f"Read {p}: {len(text.split())} words, {matched} blocks share terms with the query \"{a.query}\"")
        for i, b in enumerate(res, 1):
            print(f"\n#{i} {b['block_type']}, {b['words']} words, under \"{b['heading']}\"")
            print(f"   matched: {', '.join(b['query_terms_matched'])} ({b['relevance_pct']}% of query terms; ranking is a term-overlap heuristic, not a score)")
            print(f"   snippet: {b['snippet']}")
        if fix:
            print(f"\nFix: {fix}")
        print(f"\n{verdict}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
