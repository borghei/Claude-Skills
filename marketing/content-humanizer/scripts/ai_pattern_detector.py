#!/usr/bin/env python3
"""
AI Pattern Detector

Detects AI-generated content patterns including filler words, hedging
chains, structural uniformity, specificity vacuum, em-dash overuse,
false certainty, and generic conclusions. Produces a severity-scored
audit report.

Every finding quotes the sentence it found, names the rule and threshold, and gives a rewrite.

Usage:
    python3 scripts/ai_pattern_detector.py article.md
    python3 scripts/ai_pattern_detector.py article.md --format json
    python3 scripts/ai_pattern_detector.py article.md --verbose      # every finding, not just the first 15

Thresholds are this skill's internal heuristics (see SKILL.md, AI Pattern Detection Catalog).

Exit codes: 0 no AI tells found, 1 tells found, 2 unusable input (missing, empty, binary,
under 50 words, or not English prose).
"""

import argparse
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from text_input import (  # noqa: E402
    InputError, emit, load_text, match_case, parsed_counts, quote, rank_actions, sentence_at,
    sentence_spans, verdict,
)


# Tier 1 — Instant tells (Critical)
TIER1_FILLERS = [
    'delve', 'landscape', 'crucial', 'vital', 'pivotal', 'leverage', 'robust',
    'comprehensive', 'holistic', 'foster', 'facilitate', 'utilize', 'furthermore',
    'moreover', 'navigate', 'embark', 'tapestry', 'multifaceted', 'underscore',
]

# Tier 2 — Suspicious in clusters (Medium)
TIER2_FILLERS = [
    'streamline', 'optimize', 'innovative', 'cutting-edge', 'game-changer',
    'paradigm', 'synergy', 'ecosystem', 'empower', 'unlock', 'harness',
    'transformative', 'seamless', 'elevate', 'spearhead', 'groundbreaking',
]

# Hedging phrases (Critical)
HEDGING_PATTERNS = [
    r"it'?s important to note that",
    r"it'?s worth mentioning that",
    r"one might argue that",
    r"in many cases",
    r"it goes without saying",
    r"needless to say",
    r"it should be noted that",
    r"it bears mentioning",
    r"arguably",
]

# Vague claims (Critical)
VAGUE_PATTERNS = [
    (r'\bmany companies\b', "many companies"),
    (r'\bstudies show\b', "studies show"),
    (r'\bexperts say\b', "experts say"),
    (r'\bleading brands\b', "leading brands"),
    (r'\bsignificantly improved?\b', "significantly improved"),
    (r'\ba growing number\b', "a growing number"),
    (r'\bbest practices suggest\b', "best practices suggest"),
    (r'\bindustry leaders\b', "industry leaders"),
    (r'\bwide range of\b', "wide range of"),
]

# Generic conclusion starters (Medium)
GENERIC_CONCLUSIONS = [
    r'in (this|the) (article|post|guide),?\s+we (explored|discussed|covered)',
    r'by implementing these strategies',
    r'in conclusion,?\s+(it|we|the)',
    r'to sum up',
    r'as we\'?ve seen',
]


def find_all_with_context(text, pattern, context_chars=60):
    """Find all matches with surrounding context."""
    matches = []
    for m in re.finditer(pattern, text, re.IGNORECASE):
        start = max(0, m.start() - context_chars)
        end = min(len(text), m.end() + context_chars)
        context = text[start:end].replace('\n', ' ')
        if start > 0:
            context = "..." + context
        if end < len(text):
            context = context + "..."
        matches.append({
            "match": m.group(),
            "position": m.start(),
            "context": context,
        })
    return matches


def analyze_filler_words(text):
    """Detect AI filler words."""
    issues = []
    word_count = len(text.split())

    for word in TIER1_FILLERS:
        matches = find_all_with_context(text, r'\b' + word + r'\b')
        for m in matches:
            issues.append({
                "category": "filler_word_tier1",
                "severity": "Critical",
                "word": word,
                "context": m["context"],
                "position": m["position"],
            })

    for word in TIER2_FILLERS:
        matches = find_all_with_context(text, r'\b' + word + r'\b')
        for m in matches:
            issues.append({
                "category": "filler_word_tier2",
                "severity": "Medium",
                "word": word,
                "context": m["context"],
                "position": m["position"],
            })

    tier1_count = sum(1 for i in issues if i["severity"] == "Critical")
    tier2_count = sum(1 for i in issues if i["severity"] == "Medium")
    total_per_1000 = round((tier1_count + tier2_count) / max(word_count, 1) * 1000, 1)

    return {
        "tier1_count": tier1_count,
        "tier2_count": tier2_count,
        "total": tier1_count + tier2_count,
        "per_1000_words": total_per_1000,
        "issues": issues,
    }


def analyze_hedging(text):
    """Detect hedging chains."""
    issues = []
    for pattern in HEDGING_PATTERNS:
        matches = find_all_with_context(text, pattern)
        for m in matches:
            issues.append({
                "category": "hedging",
                "severity": "Critical",
                "match": m["match"],
                "context": m["context"],
            })
    return {"count": len(issues), "issues": issues}


def analyze_vague_claims(text):
    """Detect vague/unattributed claims."""
    issues = []
    for pattern, label in VAGUE_PATTERNS:
        matches = find_all_with_context(text, pattern)
        for m in matches:
            issues.append({
                "category": "vague_claim",
                "severity": "Critical",
                "claim": label,
                "context": m["context"],
            })
    return {"count": len(issues), "issues": issues}


def analyze_structure_uniformity(text):
    """Analyze paragraph structure for uniformity."""
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text)
                  if p.strip() and not p.strip().startswith('#')]

    if len(paragraphs) < 4:
        return {"uniform": False, "detail": "Not enough paragraphs to analyze"}

    # Measure sentence counts per paragraph
    sentence_counts = []
    for p in paragraphs:
        sents = len([s for s in re.split(r'[.!?]+', p) if s.strip()])
        sentence_counts.append(sents)

    # Check if most paragraphs have the same sentence count
    from collections import Counter
    count_freq = Counter(sentence_counts)
    most_common_count, most_common_freq = count_freq.most_common(1)[0]
    uniformity_rate = most_common_freq / len(paragraphs)

    uniform = uniformity_rate > 0.6

    issues = []
    if uniform:
        issues.append({
            "category": "structural_uniformity",
            "severity": "Critical",
            "detail": f"{round(uniformity_rate * 100)}% of paragraphs have {most_common_count} sentences — AI fingerprint",
        })

    return {
        "total_paragraphs": len(paragraphs),
        "uniformity_rate": round(uniformity_rate, 2),
        "most_common_sentence_count": most_common_count,
        "uniform": uniform,
        "issues": issues,
    }


def analyze_em_dashes(text):
    """Check for em-dash overuse."""
    em_count = text.count('—') + text.count(' -- ')
    word_count = len(text.split())
    per_500 = round(em_count / max(word_count, 1) * 500, 1)

    issues = []
    if per_500 > 2:
        issues.append({
            "category": "em_dash_overuse",
            "severity": "Medium",
            "detail": f"{em_count} em-dashes ({per_500} per 500 words) — AI fingerprint threshold is 2 per 500",
        })

    return {"count": em_count, "per_500_words": per_500, "issues": issues}


def analyze_sentence_variety(text):
    """Check sentence length variety."""
    sentences = [s.strip() for s in re.split(r'[.!?]+', text) if s.strip() and len(s.split()) >= 3]
    if len(sentences) < 5:
        return {"variety": "N/A", "issues": []}

    lengths = [len(s.split()) for s in sentences]
    avg = sum(lengths) / len(lengths)
    variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
    std_dev = math.sqrt(variance)

    issues = []
    if std_dev < 4:
        issues.append({
            "category": "sentence_uniformity",
            "severity": "Medium",
            "detail": f"Sentence length std dev: {round(std_dev, 1)} — below 4 indicates metronomic AI rhythm",
        })

    return {
        "average_length": round(avg, 1),
        "std_deviation": round(std_dev, 1),
        "issues": issues,
    }


def analyze_generic_conclusions(text):
    """Check for generic AI conclusion patterns."""
    issues = []
    # Check last 500 words
    last_500 = " ".join(text.split()[-500:])
    for pattern in GENERIC_CONCLUSIONS:
        if re.search(pattern, last_500, re.IGNORECASE):
            issues.append({
                "category": "generic_conclusion",
                "severity": "Medium",
                "detail": "Conclusion follows a generic AI pattern — rewrite with unique exit line",
            })
            break

    return {"issues": issues}


def calculate_score(all_issues, word_count):
    """Calculate AI pattern score (higher = more human)."""
    total_per_500 = len(all_issues) / max(word_count, 1) * 500

    if total_per_500 < 1:
        return 95
    elif total_per_500 < 3:
        return 80
    elif total_per_500 < 5:
        return 60
    elif total_per_500 < 8:
        return 40
    else:
        return 20


# Plain replacements for each filler word. A replacement of "" means: cut the word.
REPLACEMENTS = {
    'delve': 'dig', 'landscape': 'market', 'crucial': 'key', 'vital': 'key', 'pivotal': 'key',
    'leverage': 'use', 'robust': 'reliable', 'comprehensive': 'full', 'holistic': 'end-to-end',
    'foster': 'build', 'facilitate': 'help', 'utilize': 'use', 'furthermore': 'also', 'moreover': 'also',
    'navigate': 'handle', 'embark': 'start', 'tapestry': 'mix', 'multifaceted': 'complex',
    'underscore': 'show', 'streamline': 'simplify', 'optimize': 'improve', 'innovative': 'new',
    'cutting-edge': 'new', 'game-changer': 'big change', 'paradigm': 'model', 'synergy': 'fit',
    'ecosystem': 'set of tools', 'empower': 'help', 'unlock': 'get', 'harness': 'use',
    'transformative': 'major', 'seamless': 'smooth', 'elevate': 'raise', 'spearhead': 'lead',
    'groundbreaking': 'new',
}
MAX_SHOWN = 15


def _replace_word(sentence: str, word: str) -> str:
    rep = REPLACEMENTS.get(word.lower(), "")
    def sub(m):
        return match_case(rep, m.group()) if rep else ""
    out = re.sub(r'\b' + re.escape(word) + r'\b', sub, sentence, count=1, flags=re.IGNORECASE)
    return re.sub(r'\s{2,}', ' ', out).strip()


def _drop_phrase(sentence: str, phrase: str) -> str:
    out = re.sub(re.escape(phrase) + r',?\s*', '', sentence, count=1, flags=re.IGNORECASE).strip()
    return out[:1].upper() + out[1:] if out else out


def build_findings(text: str, fillers, hedging, vague, structure, em_dashes, sentences, conclusions):
    """Turn the analysis results into findings: quote, rule, threshold, rewrite."""
    findings = []
    by_sentence = {}
    for issue in sorted(fillers["issues"], key=lambda x: x["position"]):
        sent = sentence_at(text, issue["position"])
        by_sentence.setdefault(sent, []).append(issue)
    for sent, issues in by_sentence.items():
        rewrite = sent
        for issue in issues:
            rewrite = _replace_word(rewrite, issue["word"])
        words = ", ".join(f"'{i['word']}' ({'Tier 1' if i['severity'] == 'Critical' else 'Tier 2'})" for i in issues)
        swaps = ", ".join(f"{i['word']} -> {REPLACEMENTS.get(i['word']) or 'cut'}" for i in issues)
        findings.append({
            "rule": "filler_words",
            "severity": "Critical" if any(i["severity"] == "Critical" for i in issues) else "Medium",
            "match": [i["word"] for i in issues], "quote": quote(sent),
            "message": f"AI filler word{'s' if len(issues) > 1 else ''}: {words}.",
            "fix": f"Rewrite ({swaps}), or name the specific thing: \"{quote(rewrite)}\"",
        })
    for issue in hedging["issues"]:
        pos = text.lower().find(issue["match"].lower())
        sent = sentence_at(text, pos)
        findings.append({
            "rule": "hedging", "severity": "Critical", "match": issue["match"], "quote": quote(sent),
            "message": f"Hedge '{issue['match']}' delays the point.",
            "fix": f"Delete the hedge: \"{quote(_drop_phrase(sent, issue['match']))}\"",
        })
    for issue in vague["issues"]:
        m = re.search(re.escape(issue["claim"]), text, re.IGNORECASE)
        sent = sentence_at(text, m.start() if m else 0)
        findings.append({
            "rule": "vague_claim", "severity": "Critical", "match": issue["claim"], "quote": quote(sent),
            "message": f"'{issue['claim']}' is an unattributed claim.",
            "fix": f"Replace '{issue['claim']}' with the named source, year and number (e.g. '<Source> (<year>) found <number>'); "
                   f"if you have none, cut the sentence or say 'in our experience with <N> customers'.",
        })
    for issue in structure.get("issues", []):
        paras = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip() and not p.strip().startswith('#')]
        first = sentence_spans(paras[1])[0]["text"] if len(paras) > 1 and sentence_spans(paras[1]) else ""
        findings.append({
            "rule": "structural_uniformity", "severity": "Critical",
            "match": f"{round(structure['uniformity_rate'] * 100)}% of paragraphs have {structure['most_common_sentence_count']} sentences",
            "quote": quote(first),
            "message": f"{round(structure['uniformity_rate'] * 100)}% of {structure['total_paragraphs']} paragraphs have "
                       f"{structure['most_common_sentence_count']} sentences (threshold: over 60%).",
            "fix": f"Cut paragraph 2 to its first sentence as a one-line paragraph (\"{quote(first, 90)}\"), "
                   f"and turn one other paragraph into a short list.",
        })
    if em_dashes["issues"]:
        dashed = [s["text"] for s in sentence_spans(text) if '\u2014' in s["text"] or ' -- ' in s["text"]]
        for sent in dashed[:3]:
            parts = re.split(r'\s*(?:\u2014| -- )\s*', sent, maxsplit=1)
            a, b = parts[0], (parts[1] if len(parts) > 1 else '')
            rewrite = f"{a.rstrip(',;')}. {b[:1].upper() + b[1:]}" if b else a
            findings.append({
                "rule": "em_dash_overuse", "severity": "Medium", "match": "\u2014", "quote": quote(sent),
                "message": f"{em_dashes['count']} em-dashes, {em_dashes['per_500_words']} per 500 words (threshold: 2).",
                "fix": f"Split at the dash: \"{quote(rewrite)}\"",
            })
    if sentences["issues"]:
        spans = [s["text"] for s in sentence_spans(text) if len(s["text"].split()) >= 3]
        longest = max(spans, key=lambda x: len(x.split())) if spans else ""
        findings.append({
            "rule": "sentence_uniformity", "severity": "Medium",
            "match": f"std dev {sentences['std_deviation']}", "quote": quote(longest),
            "message": f"Sentence lengths barely vary: std dev {sentences['std_deviation']} words around an average of "
                       f"{sentences['average_length']} (threshold: 4).",
            "fix": f"Split this {len(longest.split())}-word sentence in two and follow it with a sentence of under 6 words: "
                   f"\"{quote(longest, 100)}\"",
        })
    for issue in conclusions["issues"]:
        last = " ".join(text.split()[-500:])
        m = None
        for pat in GENERIC_CONCLUSIONS:
            m = re.search(pat, last, re.IGNORECASE)
            if m:
                break
        sent = sentence_at(last, m.start()) if m else ""
        findings.append({
            "rule": "generic_conclusion", "severity": "Medium", "match": m.group() if m else "", "quote": quote(sent),
            "message": "The ending restates the piece instead of adding something.",
            "fix": "Delete that sentence and end on one concrete next step the reader can take this week, "
                   "with the strongest number from the piece.",
        })
    return findings


def main():
    parser = argparse.ArgumentParser(
        description="Detect AI content patterns; each finding quotes the sentence and gives a rewrite.",
        epilog="Exit codes: 0 no tells, 1 tells found, 2 unusable input.")
    parser.add_argument("file", help="Content file to analyze (markdown or plain text)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--verbose", action="store_true",
                        help=f"list every finding in text mode (default: the first {MAX_SHOWN})")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    try:
        text = load_text(args.file)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    word_count = len(text.split())

    fillers = analyze_filler_words(text)
    hedging = analyze_hedging(text)
    vague = analyze_vague_claims(text)
    structure = analyze_structure_uniformity(text)
    em_dashes = analyze_em_dashes(text)
    sentences = analyze_sentence_variety(text)
    conclusions = analyze_generic_conclusions(text)
    findings = build_findings(text, fillers, hedging, vague, structure, em_dashes, sentences, conclusions)

    all_issues = (fillers["issues"] + hedging["issues"] + vague["issues"] + structure.get("issues", [])
                  + em_dashes["issues"] + sentences["issues"] + conclusions["issues"])
    total_tells = len(all_issues)  # one per matched pattern; findings group them by sentence
    per_500 = round(total_tells / max(word_count, 1) * 500, 1)
    if total_tells == 0:
        recommendation = "No edits needed"
    elif per_500 < 3:
        recommendation = "Minor edits needed"
    elif per_500 < 7:
        recommendation = "Significant editing required"
    else:
        recommendation = "Full rewrite recommended"

    skipped = []
    if not structure.get("total_paragraphs"):
        skipped.append("paragraph uniformity (fewer than 4 paragraphs)")
    if sentences.get("variety") == "N/A":
        skipped.append("sentence variety (fewer than 5 sentences)")
    report = {
        "verdict": verdict(findings),
        "parsed": {**parsed_counts(args.file, text), "skipped": "; ".join(skipped)},
        "total_ai_tells": total_tells,
        "tells_per_500_words": per_500,
        "recommendation": recommendation,
        "thresholds": "tells per 500 words: under 3 minor, 3-7 significant, 7+ full rewrite (internal heuristic)",
        "categories": {
            "filler_words": {"tier1": fillers["tier1_count"], "tier2": fillers["tier2_count"]},
            "hedging_chains": hedging["count"],
            "vague_claims": vague["count"],
            "structural_uniformity": structure.get("uniform", False),
            "em_dash_overuse": em_dashes["per_500_words"] > 2,
            "sentence_uniformity": bool(sentences["issues"]),
        },
        "findings": findings,
        "next_actions": rank_actions(findings),
    }
    shown = report if args.verbose or fmt == "json" else {**report, "findings": findings[:MAX_SHOWN]}
    summary = [
        f"AI tells: {total_tells} ({per_500} per 500 words) -> {recommendation}",
        f"Filler words: {fillers['tier1_count']} Tier 1, {fillers['tier2_count']} Tier 2 | Hedges: {hedging['count']} | "
        f"Vague claims: {vague['count']} | Em-dashes: {em_dashes['per_500_words']} per 500 words | "
        f"Sentence std dev: {sentences.get('std_deviation', 'n/a')}",
    ]
    if len(findings) > MAX_SHOWN and not args.verbose and fmt == "text":
        summary.append(f"Showing the first {MAX_SHOWN} of {len(findings)} findings; pass --verbose for all.")
    return emit(shown, fmt, "AI PATTERN AUDIT", summary)


if __name__ == "__main__":
    sys.exit(main())
