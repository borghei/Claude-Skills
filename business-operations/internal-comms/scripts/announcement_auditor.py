#!/usr/bin/env python3
"""Audit a draft internal announcement for clarity, jargon, and missing elements.

Usage:
    python3 announcement_auditor.py draft.json [--min-score 75] [--format text|json]
    python3 announcement_auditor.py --input draft.json

Input JSON shape:
    {"title": "...", "body": "...", "audience": "all-staff", "channel": "email"}

Exit codes: 0 clean, 1 findings (a required element missing, jargon, hedging, long
sentences, or score below --min-score), 2 unusable input.

Heuristics: the jargon and hedge lists, the cue phrases, the 30-word sentence limit and
the grade 8-10 target are internal heuristics, not published standards. The reading
grade is an approximate Flesch-Kincaid formula (Kincaid et al., 1975).
"""

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Tuple

# Words that signal abstraction where a concrete verb belongs.
JARGON = [
    "synergy", "synergies", "leverage", "leveraging", "realign", "realigning",
    "operationalize", "operationalise", "ideate", "bandwidth", "circle back",
    "double down", "north star", "paradigm", "holistic", "streamline",
    "right-size", "rightsize", "restructure", "optimize headcount",
    "value-add", "learnings", "cadence", "workstream", "operating model",
    "best-in-class", "world-class", "transformational", "strategic imperative",
]

HEDGES = [
    "somewhat", "fairly", "arguably", "possibly", "perhaps", "we believe",
    "it seems", "may or may not", "at this time", "going forward",
    "in due course", "as appropriate", "where possible",
]

# Cue phrases proving each required element is present.
ELEMENT_CUES: Dict[str, List[str]] = {
    "what_changed": [
        r"\bwe (are|will be|have decided to)\b", r"\bis changing\b", r"\bchanging to\b",
        r"\beffective\b", r"\bstarting (on )?\b", r"\bas of\b", r"\bwe will move\b",
        r"\bwe're moving\b", r"\bwe are moving\b", r"\bnew\b.{0,20}\bpolicy\b",
    ],
    "why": [
        r"\bbecause\b", r"\bthe reason\b", r"\bwhy\b", r"\bin order to\b",
        r"\bso that\b", r"\bthis is driven by\b", r"\bwe made this (call|decision)\b",
    ],
    "who_is_affected": [
        r"\baffect(s|ed|ing)?\b", r"\bapplies to\b", r"\bif you (are|work|report)\b",
        r"\bfor (everyone|all|those) (in|on|who)\b", r"\bnothing changes for\b",
        r"\bimpact(s|ed)?\b",
    ],
    "what_to_do": [
        r"\bplease\b", r"\byou (need|should|must) (to )?\b", r"\bno action (is )?(needed|required)\b",
        r"\baction required\b", r"\bby (monday|tuesday|wednesday|thursday|friday|\d)",
        r"\bcomplete\b", r"\bconfirm\b", r"\bsign up\b",
    ],
    "where_to_ask": [
        r"#[a-z0-9\-_]+", r"\bquestions?\b.{0,40}\b(to|at|in|via)\b", r"\bask\b",
        r"\breach out to\b", r"\boffice hours\b", r"\bemail\b.{0,20}@",
    ],
}

# Plain-language rewrites offered for each flagged term (heuristic suggestions).
JARGON_FIX = {
    "synergy": "shared benefit (say which)", "synergies": "shared benefits (say which)",
    "leverage": "use", "leveraging": "using", "realign": "change", "realigning": "changing",
    "operationalize": "put into practice", "operationalise": "put into practice",
    "ideate": "brainstorm", "bandwidth": "time", "circle back": "follow up on <date>",
    "double down": "invest more in <what>", "north star": "main goal (state it)",
    "paradigm": "approach", "holistic": "across <named teams>", "streamline": "remove <named step>",
    "right-size": "reduce by <number> roles", "rightsize": "reduce by <number> roles",
    "restructure": "<say who moves where>", "optimize headcount": "reduce <number> roles",
    "value-add": "benefit (name it)", "learnings": "lessons", "cadence": "schedule",
    "workstream": "project", "operating model": "<describe how teams work>",
    "best-in-class": "<give the measure>", "world-class": "<give the measure>",
    "transformational": "<say what changes>", "strategic imperative": "<state the reason>",
}
HEDGE_FIX = "state it plainly or remove it"

VOWEL_GROUPS = re.compile(r"[aeiouy]+")


def split_sentences(text: str) -> List[str]:
    """Split body text into sentences on terminal punctuation."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [p.strip() for p in parts if p.strip()]


def count_syllables(word: str) -> int:
    """Approximate the syllable count of a single word."""
    word = word.lower().strip("'\"().,;:!?")
    if not word:
        return 0
    groups = VOWEL_GROUPS.findall(word)
    count = len(groups)
    if word.endswith("e") and count > 1 and not word.endswith(("le", "ee")):
        count -= 1
    return max(count, 1)


def reading_grade(text: str) -> float:
    """Return an approximate Flesch-Kincaid grade level for the text."""
    sentences = split_sentences(text)
    words = re.findall(r"[A-Za-z']+", text)
    if not sentences or not words:
        return 0.0
    syllables = sum(count_syllables(w) for w in words)
    grade = (0.39 * (len(words) / len(sentences))
             + 11.8 * (syllables / len(words)) - 15.59)
    return round(max(grade, 0.0), 1)


def find_terms(text: str, terms: List[str]) -> List[str]:
    """Return which of the given terms appear in the text, case-insensitively."""
    lowered = text.lower()
    return sorted({t for t in terms
                   if re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", lowered)})


def sentence_with(text: str, term: str) -> str:
    """Return the first sentence that contains the term, trimmed for quoting."""
    pat = re.compile(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", re.I)
    for sent in split_sentences(text):
        if pat.search(sent):
            return sent if len(sent) <= 140 else sent[:137] + "..."
    return term


def check_elements(text: str) -> Dict[str, bool]:
    """Test the draft for each of the five required announcement elements."""
    lowered = text.lower()
    return {
        name: any(re.search(pat, lowered) for pat in cues)
        for name, cues in ELEMENT_CUES.items()
    }


def long_sentences(text: str, limit: int = 30) -> List[str]:
    """Return sentences longer than the given word limit."""
    out = []
    for s in split_sentences(text):
        if len(re.findall(r"[A-Za-z']+", s)) > limit:
            out.append(s if len(s) <= 120 else s[:117] + "...")
    return out


def score_draft(data: Any) -> Dict[str, Any]:
    """Audit an announcement draft and return findings plus a 0-100 heuristic score."""
    if not isinstance(data, dict):
        raise ValueError("input JSON must be an object with a 'body' field")
    body = str(data.get("body", "")).strip()
    if not body:
        raise ValueError("input JSON must contain a non-empty 'body' string")
    if len(re.findall(r"[A-Za-z']+", body)) < 20:
        raise ValueError("'body' has fewer than 20 words; paste the full announcement text")

    words = re.findall(r"[A-Za-z']+", body)
    word_count = len(words)
    elements = check_elements(body)
    jargon_hits = find_terms(body, JARGON)
    hedge_hits = find_terms(body, HEDGES)
    grade = reading_grade(body)
    longs = long_sentences(body)
    jargon_density = round(100.0 * len(jargon_hits) / word_count, 2) if word_count else 0.0

    score = 100
    for name, present in elements.items():
        if not present:
            score -= 12
    if grade > 12:
        score -= 10
    elif grade > 10:
        score -= 4
    if jargon_density > 2.0:
        score -= 12
    elif jargon_hits:
        score -= 4
    score -= min(len(hedge_hits) * 3, 9)
    score -= min(len(longs) * 3, 12)
    if word_count > 900:
        score -= 8
    score = max(score, 0)

    labels = {
        "what_changed": "Open with the change and its date, e.g. 'We are changing X, effective <date>.'",
        "why": "Add the reason, e.g. 'We are doing this because <constraint>.'",
        "who_is_affected": "Name who is affected and who is not, e.g. 'This affects <group>. Nothing changes for <group>.'",
        "what_to_do": "Add an action with a deadline, e.g. 'Please <do X> by <date>', or write 'No action needed.'",
        "where_to_ask": "Add a named owner, e.g. 'Questions to #<channel>; <name> answers within one business day.'",
    }
    findings: List[Dict[str, str]] = []
    for name, present in elements.items():
        if not present:
            findings.append({"rule": f"missing element: {name}",
                             "quote": "(not found in the body)",
                             "threshold": "all five required elements present",
                             "fix": labels[name]})
    for term in jargon_hits:
        findings.append({"rule": "jargon", "quote": sentence_with(body, term),
                         "threshold": "no abstract jargon on a high-impact message (internal list)",
                         "fix": f"replace '{term}' with: {JARGON_FIX.get(term, 'a plain verb')}"})
    for term in hedge_hits:
        findings.append({"rule": "hedging", "quote": sentence_with(body, term),
                         "threshold": "no hedges on a settled decision (internal list)",
                         "fix": f"'{term}': {HEDGE_FIX}"})
    for sent in longs:
        findings.append({"rule": "long sentence", "quote": sent,
                         "threshold": "30 words or fewer (internal heuristic)",
                         "fix": "split at the first conjunction into two sentences"})
    if grade > 12:
        findings.append({"rule": "reading grade", "quote": f"grade {grade}",
                         "threshold": "grade 12 or lower; 8-10 for all-staff sends (internal heuristic)",
                         "fix": "shorten sentences and swap long words for short ones"})
    if jargon_density > 2.0:
        findings.append({"rule": "jargon density", "quote": f"{jargon_density}% of words",
                         "threshold": "2% or lower (internal heuristic)",
                         "fix": "rewrite the flagged sentences as the sentence you would say aloud"})

    return {
        "title": data.get("title", "(untitled)"),
        "audience": data.get("audience", "unspecified"),
        "channel": data.get("channel", "unspecified"),
        "word_count": word_count,
        "sentence_count": len(split_sentences(body)),
        "reading_grade": grade,
        "jargon_density_pct": jargon_density,
        "jargon_terms": jargon_hits,
        "hedging_terms": hedge_hits,
        "long_sentences": longs,
        "elements": elements,
        "score": score,
        "findings": findings,
    }


def verdict(result: Dict[str, Any], min_score: int) -> str:
    """Return the one-line verdict."""
    n = len(result["findings"])
    if n == 0 and result["score"] >= min_score:
        return "PASS: all five elements present, no flagged wording"
    return f"FIX {n} issue{'s' if n != 1 else ''} (score {result['score']}, threshold {min_score})"


def output(result: Dict[str, Any], fmt: str, min_score: int) -> None:
    """Print the audit result as JSON or human-readable text."""
    result["passed"] = not result["findings"] and result["score"] >= min_score
    result["verdict"] = verdict(result, min_score)
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    print(f"Announcement audit: {result['title']}")
    print(f"Read: {result['word_count']} words, {result['sentence_count']} sentences, "
          f"grade {result['reading_grade']}, jargon {result['jargon_density_pct']}%")
    print("Required elements:")
    for name, present in result["elements"].items():
        print(f"  [{'ok' if present else 'MISSING'}] {name.replace('_', ' ')}")
    if result["findings"]:
        print("\nFindings:")
        for i, f in enumerate(result["findings"], 1):
            print(f"  {i}. {f['rule']}: \"{f['quote']}\"")
            print(f"     rule: {f['threshold']}")
            print(f"     fix:  {f['fix']}")
        print("\nNext actions:")
        for f in result["findings"][:3]:
            print(f"  - {f['fix']}")
    print(f"\nScore {result['score']}/100 is an internal heuristic; the verdict rests on the findings.")
    print(result["verdict"])


def main() -> None:
    """Parse arguments, run the audit, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Audit a draft internal announcement for clarity and completeness.")
    parser.add_argument("path", nargs="?", help="JSON file with title, body, audience, channel")
    parser.add_argument("--input", help="same as the positional path")
    parser.add_argument("--min-score", type=int, default=75,
                        help="pass threshold out of 100 (default: 75)")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input or args.path
    if not path:
        print("Error: no input file given (pass a path or --input)", file=sys.stderr)
        sys.exit(2)

    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        result = score_draft(data)
    except OSError as exc:
        print(f"Error: cannot read {path}: {exc.strerror}", file=sys.stderr)
        sys.exit(2)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        print(f"Error: {path} is not valid JSON ({exc})", file=sys.stderr)
        sys.exit(2)
    except (ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)

    output(result, fmt, args.min_score)
    sys.exit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
