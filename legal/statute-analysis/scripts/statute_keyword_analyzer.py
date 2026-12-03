#!/usr/bin/env python3
"""
Statute Keyword Analyzer

Scans statute or regulation text for operative keywords and classifies them
into obligations, permissions, conditions, exemptions, definitions, and
cross-references. Produces a structured map of legal requirements.

Usage:
    python statute_keyword_analyzer.py --input statute.txt
    python statute_keyword_analyzer.py --text "The controller shall implement..."
    python statute_keyword_analyzer.py --input statute.txt --format json
    python statute_keyword_analyzer.py --input statute.txt --output report.json

Exit codes: 0 no findings, 1 findings (ambiguity, untargeted override, open-textured
standard), 2 unusable input (missing, empty, or no operative legal language).
"""

import argparse
import json
import re
import sys
from collections import Counter
from typing import Any, Dict, List, Tuple


# Keyword classification patterns
KEYWORD_PATTERNS: Dict[str, List[Dict[str, Any]]] = {
    "mandatory": [
        {"pattern": r"\bshall\b(?!\s+not\b)", "keyword": "shall", "description": "Creates an obligation"},
        {"pattern": r"\bmust\b(?!\s+not\b)", "keyword": "must", "description": "Creates an obligation"},
        {"pattern": r"\bis required to\b", "keyword": "is required to", "description": "Creates an obligation"},
        {"pattern": r"\bis obliged to\b", "keyword": "is obliged to", "description": "Creates an obligation"},
    ],
    "permissive": [
        {"pattern": r"\bmay\b(?!\s+not\b)", "keyword": "may", "description": "Creates permission"},
        {"pattern": r"\bis entitled to\b", "keyword": "is entitled to", "description": "Creates an entitlement"},
        {"pattern": r"\bhas the right to\b", "keyword": "has the right to", "description": "Creates a right"},
    ],
    "prohibitive": [
        {"pattern": r"\bmay not\b", "keyword": "may not", "description": "Creates a prohibition"},
        {"pattern": r"\bshall not\b", "keyword": "shall not", "description": "Creates a prohibition"},
        {"pattern": r"\bmust not\b", "keyword": "must not", "description": "Creates a prohibition"},
        {"pattern": r"\bis prohibited\b", "keyword": "is prohibited", "description": "Creates a prohibition"},
        {"pattern": r"\bno\s+\w+\s+shall\b", "keyword": "no...shall", "description": "Negative obligation"},
    ],
    "exception": [
        {"pattern": r"\bunless\b", "keyword": "unless", "description": "Negates rule when condition met"},
        {"pattern": r"\bexcept\b", "keyword": "except", "description": "Carves out specific items"},
        {"pattern": r"\bprovided that\b", "keyword": "provided that", "description": "Adds a condition"},
        {"pattern": r"\bexempt(?:ed|ion)?\b", "keyword": "exempt/exemption", "description": "Carves out from scope"},
        {"pattern": r"\bexclud(?:e[ds]?|ing)\b", "keyword": "exclude", "description": "Removes from scope"},
    ],
    "conditional": [
        {"pattern": r"\bsubject to\b", "keyword": "subject to", "description": "Another provision modifies this"},
        {"pattern": r"\bif\b", "keyword": "if", "description": "Trigger condition"},
        {"pattern": r"\bwhere\b", "keyword": "where", "description": "Conditional clause"},
        {"pattern": r"\bupon\b", "keyword": "upon", "description": "Temporal trigger"},
        {"pattern": r"\bprovided that\b", "keyword": "provided that", "description": "Conditional requirement"},
        {"pattern": r"\bin the event\b", "keyword": "in the event", "description": "Contingency trigger"},
    ],
    "override": [
        {"pattern": r"\bnotwithstanding\b", "keyword": "notwithstanding", "description": "This prevails over conflicting provisions"},
        {"pattern": r"\bprevail[s]?\s+over\b", "keyword": "prevails over", "description": "Priority clause"},
        {"pattern": r"\bwithout prejudice to\b", "keyword": "without prejudice to", "description": "Preserves another provision's effect"},
    ],
    "definition": [
        {"pattern": r"['\u2018]\w[^'\u2019]*['\u2019]\s+means\b", "keyword": "'X' means", "description": "Exhaustive definition"},
        {"pattern": r"['\u2018]\w[^'\u2019]*['\u2019]\s+includes\b", "keyword": "'X' includes", "description": "Illustrative definition"},
        {"pattern": r"['\u2018]\w[^'\u2019]*['\u2019]\s+refers to\b", "keyword": "'X' refers to", "description": "Pointer definition"},
        {"pattern": r"\bfor the purposes of\b", "keyword": "for the purposes of", "description": "Scoped definition"},
        {"pattern": r"\bas defined in\b", "keyword": "as defined in", "description": "Cross-reference definition"},
    ],
    "conjunctive_disjunctive": [
        {"pattern": r"\band/or\b", "keyword": "and/or", "description": "Ambiguous conjunctive/disjunctive"},
        {"pattern": r"\bboth\s+\w+\s+and\b", "keyword": "both...and", "description": "Explicitly conjunctive"},
        {"pattern": r"\beither\s+\w+\s+or\b", "keyword": "either...or", "description": "Explicitly disjunctive"},
    ],
}

CROSS_REF_PATTERNS = [
    r"(?:Article|Art\.?)\s+\d+(?:\(\d+\))?(?:\([a-z]\))?",
    r"(?:Section|Sec\.?|§)\s*\d+(?:\.\d+)?(?:\([a-z]\))?",
    r"(?:Regulation|Directive)\s+\(?(?:EU|EC)\)?\s*(?:No\s*)?\d{4}/\d+",
    r"(?:paragraph|para\.?)\s+\d+(?:\([a-z]\))?",
    r"(?:Annex|Schedule|Appendix)\s+[IVXLCDM]+(?:\s+\w+)?",
    r"(?:Chapter|Title|Part)\s+[IVXLCDM\d]+",
]


def extract_sentences(text: str) -> List[str]:
    """Split text into sentences, handling common legal abbreviations."""
    # Protect common abbreviations from sentence splitting
    protected = text
    abbrevs = ["Art.", "Sec.", "No.", "para.", "e.g.", "i.e.", "et al.", "cf.", "v."]
    for abbr in abbrevs:
        protected = protected.replace(abbr, abbr.replace(".", "<DOT>"))
    # Drop section/article heading labels ("Section 1.") so they neither end a sentence nor prefix quotes
    protected = re.sub(r"(?im)^[ \t]*(?:Section|Sec\.|Article|Art\.|§)[ \t]*\d+(?:\.\d+)?[.:][ \t]*", "", protected)
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\d(\"'\u2018\u201c])", protected)
    return [s.replace("<DOT>", ".").strip() for s in sentences if s.strip()]


def find_keyword_matches(text: str) -> Dict[str, List[Dict[str, Any]]]:
    """Find all keyword matches in text, organized by classification."""
    sentences = extract_sentences(text)
    results: Dict[str, List[Dict[str, Any]]] = {}

    for category, patterns in KEYWORD_PATTERNS.items():
        matches = []
        for pat_info in patterns:
            pattern = re.compile(pat_info["pattern"], re.IGNORECASE)
            for i, sentence in enumerate(sentences):
                for match in pattern.finditer(sentence):
                    matches.append({
                        "keyword": pat_info["keyword"],
                        "description": pat_info["description"],
                        "sentence_index": i,
                        "sentence": sentence.strip(),
                        "position": match.start(),
                        "matched_text": match.group(),
                    })
        if matches:
            results[category] = matches

    return results


def find_cross_references(text: str) -> List[Dict[str, str]]:
    """Extract all cross-references from text."""
    refs = []
    sentences = extract_sentences(text)
    for i, sentence in enumerate(sentences):
        for pattern in CROSS_REF_PATTERNS:
            for match in re.finditer(pattern, sentence):
                refs.append({
                    "reference": match.group(),
                    "sentence_index": i,
                    "context": sentence.strip(),
                })
    # Deduplicate by reference text
    seen = set()
    unique_refs = []
    for ref in refs:
        key = ref["reference"]
        if key not in seen:
            seen.add(key)
            unique_refs.append(ref)
    return unique_refs


def compute_statistics(matches: Dict[str, List], cross_refs: List, text: str) -> Dict[str, Any]:
    """Compute summary statistics for the analysis."""
    sentences = extract_sentences(text)
    total_keywords = sum(len(v) for v in matches.values())
    keyword_counts: Dict[str, int] = {}
    for category, items in matches.items():
        for item in items:
            kw = item["keyword"]
            keyword_counts[kw] = keyword_counts.get(kw, 0) + 1

    # Sort by frequency
    sorted_keywords = sorted(keyword_counts.items(), key=lambda x: -x[1])

    return {
        "total_sentences": len(sentences),
        "total_keywords_found": total_keywords,
        "total_cross_references": len(cross_refs),
        "keywords_by_category": {cat: len(items) for cat, items in matches.items()},
        "keyword_frequency": dict(sorted_keywords[:20]),
        "obligation_density": round(
            matches.get("mandatory", []).__len__() / max(len(sentences), 1) * 100, 1
        ),
        "exception_density": round(
            matches.get("exception", []).__len__() / max(len(sentences), 1) * 100, 1
        ),
    }


def build_obligation_map(matches: Dict[str, List]) -> List[Dict[str, str]]:
    """Build a deduplicated map of obligations from mandatory matches."""
    obligations = []
    seen = set()
    for item in matches.get("mandatory", []):
        key = item["sentence"]
        if key not in seen:
            seen.add(key)
            obligations.append({
                "type": "obligation",
                "keyword": item["keyword"],
                "text": item["sentence"],
            })
    for item in matches.get("prohibitive", []):
        key = item["sentence"]
        if key not in seen:
            seen.add(key)
            obligations.append({
                "type": "prohibition",
                "keyword": item["keyword"],
                "text": item["sentence"],
            })
    return obligations


def build_exception_map(matches: Dict[str, List]) -> List[Dict[str, str]]:
    """Build a map of exceptions and conditions."""
    exceptions = []
    seen = set()
    for item in matches.get("exception", []):
        key = item["sentence"]
        if key not in seen:
            seen.add(key)
            exceptions.append({
                "type": "exception",
                "keyword": item["keyword"],
                "text": item["sentence"],
            })
    for item in matches.get("conditional", []):
        key = item["sentence"]
        if key not in seen:
            seen.add(key)
            exceptions.append({
                "type": "condition",
                "keyword": item["keyword"],
                "text": item["sentence"],
            })
    return exceptions


def unique_definitions(matches: Dict[str, List]) -> List[Dict[str, str]]:
    """One entry per defining sentence (the first definition keyword in it)."""
    out: Dict[str, Dict[str, str]] = {}
    for m in matches.get("definition", []):
        out.setdefault(m["sentence"], {"keyword": m["keyword"], "text": m["sentence"]})
    return list(out.values())


def format_human_report(
    matches: Dict[str, List],
    cross_refs: List,
    stats: Dict[str, Any],
    obligations: List,
    exceptions: List,
) -> str:
    """Format results as human-readable report."""
    lines = []
    lines.append("=" * 72)
    lines.append("STATUTE KEYWORD ANALYSIS REPORT")
    lines.append("=" * 72)

    lines.append("\n--- SUMMARY ---")
    lines.append(f"Total sentences analyzed: {stats['total_sentences']}")
    lines.append(f"Total operative keywords found: {stats['total_keywords_found']}")
    lines.append(f"Total cross-references found: {stats['total_cross_references']}")
    lines.append(f"Obligation density: {stats['obligation_density']}% of sentences")
    lines.append(f"Exception density: {stats['exception_density']}% of sentences")

    lines.append("\n--- KEYWORD FREQUENCY ---")
    for kw, count in stats.get("keyword_frequency", {}).items():
        lines.append(f"  {kw:25s} {count:4d}")

    lines.append("\n--- KEYWORDS BY CATEGORY ---")
    for cat, count in stats.get("keywords_by_category", {}).items():
        lines.append(f"  {cat:30s} {count:4d}")

    lines.append(f"\n--- OBLIGATIONS ({len(obligations)}) ---")
    for i, ob in enumerate(obligations, 1):
        lines.append(f"\n  [{i}] ({ob['type'].upper()}) [{ob['keyword']}]")
        lines.append(f"      {ob['text'][:200]}")

    lines.append(f"\n--- EXCEPTIONS AND CONDITIONS ({len(exceptions)}) ---")
    for i, ex in enumerate(exceptions, 1):
        lines.append(f"\n  [{i}] ({ex['type'].upper()}) [{ex['keyword']}]")
        lines.append(f"      {ex['text'][:200]}")

    lines.append(f"\n--- CROSS-REFERENCES ({len(cross_refs)}) ---")
    for ref in cross_refs:
        lines.append(f"  {ref['reference']}")

    if matches.get("conjunctive_disjunctive"):
        lines.append(f"\n--- AMBIGUITY FLAGS ({len(matches['conjunctive_disjunctive'])}) ---")
        for item in matches["conjunctive_disjunctive"]:
            lines.append(f"  [{item['keyword']}] {item['sentence'][:150]}")

    defs = unique_definitions(matches)
    if defs:
        lines.append(f"\n--- DEFINITIONS ({len(defs)}) ---")
        for item in defs:
            lines.append(f"  [{item['keyword']}] {item['text']}")

    lines.append("\n" + "=" * 72)
    return "\n".join(lines)


VAGUE_TERMS = ["appropriate", "reasonable", "adequate", "undue", "as soon as practicable",
               "necessary", "proportionate", "significant", "promptly"]


def build_findings(matches: Dict[str, List]) -> List[Dict[str, str]]:
    """Findings the reader must resolve. All rules are drafting heuristics, not case law."""
    findings: List[Dict[str, str]] = []
    seen = set()

    def add(rule, quote, fix, kw):
        key = (rule, quote, kw)
        if key not in seen:
            seen.add(key)
            findings.append({"rule": rule, "keyword": kw, "quote": quote[:300], "fix": fix})

    for m in matches.get("conjunctive_disjunctive", []):
        if m["keyword"] == "and/or":
            add("ambiguous-conjunction",
                m["sentence"],
                "Resolve 'and/or': read the whole act and its recitals, then record whether ALL items "
                "are required (read 'and') or ANY one suffices (read 'or'); flag for counsel if the text does not settle it.",
                "and/or")
    for m in matches.get("override", []):
        if m["keyword"] == "notwithstanding":
            has_ref = any(re.search(p, m["sentence"]) for p in CROSS_REF_PATTERNS)
            if not has_ref:
                add("override-without-target", m["sentence"],
                    "Name the provision this 'notwithstanding' displaces: search the act for the "
                    "conflicting provision and record it beside this clause.", "notwithstanding")
    op_sentences = {m["sentence"]: m for cat in ("mandatory", "prohibitive") for m in matches.get(cat, [])}
    for sentence, m in op_sentences.items():
        low = sentence.lower()
        for term in VAGUE_TERMS:
            if re.search(r"\b" + re.escape(term) + r"\b", low):
                add("open-textured-standard", sentence,
                    f"'{term}' is not defined in this text: look for a definition, implementing regulation or "
                    "agency guidance, and record the concrete threshold you will apply.", term)
    return findings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Analyze statute text for operative keywords and classify obligations. "
                    "Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="Path to statute text file")
    parser.add_argument("--input", "-i", type=str, help="Path to statute text file")
    parser.add_argument("--text", "-t", type=str, help="Inline statute text to analyze")
    parser.add_argument("--output", "-o", type=str, help="Also save the JSON result to this path")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    return parser


def fail(msg: str) -> None:
    print(f"BLOCKED: {msg}")
    sys.exit(2)


def main() -> None:
    args = build_parser().parse_args()
    path = args.input or args.input_pos
    if not path and args.text is None:
        fail("no input; give a file path, --input or --text")
    try:
        if path:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
        else:
            text = args.text
    except FileNotFoundError:
        fail(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as e:
        fail(f"cannot read {path}: {e}")

    if not text.strip():
        fail("input is empty")

    matches = find_keyword_matches(text)
    cross_refs = find_cross_references(text)
    operative = sum(len(matches.get(c, [])) for c in ("mandatory", "permissive", "prohibitive"))
    if operative == 0:
        fail("no operative legal language found (shall / must / may / shall not / is prohibited); "
             "this does not look like statutory text")
    stats = compute_statistics(matches, cross_refs, text)
    obligations = build_obligation_map(matches)
    exceptions = build_exception_map(matches)
    findings = build_findings(matches)

    result = {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
        "read": {"characters": len(text), "sentences": stats["total_sentences"]},
        "statistics": stats,
        "findings": findings,
        "obligations": obligations,
        "exceptions_and_conditions": exceptions,
        "cross_references": cross_refs,
        "definitions": unique_definitions(matches),
        "overrides": [{"keyword": m["keyword"], "text": m["sentence"]} for m in matches.get("override", [])],
        "next_actions": [f["fix"] for f in findings[:3]],
    }

    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=2, ensure_ascii=False)
        except OSError as e:
            fail(f"cannot write {args.output}: {e}")

    if args.format == "json" or args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_human_report(matches, cross_refs, stats, obligations, exceptions))
        print("\n--- FINDINGS ---")
        for i, f in enumerate(findings, 1):
            print(f"  [{i}] {f['rule']} [{f['keyword']}]")
            print(f"      Quote: {f['quote'][:200]}")
            print(f"      Fix:   {f['fix']}")
        if findings:
            print("\n--- NEXT ACTIONS (max 3) ---")
            for i, f in enumerate(findings[:3], 1):
                print(f"  {i}. {f['rule']}: {f['fix']}")
        print(f"\n{result['verdict']}  (read {len(text)} characters, {stats['total_sentences']} sentences)")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
