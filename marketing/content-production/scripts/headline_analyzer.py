#!/usr/bin/env python3
"""Headline analyzer: checks headlines against length, weak-word, hook and keyword rules.

Usage:
    python3 scripts/headline_analyzer.py --headline "10 Ways to Cut Cloud Costs in 2026"
    python3 scripts/headline_analyzer.py headlines.txt --keyword "cloud costs"
    python3 scripts/headline_analyzer.py --headlines headlines.txt --format json

Exit codes: 0 every headline clean, 1 at least one finding, 2 unusable input.
All thresholds are internal heuristics (search-result titles are truncated by
engines at roughly 600 px, about 60 characters), not measured benchmarks.
"""
import argparse
import json
import re
import sys
from pathlib import Path

WEAK_WORDS = ['things', 'stuff', 'nice', 'good', 'bad', 'great', 'awesome', 'interesting',
              'important', 'very', 'really', 'basically', 'actually']
HOOK_PATTERNS = {
    "number list": r'^\d+\s+',
    "how-to": r'^how\s+to\b',
    "question": r'\?$',
    "comparison": r'\bvs\.?\b|\bversus\b',
    "guide": r'\b(guide|checklist|template|framework)\b',
    "colon format": r':',
}
MIN_LEN, MAX_LEN = 30, 60


def shorten(hl, limit=MAX_LEN):
    """Cut at a colon/dash or a word boundary so the result fits the limit."""
    for sep in (":", " - ", " – ", " — ", "|"):
        if sep in hl:
            head = hl.split(sep)[0].strip()
            if MIN_LEN <= len(head) <= limit:
                return head
    toks = hl[:limit].rsplit(" ", 1)[0].rstrip(",:;-").split()
    while len(toks) > 3 and toks[-1].lower() in {"the", "a", "an", "of", "to", "for", "and", "that", "are", "is", "in", "on", "with", "about"}:
        toks.pop()
    return " ".join(toks)


def analyze(headline, keyword=None):
    hl = headline.strip()
    low = hl.lower()
    words = re.findall(r"[A-Za-z0-9'À-ɏ]+", hl)
    findings = []
    n = len(hl)
    if n > MAX_LEN:
        findings.append({"rule": "length", "quote": hl,
                         "detail": f"{n} chars, over the {MAX_LEN}-char limit (heuristic: titles truncate near 60)",
                         "fix": shorten(hl)})
    elif n < MIN_LEN:
        findings.append({"rule": "length", "quote": hl,
                         "detail": f"{n} chars, under the {MIN_LEN}-char floor (heuristic)",
                         "fix": f"{hl}: A Practical Guide" if len(words) >= 2 else "Add the reader benefit or outcome after a colon"})
    weak = [w for w in WEAK_WORDS if re.search(rf'\b{w}\b', low)]
    for w in weak:
        findings.append({"rule": "weak word", "quote": w,
                         "detail": f"'{w}' says nothing specific",
                         "fix": f"Delete '{w}' or replace it with the concrete thing it stands for"})
    if len(words) < 3 or not re.search(r'[A-Za-z]{3,}', hl):
        findings.append({"rule": "not a headline", "quote": hl,
                         "detail": "fewer than 3 words or no real words",
                         "fix": "Write a phrase that names the topic and the reader benefit"})
    elif not any(re.search(p, low) for p in HOOK_PATTERNS.values()) and not re.search(r'\d', hl):
        core = re.sub(r'[.!]+$', '', hl)
        findings.append({"rule": "no hook", "quote": hl,
                         "detail": "no number, how-to, question, comparison or guide pattern (heuristic)",
                         "fix": f"How to {core[0].lower() + core[1:]}" if len(core) <= 52 else f"{shorten(core, 45)}: A Practical Guide"})
    if keyword:
        kw = keyword.lower().strip()
        pos = low.find(kw)
        if pos < 0:
            findings.append({"rule": "keyword", "quote": hl, "detail": f"keyword '{keyword}' missing",
                             "fix": f"{keyword.strip().title()}: {hl}" if n + len(kw) + 2 <= MAX_LEN else f"{keyword.strip().title()}: {shorten(hl, MAX_LEN - len(kw) - 2)}"})
        elif pos > n * 0.4:
            rest = (hl[:pos] + hl[pos + len(kw):]).strip(" :-,")
            findings.append({"rule": "keyword position", "quote": hl,
                             "detail": f"keyword starts at char {pos} of {n}, past the first 40%",
                             "fix": f"{keyword.strip().title()}: {rest}"})
    return {"headline": hl, "char_count": n, "word_count": len(words),
            "findings": findings, "verdict": "PASS" if not findings else f"FIX {len(findings)}"}


def load(args):
    if args.headline:
        return [args.headline]
    src = args.headlines or args.input
    if not src:
        return None
    fp = Path(src)
    try:
        text = fp.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: cannot read {fp}: {e.__class__.__name__}", file=sys.stderr)
        sys.exit(2)
    return [l.strip().lstrip("-*# ").strip() for l in text.splitlines() if l.strip()]


def main():
    p = argparse.ArgumentParser(description="Analyze headlines (exit 0 clean, 1 findings, 2 bad input)")
    p.add_argument("input", nargs="?", help="File with one headline per line")
    p.add_argument("--headline", help="Single headline")
    p.add_argument("--headlines", help="File with one headline per line")
    p.add_argument("--keyword", help="Target keyword to check for")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    heads = load(a)
    if not heads:
        print("ERROR: no headlines given or file is empty (use --headline or a file)", file=sys.stderr)
        sys.exit(2)
    results = [analyze(h, a.keyword) for h in heads]
    total = sum(len(r["findings"]) for r in results)
    best = min(results, key=lambda r: (len(r["findings"]), abs(r["char_count"] - 55)))
    out = {"headlines_read": len(results), "findings_total": total,
           "verdict": "PASS" if not total else f"FIX {total} issues",
           "recommended": best["headline"] if len(results) > 1 else None, "headlines": results,
           "next_actions": [f["fix"] for r in results for f in r["findings"]][:3]}
    if fmt == "json":
        print(json.dumps(out, indent=2, ensure_ascii=False))
    else:
        print(f"Read {len(results)} headline(s).")
        for r in results:
            print(f"\n{r['headline']}  [{r['char_count']} chars] {r['verdict']}")
            for f in r["findings"]:
                print(f"  - {f['rule']}: {f['detail']}\n    quote: \"{f['quote']}\"\n    fix:   {f['fix']}")
        if out["recommended"]:
            print(f"\nBest of the set (fewest findings, closest to 55 chars): \"{out['recommended']}\"")
        print(f"\n{out['verdict']}")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
