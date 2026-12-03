#!/usr/bin/env python3
"""
Legal Quality Scorer

Scores legal document quality across 6 verification categories: Factual
Accuracy, Legal Authority Citations, Arithmetic Validation, Source
Verification, Speculation Detection, and Disclaimer Adequacy. Calculates
composite quality score and distribution readiness.

The score is a pattern-based screen. It does not check any citation against an
official source, so a high score means "no red flags found", not "verified".
Categories with nothing to assess (for example arithmetic in a text with no
numbers) are reported as n/a and left out of the weighted score.

Usage:
    python3 legal_quality_scorer.py document.txt
    python3 legal_quality_scorer.py document.txt --format json
    python3 legal_quality_scorer.py document.txt --verbose
    python3 legal_quality_scorer.py document.txt --output assessment.json

Exit codes: 0 distribution ready (score 4+/5, no CRITICAL), 1 not ready,
2 unusable input.
"""

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Tuple


# Scoring weights for each category
CATEGORY_WEIGHTS = {
    "factual_accuracy": 0.25,
    "legal_authority": 0.25,
    "arithmetic": 0.15,
    "source_verification": 0.15,
    "speculation_control": 0.10,
    "disclaimer_adequacy": 0.10,
}

QUALITY_RATINGS = {
    5: {"label": "Distribution Ready", "description": "Safe to distribute. Zero CRITICAL/HIGH issues."},
    4: {"label": "Minor Revisions", "description": "Safe after small fixes. Zero CRITICAL, 1-2 HIGH."},
    3: {"label": "Moderate Revisions", "description": "Needs work before distribution. 3+ HIGH issues."},
    2: {"label": "Major Revisions", "description": "Not safe to distribute. 1+ CRITICAL issues."},
    1: {"label": "Not Distribution Ready", "description": "Requires complete rework. Multiple CRITICAL."},
}

# Pattern sets for scoring
CITATION_PATTERN = re.compile(
    r"(?:Article|Art\.?|Section|Sec\.?|§)\s*\d+(?:\(\d+\))?(?:\([a-z]\))?",
    re.IGNORECASE,
)

SPECIFIC_CITATION_PATTERN = re.compile(
    r"(?:Regulation|Directive)\s+\(?(?:EU|EC)\)?\s*(?:No\.?\s*)?\d{4}/\d+|"
    r"\d+\s+(?:C\.?F\.?R\.?|U\.?S\.?C\.?)\s+(?:§\s*)?\d+",
    re.IGNORECASE,
)

DATE_PATTERN = re.compile(
    r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?\s+\d{4})\b",
    re.IGNORECASE,
)

NUMBER_PATTERN = re.compile(
    r"(?:EUR|USD|GBP)?\s*[€$£]?\s*\d[\d,]*(?:\.\d+)?\s*"
    r"(?:million|billion|thousand|%|percent|days?|months?|years?|hours?)?\b",
    re.IGNORECASE,
)

SPECULATION_PATTERNS = [
    re.compile(r"\b(?:will\s+likely|is\s+likely\s+to|probably|may\s+well)\b", re.I),
    re.compile(r"\b(?:it\s+is\s+(?:expected|anticipated|believed))\b", re.I),
    re.compile(r"\b(?:should\s+be\s+(?:interpreted|understood))\b", re.I),
    re.compile(r"\b(?:in\s+(?:our|my)\s+(?:view|opinion|assessment))\b", re.I),
    re.compile(r"\b(?:courts?\s+(?:will|would|might|could)\s+(?:likely|probably))\b", re.I),
]

CERTAINTY_PATTERNS = [
    re.compile(r"\b(?:certainly|definitely|undoubtedly|clearly|obviously|always|never)\b", re.I),
    re.compile(r"\b(?:there\s+is\s+no\s+doubt)\b", re.I),
    re.compile(r"\b(?:it\s+is\s+(?:certain|clear|obvious|evident))\b", re.I),
]

HEDGING_PATTERNS = [
    re.compile(r"\b(?:may|might|could|potentially|possibly|arguably)\b", re.I),
    re.compile(r"\b(?:it\s+(?:appears|seems)\s+(?:that|to))\b", re.I),
    re.compile(r"\b(?:subject\s+to\s+(?:interpretation|debate))\b", re.I),
]

DISCLAIMER_CHECKS = {
    "not_legal_advice": re.compile(
        r"(?:not\s+(?:constitute|intended\s+as)\s+legal\s+advice|"
        r"for\s+informational\s+purposes\s+only)", re.I
    ),
    "jurisdiction_limitation": re.compile(
        r"(?:jurisdiction|applicable\s+(?:in|to)|"
        r"may\s+(?:vary|differ)\s+(?:by|across)\s+jurisdiction)", re.I
    ),
    "date_of_preparation": re.compile(
        r"(?:as\s+of|prepared\s+(?:on|as\s+of)|current\s+as\s+of|"
        r"last\s+(?:updated|reviewed))", re.I
    ),
    "professional_consultation": re.compile(
        r"(?:consult\s+(?:a\s+)?(?:qualified\s+)?(?:legal\s+)?(?:counsel|lawyer|attorney|professional)|"
        r"seek\s+(?:legal\s+)?(?:advice|counsel))", re.I
    ),
    "ai_generated_disclosure": re.compile(
        r"(?:ai[- ]generated|generated\s+(?:by|using)\s+ai|"
        r"artificial\s+intelligence|assisted\s+by\s+ai|ai[- ]assisted|with\s+ai\s+assistance)", re.I
    ),
    "accuracy_limitations": re.compile(
        r"(?:accuracy\s+(?:not\s+)?guaranteed|verify\s+(?:independently|against)|"
        r"no\s+(?:warranty|guarantee))", re.I
    ),
}

INSTRUMENT_NAME = re.compile(
    r"\b(?:GDPR|AI\s+Act|NIS\s*2|DORA|CCPA|HIPAA|[A-Z][A-Za-z]+\s+Act|Directive|Regulation)\b"
)
DEFINITIVE_CLAIM = re.compile(
    r"(?:the\s+law\s+(?:requires|mandates|prohibits))|"
    r"(?:(?:companies|organizations|entities|controllers|processors)\s+(?:must|shall|are\s+required))",
    re.I,
)

OUTDATED_REF = re.compile(
    r"Directive\s+95/46|Data\s+Protection\s+Directive|Safe\s+Harbor|"
    r"(?:repealed|superseded|no\s+longer\s+in\s+(?:force|effect))", re.I)

# High-subsection article pattern (hallucination indicator)
HIGH_SUBSECTION = re.compile(r"(?:Article|Art\.?)\s+\d+\(([7-9]|\d{2,})\)", re.I)

# Guidance-as-law pattern
GUIDANCE_AS_LAW = re.compile(
    r"(?:(?:ENISA|EDPB|CNIL|ICO|FTC|NIST)\s+(?:requires?|mandates?|obligates?))|"
    r"(?:guidance|recommendation|guideline|best\s+practice)\s+(?:requires?|mandates?|must)",
    re.I,
)


def extract_sentences(text: str) -> List[str]:
    """Split into sentences."""
    abbrevs = ["Art.", "Sec.", "No.", "para.", "e.g.", "i.e.", "et al.", "cf.", "v."]
    protected = text
    for abbr in abbrevs:
        protected = protected.replace(abbr, abbr.replace(".", "<DOT>"))
    sentences = re.split(r'(?<=[.!?])\s+', protected)
    return [s.replace("<DOT>", ".").strip() for s in sentences if s.strip()]


def fnd(severity, category, quote, detail, fix):
    return {"severity": severity, "category": category, "quote": quote[:120],
            "detail": detail, "fix": fix}


def score_factual_accuracy(text: str, sentences: List[str]):
    """Returns (score or None, findings). None = nothing to assess."""
    findings = []
    deductions = 0.0
    has_evidence = bool(CITATION_PATTERN.search(text) or DATE_PATTERN.search(text))

    for m in HIGH_SUBSECTION.finditer(text):
        findings.append(fnd("MODERATE", "factual_accuracy", m.group(),
                            "Paragraph number above 6 is unusual (internal heuristic)",
                            f"Open the article on the official source and confirm {m.group()} exists; cite the real paragraph."))
        deductions += 0.5
    for m in GUIDANCE_AS_LAW.finditer(text):
        findings.append(fnd("HIGH", "factual_accuracy", m.group(),
                            "Non-binding guidance stated as a requirement",
                            "Reword as 'recommends' unless a binding article makes it mandatory; cite that article."))
        deductions += 1
    for m in OUTDATED_REF.finditer(text):
        findings.append(fnd("HIGH", "factual_accuracy", m.group(),
                            "Reference to a repealed or superseded instrument",
                            "Check its status; replace it with the successor (e.g. GDPR for Directive 95/46) or state the repeal."))
        deductions += 1
    for sent in sentences:
        for p in CERTAINTY_PATTERNS:
            mm = p.search(sent)
            if mm:
                findings.append(fnd("MODERATE", "factual_accuracy", sent,
                                    f"Absolute wording \"{mm.group()}\"",
                                    f"Delete \"{mm.group()}\" or cite the provision that makes the statement absolute."))
                deductions += 0.5
                break
    if not has_evidence and not findings:
        return None, findings
    return max(1, min(5, round(5 - deductions))), findings


def score_legal_authority(text: str, sentences: List[str]):
    findings = []
    citations = CITATION_PATTERN.findall(text)
    specific = SPECIFIC_CITATION_PATTERN.findall(text)
    named = INSTRUMENT_NAME.findall(text)
    word_count = len(text.split())

    if not citations and not specific:
        findings.append(fnd("CRITICAL", "legal_authority", f"({word_count} words, 0 citations)",
                            "No legal citations found",
                            "Add the article, section or regulation number behind each legal claim."))
        return 1, findings
    if len(citations) / max(word_count / 500, 1) < 0.5 and word_count > 500:
        findings.append(fnd("HIGH", "legal_authority", f"({len(citations)} citations in {word_count} words)",
                            "Fewer than 0.5 citations per 500 words (internal heuristic)",
                            "Add a citation to each paragraph that states what the law requires."))
    if not specific and not named:
        findings.append(fnd("MODERATE", "legal_authority", citations[0] if citations else "",
                            "Article or section numbers appear without naming the instrument",
                            "Name the instrument next to each citation, e.g. 'Article 33 GDPR' or 'Regulation (EU) 2016/679'."))
    ded = sum({"CRITICAL": 3, "HIGH": 1.5, "MODERATE": 0.5}.get(f["severity"], 0) for f in findings)
    return max(1, min(5, round(5 - ded))), findings


def score_arithmetic(text: str, sentences: List[str]):
    findings = []
    timeline = re.compile(r"(\d+)\s+(?:days?|months?|years?)\s+(?:from|after|before|until)\s+", re.I)
    pct = re.compile(r"(\d+(?:\.\d+)?)\s*%\s*of\s+", re.I)
    for m in timeline.finditer(text):
        findings.append(fnd("MODERATE", "arithmetic", m.group().strip(),
                            "Interval needs an independent recount",
                            "Count it on a calendar and write the resulting date beside the interval."))
    for m in pct.finditer(text):
        findings.append(fnd("LOW", "arithmetic", m.group().strip(),
                            "Percentage needs recalculation",
                            "Recompute from the base figure and state the result in the text."))
    if not re.search(r"\d", text):
        return None, findings
    mod = sum(1 for f in findings if f["severity"] == "MODERATE")
    score = 3 if mod > 3 else 4 if mod > 0 else 5
    return score, findings


def score_source_verification(text: str, sentences: List[str]):
    findings = []
    claims = 0
    unsourced = 0
    for sent in sentences:
        if DEFINITIVE_CLAIM.search(sent):
            claims += 1
            if not CITATION_PATTERN.search(sent) and not SPECIFIC_CITATION_PATTERN.search(sent) \
                    and not INSTRUMENT_NAME.search(sent):
                unsourced += 1
                if unsourced <= 5:
                    findings.append(fnd("MODERATE", "source_verification", sent,
                                        "Legal claim without a citation",
                                        "Append the article or section that imposes this duty."))
    if unsourced > 5:
        findings.append(fnd("HIGH", "source_verification", f"({unsourced} unsourced claims)",
                            "More than 5 legal claims without citations",
                            "Add a citation to every sentence that says what the law requires."))
    if claims == 0:
        return None, findings
    return max(1, min(5, round(5 - unsourced * 0.3))), findings


def score_speculation(text: str, sentences: List[str]):
    findings = []
    spec = 0
    for sent in sentences:
        hit = next((p.search(sent) for p in SPECULATION_PATTERNS if p.search(sent)), None)
        if hit:
            spec += 1
            findings.append(fnd("MODERATE", "speculation_control", sent,
                                f"Speculative wording \"{hit.group()}\"",
                                "Label it as opinion with its basis, or replace it with the provision that settles the point."))
            if any(c.search(sent) for c in CERTAINTY_PATTERNS):
                findings.append(fnd("HIGH", "speculation_control", sent,
                                    "Prediction stated with false certainty",
                                    "Remove the certainty word or the prediction."))
    ratio = spec / max(len(sentences), 1)
    if ratio > 0.3:
        findings.append(fnd("HIGH", "speculation_control", f"({spec} of {len(sentences)} sentences)",
                            "Over 30% of sentences are speculative (internal heuristic)",
                            "Replace speculation with cited rules or mark it as opinion."))
    high = sum(1 for f in findings if f["severity"] == "HIGH")
    score = 2 if high >= 2 else 3 if high == 1 else 4 if ratio > 0.15 else 5
    return score, findings


DISCLAIMER_FIX = {
    "not_legal_advice": "Add: 'For informational purposes only; this does not constitute legal advice.'",
    "jurisdiction_limitation": "Add: 'Covers <jurisdiction(s)> only; rules may differ by jurisdiction.'",
    "date_of_preparation": "Add: 'Current as of <DD Month YYYY>.'",
    "professional_consultation": "Add: 'Consult qualified legal counsel before acting.'",
    "ai_generated_disclosure": "Add: 'Prepared with AI assistance (AI-generated).'",
    "accuracy_limitations": "Add: 'Verify independently against the official text; no guarantee of accuracy.'",
}


def score_disclaimers(text: str):
    findings = []
    present = 0
    for name, pattern in DISCLAIMER_CHECKS.items():
        if pattern.search(text):
            present += 1
        else:
            sev = "HIGH" if name in ("not_legal_advice", "professional_consultation") else "MODERATE"
            findings.append(fnd(sev, "disclaimer_adequacy", "(absent from the document)",
                                f"Missing disclaimer: {name.replace('_', ' ')}", DISCLAIMER_FIX[name]))
    score = 5 if present >= 5 else max(1, present)
    return score, findings


def calculate_composite_score(category_scores: Dict[str, Any]) -> Tuple[int, float]:
    used = {c: s for c, s in category_scores.items() if s is not None}
    total_w = sum(CATEGORY_WEIGHTS[c] for c in used)
    weighted = sum(s * CATEGORY_WEIGHTS[c] for c, s in used.items()) / total_w
    return max(1, min(5, round(weighted))), round(weighted, 2)


def format_human_report(result: Dict[str, Any], verbose: bool = False) -> str:
    lines = []
    st = result["statistics"]
    lines.append(f"Read: {st['word_count']} words, {st['sentence_count']} sentences")
    lines.append("Pattern screen only: no citation was checked against an official source.")
    lines.append(f"Quality score: {result['composite_score']}/5 ({result['rating']}), weighted {result['weighted_score']}")
    lines.append("\nCategory scores:")
    for cat, score in result["category_scores"].items():
        label = cat.replace("_", " ").title()
        shown = "n/a (nothing to assess)" if score is None else f"{score}/5"
        lines.append(f"  {label:22s} {shown}  (weight {CATEGORY_WEIGHTS[cat]:.0%})")
    sev = result["severity_summary"]
    lines.append(f"\nFindings: CRITICAL {sev['CRITICAL']}  HIGH {sev['HIGH']}  MODERATE {sev['MODERATE']}  LOW {sev['LOW']}")
    shown = result["findings"] if (verbose or not result["distribution_ready"]) else []
    for f in shown:
        lines.append(f"\n[{f['severity']}] {f['category']}: \"{f['quote']}\"")
        lines.append(f"  {f['detail']}")
        lines.append(f"  Fix: {f['fix']}")
    if result["next_actions"]:
        lines.append("\nNext actions:")
        for i, a in enumerate(result["next_actions"], 1):
            lines.append(f"  {i}. {a}")
    lines.append("\n" + result["verdict"])
    return "\n".join(lines)


def fail(msg: str) -> None:
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


class OneLineParser(argparse.ArgumentParser):
    """Argument errors print one BLOCKED line and exit 2 (no usage block)."""

    def error(self, message):
        fail(f"bad arguments: {message}")


def looks_like_garbage(text: str) -> bool:
    """True for encoded or random blobs that are not prose (base64, hex, binary-ish)."""
    tokens = text.split()
    if not tokens:
        return True
    long_tokens = sum(1 for t in tokens if len(t) > 30)
    if long_tokens / len(tokens) > 0.3:
        return True
    letters = sum(c.isalpha() or c.isspace() for c in text)
    return letters / len(text) < 0.6


def main() -> None:
    parser = OneLineParser(
        description="Score legal document quality across 6 categories (pattern screen, nothing is "
                    "verified against official sources). Exit 0 distribution ready, 1 not ready, 2 unusable input."
    )
    parser.add_argument("input_pos", nargs="?", metavar="FILE", help="Path to the legal document ('-' for stdin)")
    parser.add_argument("--input", "-i", type=str, help="Path to the legal document (same as FILE)")
    parser.add_argument("--text", "-t", type=str, help="Inline legal text")
    parser.add_argument("--output", "-o", type=str, help="Also save the JSON assessment to this path")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show every finding even when ready")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input_pos or args.input
    if args.text is None and not path:
        fail("no input: pass a file, --input FILE or --text TEXT")
    try:
        if args.text is not None:
            text = args.text
        elif path == "-":
            text = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8") as f:
                text = f.read()
    except FileNotFoundError:
        fail(f"file not found: {path}")
    except (UnicodeDecodeError, OSError) as e:
        fail(f"cannot read input as UTF-8 text ({type(e).__name__})")
    if not text.strip():
        fail("input is empty")

    if looks_like_garbage(text):
        fail("input does not look like prose (encoded or random data); nothing to score")
    sentences = extract_sentences(text)
    legal_signal = (CITATION_PATTERN.search(text) or SPECIFIC_CITATION_PATTERN.search(text)
                    or INSTRUMENT_NAME.search(text) or DEFINITIVE_CLAIM.search(text) or DATE_PATTERN.search(text))
    if not legal_signal:
        fail("no legal citations, instruments, legal claims or dates found; nothing to score "
             "(is this a legal text?)")

    fa = score_factual_accuracy(text, sentences)
    la = score_legal_authority(text, sentences)
    ar = score_arithmetic(text, sentences)
    sv = score_source_verification(text, sentences)
    sp = score_speculation(text, sentences)
    di = score_disclaimers(text)
    category_scores = {
        "factual_accuracy": fa[0], "legal_authority": la[0], "arithmetic": ar[0],
        "source_verification": sv[0], "speculation_control": sp[0], "disclaimer_adequacy": di[0],
    }
    all_findings: List[Dict] = fa[1] + la[1] + ar[1] + sv[1] + sp[1] + di[1]
    order = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "LOW": 3}
    all_findings.sort(key=lambda x: order.get(x["severity"], 4))

    composite, weighted = calculate_composite_score(category_scores)
    sev = {k: 0 for k in order}
    for f in all_findings:
        sev[f["severity"]] += 1
    # Caps from the SKILL.md rubric: CRITICAL -> 2, 3+ HIGH -> 3, any HIGH -> 4
    if sev["CRITICAL"] > 0:
        composite = min(composite, 2)
    elif sev["HIGH"] >= 3:
        composite = min(composite, 3)
    elif sev["HIGH"] >= 1:
        composite = min(composite, 4)
    # A HIGH disclaimer gap (no "not legal advice" / "consult counsel") blocks distribution:
    # disclaimers are the only category assessed on every input, so a document without them
    # must not pass on the strength of categories that were n/a.
    if any(f["severity"] == "HIGH" and f["category"] == "disclaimer_adequacy" for f in all_findings):
        composite = min(composite, 3)
    ready = composite >= 4 and sev["CRITICAL"] == 0

    next_actions = []
    for f in all_findings:
        a = f"[{f['severity']}] {f['quote']}: {f['fix']}"
        if a not in next_actions:
            next_actions.append(a)
        if len(next_actions) == 3:
            break
    n = len(all_findings)
    if ready:
        verdict = f"PASS: score {composite}/5, no CRITICAL findings ({n} minor findings); still verify citations manually"
    else:
        verdict = f"FIX {n} issues: score {composite}/5 is below the 4/5 distribution gate"

    result = {
        "verdict": verdict,
        "composite_score": composite,
        "weighted_score": weighted,
        "rating": QUALITY_RATINGS[composite]["label"],
        "distribution_ready": ready,
        "category_scores": category_scores,
        "severity_summary": sev,
        "findings": all_findings,
        "next_actions": next_actions,
        "statistics": {"word_count": len(text.split()), "sentence_count": len(sentences),
                       "total_findings": n},
        "limitations": "Pattern screen; citations are not checked against official sources.",
    }
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
    if fmt == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_human_report(result, verbose=args.verbose))
    sys.exit(0 if ready else 1)


if __name__ == "__main__":
    main()
