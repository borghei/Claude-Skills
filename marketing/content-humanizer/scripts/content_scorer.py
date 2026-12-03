#!/usr/bin/env python3
"""
Content Humanization Scorer

Comprehensive scoring combining AI pattern detection, readability,
specificity, and voice consistency into a single humanization score.
Identifies the highest-impact fixes for making content sound human.

Usage:
    python3 scripts/content_scorer.py article.md
    python3 scripts/content_scorer.py article.md --format json
    python3 scripts/content_scorer.py article.md --verbose     # adds per-pattern counts

The overall score is an internal heuristic: AI patterns 35%, specificity 25%, rhythm 25%, voice
consistency 15%, averaged over the dimensions that could be measured. A dimension below 60 is a
finding. Rhythm needs 5+ sentences and voice consistency needs 400+ words; below that they are
reported as not measured, never given a default score.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, binary, under 50 words,
or not English prose).
"""

import argparse
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from text_input import (  # noqa: E402
    InputError, emit, load_text, parsed_counts, quote, rank_actions, sentence_at, sentence_spans, verdict,
)

WEIGHTS = {"ai_patterns": 0.35, "specificity": 0.25, "rhythm": 0.25, "voice_consistency": 0.15}
FINDING_BELOW = 60
VOICE_MIN_WORDS = 400


AI_FILLERS = [
    'delve', 'landscape', 'crucial', 'vital', 'pivotal', 'leverage', 'robust',
    'comprehensive', 'holistic', 'foster', 'facilitate', 'utilize', 'furthermore',
    'moreover', 'navigate', 'embark', 'streamline', 'cutting-edge', 'game-changer',
    'paradigm', 'synergy', 'ecosystem', 'empower', 'transformative', 'seamless',
    'tapestry', 'multifaceted', 'underscore',
]

HEDGING = [
    r"it'?s important to note", r"it'?s worth mentioning", r"one might argue",
    r"it goes without saying", r"needless to say", r"it should be noted",
]

VAGUE = [
    r'\bmany companies\b', r'\bstudies show\b', r'\bexperts say\b',
    r'\bleading brands\b', r'\bsignificantly improved?\b', r'\ba growing number\b',
]


def score_ai_patterns(text):
    """Score AI pattern density."""
    wc = len(text.split())
    filler_count = sum(len(re.findall(r'\b' + w + r'\b', text, re.IGNORECASE)) for w in AI_FILLERS)
    hedging_count = sum(len(re.findall(p, text, re.IGNORECASE)) for p in HEDGING)
    vague_count = sum(len(re.findall(p, text, re.IGNORECASE)) for p in VAGUE)

    total = filler_count + hedging_count + vague_count
    per_500 = round(total / max(wc, 1) * 500, 1)

    # Score (fewer patterns = higher score)
    if per_500 < 1:
        score = 100
    elif per_500 < 3:
        score = 80
    elif per_500 < 5:
        score = 60
    elif per_500 < 8:
        score = 40
    else:
        score = 20

    return {
        "score": score,
        "filler_count": filler_count,
        "hedging_count": hedging_count,
        "vague_count": vague_count,
        "total_tells": total,
        "per_500_words": per_500,
    }


def score_specificity(text):
    """Score content specificity."""
    # Count specific data points
    numbers = len(re.findall(r'\b\d+\.?\d*%|\$\d+|\d{1,3}(?:,\d{3})+', text))
    named_sources = len(re.findall(r'according to [A-Z]|per [A-Z]|\(\d{4}\)', text, re.IGNORECASE))
    named_entities = len(re.findall(r'\b[A-Z][a-z]+\s+[A-Z][a-z]+\b', text))

    # Count vague claims
    vague = sum(len(re.findall(p, text, re.IGNORECASE)) for p in VAGUE)

    specificity = numbers + named_sources
    score = min((specificity * 10) + max(0, (100 - vague * 20)), 100)

    return {
        "score": score,
        "specific_numbers": numbers,
        "named_sources": named_sources,
        "vague_claims": vague,
    }


def score_rhythm(text):
    """Score sentence rhythm variety."""
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip() and len(s.split()) >= 3]
    if len(sentences) < 5:
        return {"score": None, "detail": f"not measured: {len(sentences)} sentences, need 5"}

    lengths = [len(s.split()) for s in sentences]
    avg = sum(lengths) / len(lengths)
    std = math.sqrt(sum((l - avg) ** 2 for l in lengths) / len(lengths))

    questions = sum(1 for s in sentences if '?' in s)
    short = sum(1 for l in lengths if l < 8)

    score = min(std * 10 + questions * 5 + short * 3, 100)

    return {
        "score": round(score),
        "std_deviation": round(std, 1),
        "questions": questions,
        "short_sentences": short,
    }


def score_voice_consistency(text):
    """Score voice consistency throughout the piece."""
    # Split into quarters and check for consistency
    words = text.split()
    if len(words) < VOICE_MIN_WORDS:
        return {"score": None, "detail": f"not measured: {len(words)} words, need {VOICE_MIN_WORDS}"}

    quarter = len(words) // 4
    quarters = [
        " ".join(words[:quarter]),
        " ".join(words[quarter:quarter*2]),
        " ".join(words[quarter*2:quarter*3]),
        " ".join(words[quarter*3:]),
    ]

    # Check contraction consistency
    contraction_rates = []
    for q in quarters:
        contractions = len(re.findall(r"\b\w+'(t|s|re|ve|ll|d|m)\b", q))
        wc = len(q.split())
        rate = contractions / max(wc, 1) * 100
        contraction_rates.append(rate)

    # Check "you" usage consistency
    you_rates = []
    for q in quarters:
        you_count = len(re.findall(r'\byou\b', q, re.IGNORECASE))
        wc = len(q.split())
        you_rates.append(you_count / max(wc, 1) * 100)

    # Score based on consistency (low variance = consistent)
    if contraction_rates:
        c_var = max(contraction_rates) - min(contraction_rates)
    else:
        c_var = 0
    if you_rates:
        y_var = max(you_rates) - min(you_rates)
    else:
        y_var = 0

    score = 100 - min(c_var * 10 + y_var * 10, 60)

    return {
        "score": round(max(score, 20)),
        "contraction_variance": round(c_var, 2),
        "you_usage_variance": round(y_var, 2),
        "contraction_rates": [round(r, 2) for r in contraction_rates],
        "you_rates": [round(r, 2) for r in you_rates],
        "quarters": quarters,
    }


def first_sentence_matching(text, patterns):
    hits = [m for m in (re.search(p, text, re.IGNORECASE) for p in patterns) if m]
    if not hits:
        return None, ""
    m = min(hits, key=lambda x: x.start())
    return m.group(), sentence_at(text, m.start())


def build_findings(path, text, ai, spec, rhythm, voice):
    findings = []
    if ai["score"] < FINDING_BELOW:
        counts = {}
        for w in AI_FILLERS:
            n = len(re.findall(r'\b' + w + r'\b', text, re.IGNORECASE))
            if n:
                counts[w] = n
        top = ", ".join(f"{w} x{n}" for w, n in sorted(counts.items(), key=lambda kv: -kv[1])[:6])
        word, sent = first_sentence_matching(text, [r'\b' + w + r'\b' for w in AI_FILLERS] + HEDGING)
        findings.append({
            "rule": "ai_patterns", "severity": "Critical", "value": f"{ai['per_500_words']} per 500 words",
            "threshold": f"score >= {FINDING_BELOW} (under 5 tells per 500 words)", "quote": quote(sent),
            "message": f"{ai['total_tells']} AI tells ({ai['filler_count']} filler words, {ai['hedging_count']} hedges, "
                       f"{ai['vague_count']} vague claims): {ai['per_500_words']} per 500 words, score {ai['score']}.",
            "fix": f"Replace the filler words ({top or 'none'}) and delete the hedges; for a rewrite of each sentence run "
                   f"python3 scripts/ai_pattern_detector.py {path}",
        })
    if spec["score"] < FINDING_BELOW:
        claim, sent = first_sentence_matching(text, VAGUE)
        findings.append({
            "rule": "specificity", "severity": "Critical", "value": f"{spec['vague_claims']} vague claims",
            "threshold": f"score >= {FINDING_BELOW}", "quote": quote(sent),
            "message": f"{spec['vague_claims']} unattributed claims and {spec['specific_numbers']} specific numbers; "
                       f"score {spec['score']}.",
            "fix": f"Replace '{claim}' with the named source, year and figure, or cut it; do the same for the other "
                   f"{max(spec['vague_claims'] - 1, 0)} vague claim(s).",
        })
    if rhythm.get("score") is not None and rhythm["score"] < FINDING_BELOW:
        sents = [x["text"] for x in sentence_spans(text) if len(x["text"].split()) >= 3]
        longest = max(sents, key=lambda x: len(x.split()))
        findings.append({
            "rule": "rhythm", "severity": "Medium", "value": f"std dev {rhythm['std_deviation']}",
            "threshold": f"score >= {FINDING_BELOW}", "quote": quote(longest),
            "message": f"Sentence length std dev {rhythm['std_deviation']}, {rhythm['questions']} questions, "
                       f"{rhythm['short_sentences']} sentences under 8 words; score {rhythm['score']}.",
            "fix": f"Split this {len(longest.split())}-word sentence in two and add one sentence under 8 words after it: "
                   f"\"{quote(longest, 100)}\"",
        })
    if voice.get("score") is not None and voice["score"] < FINDING_BELOW:
        rates = voice["contraction_rates"]
        avg = sum(rates) / len(rates)
        q = max(range(4), key=lambda k: abs(rates[k] - avg))
        sample = (sentence_spans(voice["quarters"][q]) or [{"text": voice["quarters"][q][:120]}])[0]["text"]
        direction = "fewer" if rates[q] < avg else "more"
        findings.append({
            "rule": "voice_consistency", "severity": "Medium",
            "value": f"contraction rate {rates[q]}% in quarter {q + 1} vs {avg:.2f}% average",
            "threshold": f"score >= {FINDING_BELOW}", "quote": quote(sample),
            "message": f"Quarter {q + 1} of the piece uses {direction} contractions ({rates[q]}% of words) than the "
                       f"average ({avg:.2f}%); score {voice['score']}.",
            "fix": f"Edit quarter {q + 1} to match the rest: "
                   + ("use contractions (it is -> it's, do not -> don't)." if direction == "fewer"
                      else "write out contractions (it's -> it is) or loosen the other quarters."),
        })
    return findings


def main():
    parser = argparse.ArgumentParser(
        description="Score content humanization across AI patterns, specificity, rhythm and voice consistency.",
        epilog="Exit codes: 0 no findings, 1 findings, 2 unusable input.")
    parser.add_argument("file", help="Content file (markdown or plain text)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--verbose", action="store_true", help="add per-pattern counts to the text output")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    try:
        text = load_text(args.file)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    ai = score_ai_patterns(text)
    spec = score_specificity(text)
    rhythm = score_rhythm(text)
    voice = score_voice_consistency(text)
    dims = {"ai_patterns": ai["score"], "specificity": spec["score"],
            "rhythm": rhythm.get("score"), "voice_consistency": voice.get("score")}
    measured = {k: v for k, v in dims.items() if v is not None}
    total_w = sum(WEIGHTS[k] for k in measured)
    overall = round(sum(v * WEIGHTS[k] for k, v in measured.items()) / total_w)

    if ai["per_500_words"] >= 8:
        action = "Full rewrite"
    elif ai["per_500_words"] >= 3:
        action = "Significant editing"
    else:
        action = "Minor polish"

    findings = build_findings(args.file, text, ai, spec, rhythm, voice)
    not_measured = [f"{k} ({d['detail'].split(': ', 1)[1]})" for k, d in (("rhythm", rhythm), ("voice_consistency", voice))
                    if d.get("score") is None]
    report = {
        "verdict": verdict(findings),
        "parsed": {**parsed_counts(args.file, text), "skipped": "; ".join(not_measured)},
        "word_count": len(text.split()),
        "overall_score": overall,
        "score_note": "internal heuristic; weights " + ", ".join(f"{k} {int(w * 100)}%" for k, w in WEIGHTS.items())
                      + "; averaged over measured dimensions",
        "recommended_action": action,
        "ai_patterns": ai,
        "specificity": spec,
        "rhythm": rhythm,
        "voice_consistency": {k: v for k, v in voice.items() if k != "quarters"},
        "findings": findings,
        "next_actions": rank_actions(findings),
    }

    def show(v):
        return "not measured" if v is None else f"{v}/100"
    summary = [
        f"Overall: {overall}/100 (internal heuristic, over {len(measured)} of 4 dimensions) -> {action}",
        f"AI patterns:       {show(ai['score'])} ({ai['total_tells']} tells, {ai['per_500_words']} per 500 words)",
        f"Specificity:       {show(spec['score'])} ({spec['specific_numbers']} data points, {spec['vague_claims']} vague claims)",
        f"Rhythm:            {show(rhythm.get('score'))} (std dev {rhythm.get('std_deviation', 'n/a')})",
        f"Voice consistency: {show(voice.get('score'))}",
        f"A dimension below {FINDING_BELOW} is a finding.",
    ]
    if args.verbose:
        summary += [
            f"Filler words: {ai['filler_count']} | Hedging phrases: {ai['hedging_count']} | Vague claims: {ai['vague_count']}",
            f"Named sources: {spec['named_sources']} | Specific numbers: {spec['specific_numbers']}",
        ]
        if voice.get("score") is not None:
            summary.append(f"Contraction rate by quarter: {voice['contraction_rates']} | 'you' rate by quarter: {voice['you_rates']}")
    return emit(report, fmt, "HUMANIZATION SCORE", summary)


if __name__ == "__main__":
    sys.exit(main())
