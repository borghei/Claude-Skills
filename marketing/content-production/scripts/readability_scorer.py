#!/usr/bin/env python3
"""
Content Readability Scorer

Readability check: Flesch Reading Ease (Flesch 1948), Flesch-Kincaid grade (Kincaid 1975),
long sentences, passive voice, long paragraphs. Exit 0 clean, 1 findings, 2 unusable input.

Usage:
    python3 scripts/readability_scorer.py article.md
    python3 scripts/readability_scorer.py article.md --format json
"""

import argparse
import json
import math
import re
import sys
from pathlib import Path


def strip_markdown(text):
    """Remove markdown formatting for analysis."""
    text = re.sub(r'^#{1,6}\s+.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)
    text = re.sub(r'\*([^*]+)\*', r'\1', text)
    text = re.sub(r'```.*?```', '', text, flags=re.DOTALL)
    text = re.sub(r'`[^`]+`', '', text)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)
    text = re.sub(r'^\s*[\-\*]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\d+\.\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\|.*\|$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^---+$', '', text, flags=re.MULTILINE)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def count_syllables(word):
    """Estimate syllable count."""
    word = word.lower().strip('.,!?;:()[]{}"\'-')
    if len(word) <= 3:
        return 1
    count = 0
    vowels = 'aeiouy'
    prev = False
    for c in word:
        v = c in vowels
        if v and not prev:
            count += 1
        prev = v
    if word.endswith('e') and count > 1:
        count -= 1
    if word.endswith('le') and len(word) > 2 and word[-3] not in vowels:
        count += 1
    return max(count, 1)


def get_sentences(text):
    """Split text into sentences."""
    sentences = re.split(r'(?<=[.!?])\s+(?=[A-Z])', text)
    return [s.strip() for s in sentences if s.strip() and len(s.split()) >= 3]


def get_paragraphs(text):
    """Split text into paragraphs."""
    return [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]


def flesch_reading_ease(words, sentences, syllables):
    """Calculate Flesch Reading Ease score."""
    if words == 0 or sentences == 0:
        return 0
    return round(206.835 - 1.015 * (words / sentences) - 84.6 * (syllables / words), 1)


def flesch_kincaid_grade(words, sentences, syllables):
    """Calculate Flesch-Kincaid Grade Level."""
    if words == 0 or sentences == 0:
        return 0
    return round(0.39 * (words / sentences) + 11.8 * (syllables / words) - 15.59, 1)


def detect_passive_voice(text):
    """Detect passive voice constructions."""
    passive_patterns = [
        r'\b(is|are|was|were|been|being)\s+\w+ed\b',
        r'\b(is|are|was|were|been|being)\s+\w+en\b',
        r'\b(got|get|gets|getting)\s+\w+ed\b',
    ]
    count = 0
    examples = []
    sentences = get_sentences(text)
    for sent in sentences:
        for pattern in passive_patterns:
            if re.search(pattern, sent, re.IGNORECASE):
                count += 1
                if len(examples) < 5:
                    examples.append(sent[:80] + "..." if len(sent) > 80 else sent)
                break
    return count, examples


def analyze_sentence_variety(sentences):
    """Analyze sentence length variety."""
    if not sentences:
        return {}

    lengths = [len(s.split()) for s in sentences]
    avg = sum(lengths) / len(lengths)
    variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
    std_dev = math.sqrt(variance)

    # Classify
    short = sum(1 for l in lengths if l < 10)
    medium = sum(1 for l in lengths if 10 <= l <= 20)
    long_s = sum(1 for l in lengths if l > 20)
    very_long = sum(1 for l in lengths if l > 30)

    return {
        "average_length": round(avg, 1),
        "std_deviation": round(std_dev, 1),
        "shortest": min(lengths),
        "longest": max(lengths),
        "distribution": {
            "short_under_10": short,
            "medium_10_to_20": medium,
            "long_over_20": long_s,
            "very_long_over_30": very_long,
        },
        "variety_rating": "Good" if std_dev > 5 else "Moderate" if std_dev > 3 else "Low (monotonous)",
    }


def split_fix(sent):
    """Propose a split of a long sentence at a conjunction near its middle."""
    words = sent.split()
    mid = len(words) // 2
    best = None
    for i, w in enumerate(words):
        if 4 <= i <= len(words) - 4 and re.fullmatch(r'(and|but|which|so|because|while|although)[,]?', w.lower()):
            if best is None or abs(i - mid) < abs(best - mid):
                best = i
    if best is None:
        for i, w in enumerate(words):
            if 4 <= i <= len(words) - 4 and w.endswith((',', ';')):
                if best is None or abs(i - mid) < abs(best - mid):
                    best = i + 1
        if best is None:
            return "Split into two sentences at the main idea break"
        a, b = words[:best], words[best:]
    else:
        a, b = words[:best], words[best:]
        if re.fullmatch(r'(and|but|so)[,]?', b[0].lower()):
            b = b[1:]
    first = " ".join(a).rstrip(",;") + "."
    second = " ".join(b)
    return f'"{first}" "{second[0].upper() + second[1:]}"'


def main():
    parser = argparse.ArgumentParser(description="Readability check (exit 0 clean, 1 findings, 2 bad input)")
    parser.add_argument("file", help="Content file to analyze")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    fp = Path(args.file)
    try:
        raw_text = fp.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"ERROR: cannot read {fp}: {e.__class__.__name__}", file=sys.stderr)
        sys.exit(2)
    text = strip_markdown(raw_text)
    words_list = re.findall(r"[A-Za-z][A-Za-z'\-]*", text)
    word_count = len(words_list)
    sentences = get_sentences(text)
    sentence_count = len(sentences)
    if word_count < 50 or sentence_count < 3:
        print(f"ERROR: {fp} has {word_count} words and {sentence_count} sentences; need at least 50 words and 3 sentences", file=sys.stderr)
        sys.exit(2)
    syllable_count = sum(count_syllables(w) for w in words_list)
    paragraphs = get_paragraphs(text)
    fre = flesch_reading_ease(word_count, sentence_count, syllable_count)
    fkg = flesch_kincaid_grade(word_count, sentence_count, syllable_count)
    variety = analyze_sentence_variety(sentences)
    avg_len = variety["average_length"]
    passive_count, passive_examples = detect_passive_voice(text)
    passive_rate = round(passive_count / sentence_count * 100, 1)
    para_counts = [(p, len(get_sentences(p))) for p in paragraphs]
    long_paras = [(p, c) for p, c in para_counts if c > 4]

    findings = []
    if fre < 50:
        findings.append({"rule": "Flesch Reading Ease", "quote": f"score {fre}",
                         "detail": "below 50 (Flesch 1948 scale: 50-60 fairly difficult; web target 60-70 is a heuristic)",
                         "fix": "Replace long words and cut sentences over 20 words; see the long sentences listed"})
    for s in sentences:
        n = len(s.split())
        if n > 30:
            findings.append({"rule": "long sentence", "quote": s[:160], "detail": f"{n} words, over 30 (heuristic)", "fix": split_fix(s)})
    if passive_rate > 15:
        for ex in passive_examples:
            findings.append({"rule": "passive voice", "quote": ex, "detail": f"{passive_rate}% of sentences are passive, over 15% (heuristic)",
                             "fix": "Put the doer first: rewrite so the subject performs the verb"})
    for p, c in long_paras:
        findings.append({"rule": "long paragraph", "quote": p[:120], "detail": f"{c} sentences, over 4 (heuristic)",
                         "fix": f"Break after sentence {c // 2} into two paragraphs"})
    if len(sentences) >= 8 and variety["std_deviation"] < 3:
        findings.append({"rule": "sentence variety", "quote": f"std dev {variety['std_deviation']} words",
                         "detail": "sentence lengths nearly identical (heuristic: std dev under 3)",
                         "fix": "Turn one in three sentences into a short one under 8 words"})
    level = ("Easy" if fre >= 80 else "Standard" if fre >= 60 else "Fairly difficult" if fre >= 50
             else "Difficult" if fre >= 30 else "Very difficult")
    result = {
        "file": str(fp), "words_read": word_count, "sentences_read": sentence_count,
        "paragraphs_read": len(paragraphs),
        "flesch_reading_ease": fre, "flesch_kincaid_grade": fkg, "reading_level": level,
        "sentence_variety": variety,
        "passive_voice": {"count": passive_count, "rate_percent": passive_rate, "examples": passive_examples},
        "long_paragraphs": len(long_paras),
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
        "next_actions": [f["fix"] for f in findings][:3],
    }
    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print(f"Read {word_count} words, {sentence_count} sentences, {len(paragraphs)} paragraphs from {fp}")
        print(f"Flesch Reading Ease {fre} ({level}), Flesch-Kincaid grade {fkg}")
        print(f"Avg sentence {avg_len} words (std dev {variety['std_deviation']}), passive {passive_count} ({passive_rate}%)")
        for f in findings:
            print(f"\n- {f['rule']}: {f['detail']}\n  quote: \"{f['quote']}\"\n  fix:   {f['fix']}")
        print(f"\n{result['verdict']}")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
