#!/usr/bin/env python3
"""Messaging Consistency Checker - Check text samples against brand voice standards.

Analyzes text for voice attribute adherence, tone drift, vocabulary violations,
and cross-channel consistency.

Samples file: a JSON list (or {"samples": [...]}) of {"name": "homepage", "text": "..."}.
The built-in voice config is a starter list of common corporate buzzwords, not your brand's rules:
pass --config with your own preferred_terms, banned_words, voice_attributes and style_rules.
Formality and energy scores are word-list heuristics on a 0-100 scale; they need 20+ words to be shown.

Usage:
    python3 messaging_consistency_checker.py samples.json
    python3 messaging_consistency_checker.py samples.json --config brand_voice.json --format json
    python3 messaging_consistency_checker.py --text "Your marketing copy here"

Exit codes: 0 no errors or warnings, 1 findings, 2 unusable input.
"""

import argparse
import json
import re
import sys
from collections import Counter


# Default brand voice config (customize via --config)
DEFAULT_VOICE_CONFIG = {
    "preferred_terms": {
        "utilize": "use",
        "leverage": "use",
        "synergy": "collaboration",
        "paradigm": "approach",
        "disrupt": "change",
        "pivot": "shift",
        "circle back": "follow up",
        "touch base": "connect",
        "move the needle": "make an impact",
        "low-hanging fruit": "quick wins",
        "deep dive": "detailed look",
        "at the end of the day": "ultimately",
        "game-changer": "breakthrough",
        "best-in-class": "leading",
        "world-class": "exceptional",
    },
    "banned_words": [
        "synergize", "incentivize", "revolutionize", "disruptive",
        "bleeding edge", "rockstar", "ninja", "guru", "hack",
        "crushing it", "killing it", "10x",
    ],
    "voice_attributes": {
        "formality": "medium",  # low, medium, high
        "energy": "medium",     # low, medium, high
        "technical": "medium",  # low, medium, high
    },
    "style_rules": {
        "max_sentence_length": 25,
        "prefer_active_voice": True,
        "oxford_comma": True,
        "contractions_allowed": True,
    },
}


def analyze_formality(text):
    """Score text formality on a 0-100 scale."""
    formal_indicators = [
        r"\bfurthermore\b", r"\bmoreover\b", r"\bnevertheless\b",
        r"\bnotwithstanding\b", r"\bsubsequently\b", r"\bherein\b",
        r"\btherefore\b", r"\bconsequently\b", r"\baccordingly\b",
        r"\bpursuant\b", r"\bwherein\b", r"\bthus\b",
    ]
    casual_indicators = [
        r"\byeah\b", r"\bnope\b", r"\bkinda\b", r"\bwanna\b",
        r"\bgonna\b", r"\bgotta\b", r"\bstuff\b", r"\bcool\b",
        r"\bawesome\b", r"\bamazing\b", r"\bsuper\b", r"\btotally\b",
        r"\bbasically\b", r"\bliterally\b", r"\bhonestly\b",
    ]

    text_lower = text.lower()
    formal_count = sum(1 for p in formal_indicators if re.search(p, text_lower))
    casual_count = sum(1 for p in casual_indicators if re.search(p, text_lower))

    # Contractions lower formality
    contraction_count = len(re.findall(r"\b\w+'\w+\b", text))
    words = len(text.split())
    contraction_ratio = contraction_count / max(words, 1)

    score = 50  # neutral baseline
    score += formal_count * 8
    score -= casual_count * 8
    score -= contraction_ratio * 40

    return max(0, min(100, score))


def analyze_energy(text):
    """Score text energy/enthusiasm on a 0-100 scale."""
    high_energy = [
        r"!", r"\bamazing\b", r"\bincredible\b", r"\bexciting\b",
        r"\btransform\b", r"\bunlock\b", r"\bpower\b", r"\bboost\b",
        r"\bsupercharge\b", r"\baccelerate\b", r"\bskyrocket\b",
        r"\bexplosive\b", r"\bgame.?changing\b",
    ]
    low_energy = [
        r"\bmay\b", r"\bperhaps\b", r"\bmight\b", r"\bcould\b",
        r"\bsomewhat\b", r"\bslightly\b", r"\bpossibly\b",
        r"\breasonably\b", r"\bmodestly\b",
    ]

    text_lower = text.lower()
    high_count = sum(1 for p in high_energy if re.search(p, text_lower))
    low_count = sum(1 for p in low_energy if re.search(p, text_lower))

    exclamation_count = text.count("!")
    words = len(text.split())
    excl_ratio = exclamation_count / max(words / 100, 1)

    score = 50
    score += high_count * 6
    score -= low_count * 6
    score += min(excl_ratio * 10, 20)

    return max(0, min(100, score))


def _sentence_around(text, start, end):
    """The sentence of `text` containing the span [start, end)."""
    lo = max(text.rfind(c, 0, start) for c in ".!?\n") + 1
    hi_candidates = [i for i in (text.find(c, end) for c in ".!?\n") if i != -1]
    hi = min(hi_candidates) + 1 if hi_candidates else len(text)
    return text[lo:hi].strip()


def check_vocabulary(text, config):
    """Check for preferred terms and banned words. Each finding quotes the sentence and gives a rewrite."""
    issues = []

    def scan(term, severity, fix_for):
        pattern = re.compile(r"\b" + re.escape(term) + r"\b", re.IGNORECASE)
        found = list(pattern.finditer(text))
        if not found:
            return
        m = found[0]
        sentence = _sentence_around(text, m.start(), m.end())
        issues.append({
            "type": "vocabulary",
            "severity": severity,
            "found": term,
            "count": len(found),
            "quote": sentence,
            "suggestion": fix_for(sentence, pattern),
        })

    for bad_term, good_term in config.get("preferred_terms", {}).items():
        scan(bad_term, "warning", lambda sent, pat, b=bad_term, g=good_term:
             f"Replace '{b}' with '{g}': \"{pat.sub(g, sent, count=1)}\"")
    for word in config.get("banned_words", []):
        scan(word, "error", lambda sent, pat, w=word:
             f"Remove banned word '{w}': \"{re.sub(r' {2,}', ' ', pat.sub('', sent, count=1)).strip()}\"")
    return issues


def check_style_rules(text, config):
    """Check adherence to style rules."""
    issues = []
    rules = config.get("style_rules", {})

    # Sentence length
    max_len = rules.get("max_sentence_length", 25)
    sentences = re.split(r"[.!?]+", text)
    long_sentences = []
    long_text = []
    for sent in sentences:
        words = sent.split()
        if len(words) > max_len:
            long_sentences.append(len(words))
            long_text.append(sent.strip())
    if long_sentences:
        issues.append({
            "type": "style",
            "severity": "warning",
            "rule": "sentence_length",
            "quote": " ".join(long_text[0].split()[:max_len]) + " ...",
            "message": f"{len(long_sentences)} sentence(s) exceed {max_len} words "
            f"(longest: {max(long_sentences)} words). Split at a conjunction; first one: \"{' '.join(long_text[0].split()[:max_len])} ...\"",
        })

    # Passive voice detection (simple heuristic)
    if rules.get("prefer_active_voice", True):
        passive_patterns = [
            r"\b(?:is|are|was|were|been|being)\s+(?:\w+ed)\b",
            r"\b(?:is|are|was|were|been|being)\s+(?:\w+en)\b",
        ]
        passive_count = 0
        passive_hits = []
        for pattern in passive_patterns:
            hits = re.findall(pattern, text.lower())
            passive_count += len(hits)
            passive_hits += hits
        if passive_count > 2:
            issues.append({
                "type": "style",
                "severity": "info",
                "rule": "passive_voice",
                "message": f"Detected {passive_count} potential passive voice constructions "
                f"({', '.join(repr(h) for h in passive_hits[:3])}). Name the actor and use an active verb.",
            })

    # Excessive exclamation marks
    excl_count = text.count("!")
    if excl_count > 3:
        issues.append({
            "type": "style",
            "severity": "warning",
            "rule": "exclamation_marks",
            "message": f"Found {excl_count} exclamation marks (limit 3). Keep at most one and end the others with a period.",
        })

    # ALL CAPS detection
    caps_words = re.findall(r"\b[A-Z]{4,}\b", text)
    # Filter out common acronyms
    common_acronyms = {"HTML", "CSS", "JSON", "HTTP", "HTTPS", "API", "SDK", "URL", "SEO", "CRM", "ROI", "KPI"}
    non_acronym_caps = [w for w in caps_words if w not in common_acronyms]
    if non_acronym_caps:
        issues.append({
            "type": "style",
            "severity": "warning",
            "rule": "all_caps",
            "message": f"Found ALL CAPS words: {', '.join(non_acronym_caps[:5])}. "
            f"Use bold or italics for emphasis instead.",
        })

    return issues


MIN_TONE_WORDS = 20


def analyze_text(text, config=None):
    """Run full analysis on a text sample."""
    if config is None:
        config = DEFAULT_VOICE_CONFIG
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is empty")
    if len(text.split()) < 5:
        raise ValueError("text is too short to judge (needs 5+ words)")

    formality = analyze_formality(text)
    energy = analyze_energy(text)

    vocab_issues = check_vocabulary(text, config)
    style_issues = check_style_rules(text, config)
    all_issues = vocab_issues + style_issues

    # Compare against target voice
    target_voice = config.get("voice_attributes", {})
    voice_alignment = {}

    formality_map = {"low": 25, "medium": 50, "high": 75}
    energy_map = {"low": 25, "medium": 50, "high": 75}

    enough_text = len(text.split()) >= MIN_TONE_WORDS
    if not enough_text:
        target_voice = {}
    if "formality" in target_voice:
        target = formality_map.get(target_voice["formality"], 50)
        drift = abs(formality - target)
        voice_alignment["formality"] = {
            "actual": formality,
            "target": target,
            "drift": drift,
            "aligned": drift < 20,
        }

    if "energy" in target_voice:
        target = energy_map.get(target_voice["energy"], 50)
        drift = abs(energy - target)
        voice_alignment["energy"] = {
            "actual": energy,
            "target": target,
            "drift": drift,
            "aligned": drift < 20,
        }

    for attr, d in voice_alignment.items():
        if not d["aligned"]:
            direction = "lower" if d["actual"] > d["target"] else "raise"
            all_issues.append({
                "type": "voice", "severity": "warning", "rule": f"{attr}_drift",
                "message": f"{attr.title()} is {d['actual']:.0f}/100 against a target of {d['target']} "
                f"(drift {d['drift']:.0f}); {direction} it by editing the tone words in the copy.",
            })

    # Word count and readability
    words = text.split()
    word_count = len(words)
    sentences = [s.strip() for s in re.split(r"[.!?]+", text) if s.strip()]
    avg_sentence_length = word_count / max(len(sentences), 1)

    return {
        "metrics": {
            "word_count": word_count,
            "sentence_count": len(sentences),
            "avg_sentence_length": round(avg_sentence_length, 1),
            "formality_score": round(formality, 1) if enough_text else None,
            "energy_score": round(energy, 1) if enough_text else None,
            "tone_scored": enough_text,
        },
        "voice_alignment": voice_alignment,
        "issues": all_issues,
        "issue_summary": {
            "errors": len([i for i in all_issues if i["severity"] == "error"]),
            "warnings": len([i for i in all_issues if i["severity"] == "warning"]),
            "info": len([i for i in all_issues if i["severity"] == "info"]),
        },
        "consistency_score": None,
    }


def consistency_score(summary):
    """Heuristic: 100 minus 15 per error, 5 per warning, 1 per info."""
    return max(0, 100 - summary["errors"] * 15 - summary["warnings"] * 5 - summary["info"])


def format_report(results, sample_name=None):
    """Format human-readable report."""
    lines = []
    lines.append("=" * 60)
    lines.append("MESSAGING CONSISTENCY CHECK")
    if sample_name:
        lines.append(f"Sample: {sample_name}")
    lines.append("=" * 60)

    metrics = results["metrics"]
    lines.append(f"Words:              {metrics['word_count']}")
    lines.append(f"Sentences:          {metrics['sentence_count']}")
    lines.append(f"Avg sentence len:   {metrics['avg_sentence_length']}")
    if metrics["tone_scored"]:
        lines.append(f"Formality:          {metrics['formality_score']}/100")
        lines.append(f"Energy:             {metrics['energy_score']}/100")
    else:
        lines.append(f"Tone:               not scored (needs {MIN_TONE_WORDS}+ words)")
    lines.append("")

    # Voice alignment
    if results["voice_alignment"]:
        lines.append("--- VOICE ALIGNMENT ---")
        for attr, data in results["voice_alignment"].items():
            status = "ALIGNED" if data["aligned"] else "DRIFTED"
            lines.append(
                f"  {attr.title()}: {data['actual']:.0f} (target: {data['target']}) "
                f"[{status}, drift: {data['drift']:.0f}]"
            )
        lines.append("")

    # Issues
    if results["issues"]:
        lines.append("--- ISSUES ---")
        for issue in results["issues"]:
            sev = issue["severity"].upper()
            msg = issue.get("suggestion", issue.get("message", ""))
            lines.append(f"  [{sev}] {msg}")
        lines.append("")

    summary = results["issue_summary"]
    total = summary["errors"] + summary["warnings"] + summary["info"]
    score = results["consistency_score"]
    lines.append(f"Issues: {total} (Errors: {summary['errors']}, Warnings: {summary['warnings']}, Info: {summary['info']})")
    lines.append(f"Consistency Score: {score}/100 (heuristic: 100 - 15/error - 5/warning - 1/info)")

    return "\n".join(lines)


def load_config(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            config = json.load(f)
    except OSError as e:
        raise ValueError(f"cannot read config {path}: {e.strerror}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValueError(f"config {path} is not valid JSON: {e}")
    if not isinstance(config, dict):
        raise ValueError("config must be a JSON object")
    known = {"preferred_terms", "banned_words", "voice_attributes", "style_rules"}
    if not known & set(config):
        raise ValueError("config has none of: " + ", ".join(sorted(known)))
    if not isinstance(config.get("preferred_terms", {}), dict) or not isinstance(config.get("banned_words", []), list):
        raise ValueError("preferred_terms must be an object and banned_words a list")
    for attr, level in config.get("voice_attributes", {}).items():
        if level not in ("low", "medium", "high"):
            raise ValueError(f"voice_attributes.{attr} must be low, medium or high, got {level!r}")
    return config


def main():
    parser = argparse.ArgumentParser(
        description="Check text samples against brand voice standards. Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="JSON file with text samples")
    parser.add_argument("--text", help="Single text string to analyze")
    parser.add_argument("--config", help="Brand voice config JSON file (replaces the starter config)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", dest="json_output", help="alias for --format json")
    args = parser.parse_args()
    as_json = args.json_output or args.format == "json"

    def fail(msg):
        print(f"Error: {msg}", file=sys.stderr)
        sys.exit(2)

    if not args.input and args.text is None:
        parser.print_help()
        sys.exit(2)

    config = DEFAULT_VOICE_CONFIG
    if args.config:
        try:
            config = load_config(args.config)
        except ValueError as e:
            fail(str(e))

    samples = []
    if args.text is not None:
        samples = [{"name": "text", "text": args.text}]
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                data = json.load(f)
        except OSError as e:
            fail(f"cannot read {args.input}: {e.strerror}")
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            fail(f"{args.input} is not valid JSON: {e}")
        samples = data if isinstance(data, list) else (data.get("samples") if isinstance(data, dict) else None)
        if not isinstance(samples, list) or not samples:
            fail("no samples found (expected a non-empty list of {name, text})")

    all_results = []
    for n, sample in enumerate(samples, 1):
        if not isinstance(sample, dict):
            fail(f"sample {n} is not an object")
        text = sample.get("text", sample.get("content"))
        name = sample.get("name", sample.get("channel", f"sample {n}"))
        try:
            result = analyze_text(text, config)
        except ValueError as e:
            fail(f"sample {n} ({name}): {e}")
        result["consistency_score"] = consistency_score(result["issue_summary"])
        result["sample_name"] = name
        all_results.append(result)

    if as_json:
        print(json.dumps(all_results if args.input else all_results[0], indent=2))
    else:
        for result in all_results:
            print(format_report(result, result.get("sample_name")))
            print()
    found = any(r["issue_summary"]["errors"] or r["issue_summary"]["warnings"] for r in all_results)
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
