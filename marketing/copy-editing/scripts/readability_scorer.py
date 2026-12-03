#!/usr/bin/env python3
"""Readability checks for marketing copy.

Reports Flesch Reading Ease and grade level as metrics, then findings that quote the
offending sentence or paragraph with a concrete fix: sentences over 30 words, passive
voice, filler words, weak verbs, paragraphs over 5 sentences, long stretches without
a heading. No composite score: a weighted score cannot be validated, so findings only.

Usage:
    python3 scripts/readability_scorer.py article.md
    python3 scripts/readability_scorer.py article.md --format json
    cat article.md | python3 scripts/readability_scorer.py -

Exit codes: 0 clean, 1 findings, 2 unusable input (missing, binary, under 30 words, not prose).
"""
import argparse
import json
import re
import sys

from copy_common import (InputError, add_format_args, context, count_syllables, load_text, quote,
                         split_sentences, strip_markdown, want_json)

FILLER = ["very", "really", "extremely", "incredibly", "quite", "rather", "somewhat", "just",
          "actually", "basically", "essentially", "literally", "simply", "totally",
          "absolutely", "definitely"]
WEAK = {"utilize": "use", "utilise": "use", "implement": "set up", "leverage": "use",
        "facilitate": "help", "optimize": "improve", "streamline": "simplify",
        "enhance": "improve", "maximize": "increase", "synergize": "work together"}
PASSIVE = re.compile(r"\b(is|are|was|were|been|being|be)\s+(\w+ed|\w+en|built|made|done|run|sent|set|shown|given|written)\b", re.I)
IRREGULAR_NOT_PASSIVE = {"been", "open", "even", "often", "seven", "eleven", "green", "then", "listen", "happen"}

# Thresholds are editorial heuristics (web copy), not published benchmarks, except Flesch bands
# which follow the standard Flesch Reading Ease table (Flesch, 1948).
LONG_SENTENCE = 30
LONG_PARAGRAPH = 5
WORDS_PER_HEADING = 400
FLESCH_FLOOR = 40


def split_long(sentence):
    m = re.search(r",\s+(and|but|so|which|because|while)\s+", sentence)
    if m:
        a, b = sentence[: m.start()], sentence[m.end():]
        return f'{quote(a + ".", 400)} + {quote(b[0].upper() + b[1:], 400)}'
    m = re.search(r";\s+", sentence)
    if m:
        return f'{quote(sentence[: m.start()] + ".", 400)} + {quote(sentence[m.end():][:1].upper() + sentence[m.end():][1:], 400)}'
    return "split at the second clause; one idea per sentence"


def analyze(raw):
    clean = strip_markdown(raw)
    words = clean.split()
    sents = split_sentences(clean)
    findings = []
    wc, sc = len(words), len(sents)
    if sc == 0:
        raise InputError("no sentences found (need punctuation-terminated prose)")
    syls = sum(count_syllables(w) for w in words)
    fre = round(206.835 - 1.015 * (wc / sc) - 84.6 * (syls / wc), 1)
    fkg = round(0.39 * (wc / sc) + 11.8 * (syls / wc) - 15.59, 1)
    avg = round(wc / sc, 1)

    if fre < FLESCH_FLOOR:
        findings.append({"rule": "flesch", "severity": "medium",
                         "quote": f"Flesch Reading Ease {fre}",
                         "threshold": f"below {FLESCH_FLOOR} reads as difficult (Flesch table); web copy usually targets 50+ (heuristic)",
                         "fix": "shorten the longest sentences and swap multi-syllable words for plain ones"})

    for s in sents:
        n = len(s.split())
        if n > LONG_SENTENCE:
            findings.append({"rule": "long_sentence", "severity": "high", "quote": quote(s),
                             "threshold": f"{n} words, limit {LONG_SENTENCE} (heuristic)",
                             "fix": "split: " + split_long(s)})
        for m in PASSIVE.finditer(s):
            if m.group(2).lower() in IRREGULAR_NOT_PASSIVE:
                continue
            findings.append({"rule": "passive_voice", "severity": "medium", "quote": quote(s),
                             "threshold": f'passive construction "{m.group(0)}" (heuristic detector)',
                             "fix": "name the actor and use an active verb, e.g. 'The system generates reports' instead of 'Reports are generated'"})
            break

    for w in FILLER:
        for m in re.finditer(r"\b" + w + r"\b", clean, re.I):
            findings.append({"rule": "filler_word", "severity": "low",
                             "quote": quote(context(clean, m.start(), m.end(), 40), 140),
                             "threshold": f'filler word "{w}"',
                             "fix": f'delete "{w}"; if the sentence loses meaning, replace it with a number or fact'})
    for w, rep in WEAK.items():
        for m in re.finditer(r"\b" + w + r"(s|d)?\b", clean, re.I):
            findings.append({"rule": "weak_verb", "severity": "low",
                             "quote": quote(context(clean, m.start(), m.end(), 40), 140),
                             "threshold": f'weak verb "{m.group(0)}"',
                             "fix": f'replace with "{rep}"'})

    paras = [p.strip() for p in re.split(r"\n\s*\n", clean) if p.strip()]
    for p in paras:
        k = len(split_sentences(p))
        if k > LONG_PARAGRAPH:
            first = split_sentences(p)[0]
            findings.append({"rule": "long_paragraph", "severity": "medium", "quote": quote(first),
                             "threshold": f"{k} sentences, limit {LONG_PARAGRAPH} (web-copy heuristic)",
                             "fix": f"break after sentence {k // 2} into a second paragraph"})

    headings = len(re.findall(r"^#{1,6}\s+", raw, re.M))
    wph = round(wc / max(headings, 1))
    if wc > WORDS_PER_HEADING and wph > WORDS_PER_HEADING:
        findings.append({"rule": "heading_frequency", "severity": "low",
                         "quote": f"{wc} words, {headings} headings",
                         "threshold": f"one heading per {wph} words, limit {WORDS_PER_HEADING} (heuristic)",
                         "fix": f"add a subheading about every {WORDS_PER_HEADING} words"})

    return {"words": wc, "sentences": sc, "paragraphs": len(paras), "headings": headings,
            "flesch_reading_ease": fre, "flesch_kincaid_grade": fkg,
            "avg_sentence_length": avg, "findings": findings}


def main():
    ap = argparse.ArgumentParser(description="Readability findings for marketing copy.")
    ap.add_argument("file", nargs="?", help="text/markdown file, or - for stdin")
    ap.add_argument("--input", help="same as the positional file")
    add_format_args(ap)
    args = ap.parse_args()
    path = args.input or args.file
    try:
        if not path:
            raise InputError("no input: pass a file path or - for stdin")
        raw, label = load_text(path)
        res = analyze(raw)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    res["file"] = label
    n = len(res["findings"])
    res["verdict"] = "PASS" if n == 0 else f"FIX {n} issues"
    if want_json(args):
        print(json.dumps(res, indent=2))
    else:
        print(f"Read {label}: {res['words']} words, {res['sentences']} sentences, "
              f"{res['paragraphs']} paragraphs, {res['headings']} headings")
        print(f"Flesch Reading Ease {res['flesch_reading_ease']} | grade {res['flesch_kincaid_grade']} | "
              f"avg {res['avg_sentence_length']} words/sentence")
        for f in res["findings"]:
            print(f"\n[{f['severity']}] {f['rule']}: {f['quote']}\n  Rule: {f['threshold']}\n  Fix: {f['fix']}")
        print(f"\n{res['verdict']}")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
