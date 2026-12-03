#!/usr/bin/env python3
"""
Headline Analyzer

Checks headlines against a short list of concrete rules and, for every
finding, quotes the offending text and proposes a fix. No score or grade is
reported: a pass/fail checklist cannot rank headlines honestly, so the
verdict is the list of findings.

Rules (all internal heuristics unless a source is named):
  - length: titles longer than about 60 characters are commonly truncated in
    search results (display is pixel-based, so 60 is an approximation)
  - word count 5-14
  - weak filler words
  - no specific hook (no number, no "how to"/"why"/question form, no power word)
  - starts lowercase
  - target keyword missing or not in the first 40% (only with --keyword)

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 headline_analyzer.py --headline "How to Cut Cloud Costs by 30% in 90 Days"
    python3 headline_analyzer.py --headlines headlines.txt --keyword "cloud costs"
    python3 headline_analyzer.py headlines.txt --format json
"""

import argparse
import json
import re
import sys
from pathlib import Path

POWER_WORDS = {
    "urgency": ["now", "today", "immediately", "fast", "quick", "instant"],
    "exclusivity": ["secret", "insider", "exclusive", "hidden", "little-known"],
    "value": ["free", "save", "proven", "guaranteed", "essential", "ultimate", "complete"],
    "curiosity": ["surprising", "unexpected", "strange", "weird", "shocking"],
    "authority": ["expert", "research", "study", "data", "official", "definitive"],
    "emotion": ["brilliant", "devastating", "powerful"],
}

WEAK_WORDS = {
    "things": "name the actual things (e.g. 'tools', 'mistakes', 'steps')",
    "stuff": "name the actual subject",
    "nice": "state the concrete benefit",
    "good": "state how good: a number or an outcome",
    "bad": "state what goes wrong",
    "great": "state the concrete benefit",
    "awesome": "state the concrete benefit",
    "cool": "state the concrete benefit",
    "interesting": "say what the reader learns",
    "important": "say what is at stake",
    "very": "delete it or use a stronger word",
    "really": "delete it",
    "basically": "delete it",
}

FORMULAS = {
    "number": r"\d",
    "how_to": r"^how\s+to\b",
    "question": r"\?\s*$",
    "why": r"^why\b",
    "what": r"^what\b",
    "versus": r"\bvs\.?\b|\bversus\b",
}


def tokens(text):
    return re.findall(r"[a-z0-9][a-z0-9'\-]*", text.lower())


def analyze_headline(headline, keyword=None):
    hl = headline.strip()
    low = hl.lower()
    toks = tokens(hl)
    findings = []

    def add(rule, quote, threshold, fix):
        findings.append({"rule": rule, "quote": quote, "threshold": threshold, "fix": fix})

    n = len(hl)
    if n > 60:
        add("length", hl, "<= 60 chars (heuristic: longer titles are commonly truncated in search results)",
            f"Cut {n - 60} characters; drop the last clause: \"{hl[:57].rsplit(' ', 1)[0]}\"")
    elif n < 25:
        add("length", hl, ">= 25 chars (heuristic: too short to carry a promise)",
            "Add the audience or the outcome, e.g. \"<headline> for <audience>\" or \"<headline>: <result>\"")

    wc = len(toks)
    if wc < 5 or wc > 14:
        add("word_count", f"{wc} words", "5-14 words (heuristic)",
            "Expand to state who it is for and what they get" if wc < 5 else "Trim to the single main promise")

    for w in toks:
        if w in WEAK_WORDS:
            add("weak_word", w, "no filler words", f"Replace \"{w}\": {WEAK_WORDS[w]}")

    has_formula = [k for k, p in FORMULAS.items() if re.search(p, low)]
    power = sorted({w for cat in POWER_WORDS.values() for w in cat if w in toks})
    if not has_formula and not power:
        add("no_hook", hl, "a number, how-to/why/question form, comparison or one power word",
            f"Add a specific number or outcome, e.g. \"7 {hl}\" or \"{hl} in 30 days\"")

    if hl and hl[0].islower():
        add("capitalization", hl[:12], "starts with a capital letter", f"\"{hl[0].upper() + hl[1:]}\"")

    if keyword:
        kw = keyword.strip().lower()
        pos = low.find(kw)
        if pos < 0:
            add("keyword_missing", keyword, "target keyword appears in the headline",
                f"Work \"{keyword}\" into the first half: \"{keyword.title()}: {hl}\"")
        elif pos > n * 0.4:
            add("keyword_late", keyword, "keyword starts within the first 40% of the headline (heuristic)",
                f"Move \"{keyword}\" to the front: \"{keyword.title()}: {hl}\"")

    return {"headline": hl, "chars": n, "words": wc, "hooks": has_formula + power, "findings": findings}


def read_headlines(args):
    if args.headline is not None:
        return [args.headline] if args.headline.strip() else []
    path = args.headlines or args.input
    if not path:
        return None
    fp = Path(path)
    if not fp.is_file():
        raise ValueError(f"cannot read {path}")
    try:
        text = fp.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as e:
        raise ValueError(f"cannot read {path} as text ({e.__class__.__name__})")
    return [l.strip() for l in text.splitlines() if l.strip()]


def main():
    p = argparse.ArgumentParser(description="Check headlines for length, filler, hook and keyword placement")
    p.add_argument("input", nargs="?", help="file with headlines, one per line")
    p.add_argument("--headline", help="single headline")
    p.add_argument("--headlines", help="file with headlines, one per line")
    p.add_argument("--keyword", help="target keyword for placement check")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format

    try:
        headlines = read_headlines(args)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if headlines is None:
        print("ERROR: give a headline file or --headline", file=sys.stderr)
        return 2
    if not headlines:
        print("ERROR: no headlines found (empty input)", file=sys.stderr)
        return 2
    if not any(re.search(r"[A-Za-z]{2}", h) for h in headlines):
        print("ERROR: input contains no words", file=sys.stderr)
        return 2

    results = [analyze_headline(h, args.keyword) for h in headlines]
    total = sum(len(r["findings"]) for r in results)
    flagged = sum(1 for r in results if r["findings"])
    verdict = "PASS" if total == 0 else f"FIX {total} issue{'s' if total != 1 else ''} in {flagged} of {len(results)} headlines"

    if fmt == "json":
        print(json.dumps({"verdict": verdict, "read": {"headlines": len(results)},
                          "headlines": results, "total_findings": total}, indent=2))
    else:
        print(f"Read {len(results)} headline(s).")
        for r in results:
            print(f"\n{r['headline']}  ({r['chars']} chars, {r['words']} words)")
            if not r["findings"]:
                print("  ok")
            for f in r["findings"]:
                print(f"  [{f['rule']}] \"{f['quote']}\" - needs: {f['threshold']}")
                print(f"      fix: {f['fix']}")
        print(f"\n{verdict}")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
