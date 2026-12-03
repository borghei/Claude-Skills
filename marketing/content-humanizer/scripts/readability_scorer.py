#!/usr/bin/env python3
"""
Readability Scorer for Content Humanizer

Scores content readability focusing on metrics relevant to humanization:
sentence variety, paragraph structure diversity, passive voice rate,
and overall reading ease. Identifies areas where AI patterns reduce
readability and human feel.

Usage:
    python3 scripts/readability_scorer.py article.md
    python3 scripts/readability_scorer.py article.md --format json
    python3 scripts/readability_scorer.py article.md --verbose     # adds a per-sentence breakdown

Thresholds (internal heuristics of this skill): Flesch Reading Ease below 45, sentence-length
standard deviation below 4 words, passive voice above 15% of sentences, fewer than 3 paragraph types.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, binary, under 50 words,
fewer than 5 sentences, or not English prose).
"""

import argparse
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from text_input import (  # noqa: E402
    InputError, emit, load_text, parsed_counts, quote, rank_actions, strip_markdown, verdict,
)

FLESCH_MIN = 45
STD_MIN = 4
PASSIVE_MAX = 15
PARA_TYPES_MIN = 3
PASSIVE_RE = re.compile(r'\b(is|are|was|were|been|being)\s+(\w+(?:ed|en))\b(?:\s+by\s+(.+?))?(?=[.!?,;]|$)', re.IGNORECASE)


def count_syllables(word):
    """Estimate syllable count."""
    word = word.lower().strip('.,!?;:()[]{}"\'-')
    if len(word) <= 3:
        return 1
    count = 0
    prev = False
    for c in word:
        v = c in 'aeiouy'
        if v and not prev:
            count += 1
        prev = v
    if word.endswith('e') and count > 1:
        count -= 1
    return max(count, 1)


def get_sentences(text):
    """Split into sentences."""
    parts = re.split(r'(?<=[.!?])\s+|\n+', text)  # a line break also ends a sentence (headings, list items)
    return [s.strip() for s in parts if s.strip() and len(s.split()) >= 3]


def flesch_ease(text):
    """Calculate Flesch Reading Ease."""
    words = text.split()
    wc = len(words)
    sc = len(get_sentences(text))
    if wc == 0 or sc == 0:
        return 0
    syl = sum(count_syllables(w) for w in words)
    return round(206.835 - 1.015 * (wc / sc) - 84.6 * (syl / wc), 1)


def analyze_variety(text):
    """Analyze sentence and paragraph variety."""
    sentences = get_sentences(text)
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]

    # Sentence length variety
    if len(sentences) >= 5:
        lengths = [len(s.split()) for s in sentences]
        avg = sum(lengths) / len(lengths)
        std = math.sqrt(sum((l - avg) ** 2 for l in lengths) / len(lengths))

        # Sentence type variety
        questions = sum(1 for s in sentences if s.strip().endswith('?'))
        fragments = sum(1 for s in sentences if len(s.split()) < 6)
        long_sents = sum(1 for s in sentences if len(s.split()) > 25)
    else:
        avg, std = 0, 0
        questions, fragments, long_sents = 0, 0, 0

    # Paragraph structure variety
    para_types = set()
    for p in paragraphs:
        sents = len(get_sentences(p))
        if sents == 1:
            para_types.add("single_sentence")
        elif sents <= 3:
            para_types.add("short")
        elif sents <= 5:
            para_types.add("medium")
        else:
            para_types.add("long")

        if '?' in p.split('.')[0] if p.split('.') else False:
            para_types.add("question_lead")
        if re.search(r'^\s*[-*]', p, re.MULTILINE):
            para_types.add("list")

    return {
        "sentence_count": len(sentences),
        "avg_sentence_length": round(avg, 1),
        "sentence_std_dev": round(std, 1),
        "questions": questions,
        "fragments": fragments,
        "long_sentences": long_sents,
        "paragraph_count": len(paragraphs),
        "paragraph_types": sorted(para_types),
        "paragraph_variety_score": min(len(para_types) * 20, 100),
    }


def detect_passive(text):
    """Detect passive voice."""
    sentences = get_sentences(text)
    hits = [s for s in sentences if PASSIVE_RE.search(s)]
    rate = round(len(hits) / max(len(sentences), 1) * 100, 1)
    return {"count": len(hits), "rate": rate, "total_sentences": len(sentences), "sentences": hits}


def score_humanness(flesch, variety, passive):
    """Calculate humanness-adjusted readability score."""
    score = 0

    # Flesch (target 60-70, 25 points)
    if 55 <= flesch <= 75:
        score += 25
    elif 45 <= flesch <= 80:
        score += 15
    else:
        score += 5

    # Sentence variety (25 points)
    std = variety.get("sentence_std_dev", 0)
    if std >= 6:
        score += 25
    elif std >= 4:
        score += 15
    else:
        score += 5

    # Paragraph variety (25 points)
    score += variety.get("paragraph_variety_score", 0) * 0.25

    # Passive voice (25 points, lower is better)
    rate = passive.get("rate", 0)
    if rate < 10:
        score += 25
    elif rate < 20:
        score += 15
    else:
        score += 5

    return round(min(score, 100), 1)


def active_rewrite(sentence):
    """'X was approved by the board.' -> 'The board approved X.' when the actor is named; else None."""
    m = PASSIVE_RE.search(sentence)
    if not m or not m.group(3):
        return None
    subject = sentence[:m.start()].strip()
    actor = m.group(3).strip()
    if not subject or len(actor.split()) > 6:
        return None
    subject = subject[:1].lower() + subject[1:] if not subject.split()[0].isupper() else subject
    return f"{actor[:1].upper() + actor[1:]} {m.group(2)} {subject}."


def build_findings(clean, flesch, variety, passive):
    findings = []
    sentences = get_sentences(clean)
    by_len = sorted(sentences, key=lambda x: len(x.split()), reverse=True)
    if flesch < FLESCH_MIN:
        longest = by_len[0]
        findings.append({
            "rule": "hard_to_read", "severity": "Critical", "value": flesch, "threshold": f"Flesch >= {FLESCH_MIN}",
            "quote": quote(longest),
            "message": f"Flesch Reading Ease {flesch} is below {FLESCH_MIN}: long sentences and long words.",
            "fix": f"Split the longest sentence ({len(longest.split())} words) at its first comma or 'and', and swap "
                   f"three-syllable words for short ones (use, help, show).",
        })
    if variety["sentence_std_dev"] < STD_MIN:
        avg = variety["avg_sentence_length"]
        similar = sorted(sentences, key=lambda x: abs(len(x.split()) - avg))[:2]
        extra = "" if variety["questions"] or variety["fragments"] else \
            " There are no questions and no sentences under 6 words, so one of each will widen the spread."
        findings.append({
            "rule": "flat_rhythm", "severity": "Medium", "value": variety["sentence_std_dev"],
            "threshold": f"std dev >= {STD_MIN} words", "quote": quote(similar[0]),
            "message": f"Sentence lengths barely vary: std dev {variety['sentence_std_dev']} words around "
                       f"{avg} (threshold {STD_MIN}).",
            "fix": f"Cut \"{quote(similar[0], 80)}\" to under 6 words, and join \"{quote(similar[-1], 60)}\" "
                   f"to the sentence after it.{extra}",
        })
    if passive["rate"] > PASSIVE_MAX:
        for sent in passive["sentences"][:3]:
            rw = active_rewrite(sent)
            findings.append({
                "rule": "passive_voice", "severity": "Medium", "value": f"{passive['rate']}%",
                "threshold": f"<= {PASSIVE_MAX}% of sentences", "quote": quote(sent),
                "message": f"Passive voice in {passive['count']} of {passive['total_sentences']} sentences "
                           f"({passive['rate']}%, threshold {PASSIVE_MAX}%).",
                "fix": f"Rewrite actively: \"{rw}\"" if rw else
                       "Name who did it and put them first (\"<Who> <did> <what>.\").",
            })
    if len(variety["paragraph_types"]) < PARA_TYPES_MIN:
        paras = [p.strip() for p in re.split(r'\n\s*\n', clean) if p.strip()]
        longest_p = max(paras, key=lambda p: len(get_sentences(p)))
        first = (get_sentences(longest_p) or [longest_p])[0]
        findings.append({
            "rule": "uniform_paragraphs", "severity": "Medium", "value": ", ".join(variety["paragraph_types"]),
            "threshold": f">= {PARA_TYPES_MIN} paragraph types", "quote": quote(first),
            "message": f"Only {len(variety['paragraph_types'])} paragraph type(s): "
                       f"{', '.join(variety['paragraph_types']) or 'none'} (threshold {PARA_TYPES_MIN}).",
            "fix": f"Pull \"{quote(first, 80)}\" out as a one-sentence paragraph, and turn the rest of that "
                   f"paragraph into a bulleted list.",
        })
    return findings


def main():
    parser = argparse.ArgumentParser(
        description="Score readability for humanization: reading ease, rhythm, passive voice, paragraph variety.",
        epilog="Exit codes: 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("file", help="Content file (markdown or plain text)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--verbose", action="store_true",
                        help="add a per-sentence breakdown (length, passive, long, question, fragment)")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    try:
        text = load_text(args.file)
        clean = strip_markdown(text)
        if len(get_sentences(clean)) < 5:
            raise InputError(f"{args.file} has {len(get_sentences(clean))} sentences of 3+ words; need at least 5")
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    flesch = flesch_ease(clean)
    variety = analyze_variety(clean)
    passive = detect_passive(clean)
    score = score_humanness(flesch, variety, passive)
    findings = build_findings(clean, flesch, variety, passive)

    report = {
        "verdict": verdict(findings),
        "parsed": {**parsed_counts(args.file, text), "sentences": len(get_sentences(clean))},
        "word_count": len(clean.split()),
        "readability_score": score,
        "score_note": "internal heuristic, 0-100: 25 points each for reading ease, sentence variety, "
                      "paragraph variety and passive voice",
        "flesch_reading_ease": flesch,
        "variety": variety,
        "passive_voice": {k: v for k, v in passive.items() if k != "sentences"},
        "findings": findings,
        "next_actions": rank_actions(findings),
    }
    detail = []
    if args.verbose:
        rows = []
        for n, sent in enumerate(get_sentences(clean), 1):
            wc = len(sent.split())
            flags = [f for f, on in (("passive", sent in passive["sentences"]), ("long", wc > 25),
                                     ("question", sent.endswith("?")), ("fragment", wc < 6)) if on]
            rows.append({"n": n, "words": wc, "flags": flags, "sentence": quote(sent, 70)})
        report["sentences"] = rows
        detail = ["", "| # | Words | Flags | Sentence |", "|---:|---:|---|---|"]
        detail += [f"| {r['n']} | {r['words']} | {', '.join(r['flags']) or '-'} | {r['sentence']} |" for r in rows]
    summary = [
        f"Readability score: {score}/100 (internal heuristic)",
        f"Flesch Reading Ease: {flesch} (finding below {FLESCH_MIN})",
        f"Sentence variety: std dev {variety['sentence_std_dev']} words over {variety['sentence_count']} sentences "
        f"(finding below {STD_MIN}); questions {variety['questions']}, fragments {variety['fragments']}, "
        f"long {variety['long_sentences']}",
        f"Paragraph types: {', '.join(variety['paragraph_types'])} (finding below {PARA_TYPES_MIN})",
        f"Passive voice: {passive['rate']}% ({passive['count']}/{passive['total_sentences']}) (finding above {PASSIVE_MAX}%)",
    ]
    return emit(report, fmt, "READABILITY FOR HUMANIZATION", summary, detail)


if __name__ == "__main__":
    sys.exit(main())
