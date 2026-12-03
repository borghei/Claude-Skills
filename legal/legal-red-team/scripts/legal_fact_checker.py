#!/usr/bin/env python3
"""
Legal Fact Checker

Scans legal text for verifiable claims: article/section references, dates,
numerical values, monetary amounts, entity names. Cross-references article
numbering against known statute structures. Flags potential hallucination
patterns. Outputs a verification report with confidence levels.

This is a pattern scan, not a source check: it never contacts an official
source. Every citation it lists still has to be looked up by a person.

Usage:
    python3 legal_fact_checker.py document.txt
    python3 legal_fact_checker.py --text "Under GDPR Article 83(5), fines..."
    python3 legal_fact_checker.py document.txt --format json
    python3 legal_fact_checker.py document.txt --output report.json

Exit codes: 0 no findings, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Optional, Tuple


# Known statute structures for cross-referencing
KNOWN_STATUTES: Dict[str, Dict[str, Any]] = {
    "GDPR": {
        "full_name": "Regulation (EU) 2016/679",
        "max_article": 99,
        "key_articles": {
            5: "Principles", 6: "Lawful basis", 7: "Consent", 9: "Special categories",
            12: "Transparency", 13: "Info at collection", 14: "Info not from data subject",
            15: "Right of access", 16: "Rectification", 17: "Erasure",
            20: "Portability", 21: "Object", 22: "Automated decisions",
            25: "Data protection by design", 28: "Processor", 30: "Records",
            32: "Security", 33: "Breach notification authority", 34: "Breach notification data subject",
            35: "DPIA", 37: "DPO designation", 44: "Transfer principles",
            83: "Fines", 99: "Entry into force",
        },
        "patterns": [r"\bGDPR\b", r"\bRegulation\s*\(?EU\)?\s*2016/679\b"],
    },
    "EU_AI_ACT": {
        "full_name": "Regulation (EU) 2024/1689",
        "max_article": 113,
        "key_articles": {
            3: "Definitions", 5: "Prohibited practices", 6: "Classification rules",
            9: "Risk management", 10: "Data governance", 11: "Technical documentation",
            13: "Transparency", 14: "Human oversight", 15: "Accuracy/robustness",
            50: "Transparency obligations",
            51: "GPAI systemic-risk classification", 52: "Classification procedure", 53: "GPAI provider obligations", 56: "Codes of practice", 72: "Post-market monitoring",
            83: "Formal non-compliance", 99: "Penalties", 113: "Entry into force",
        },
        "patterns": [r"\bAI\s+Act\b", r"\bRegulation\s*\(?EU\)?\s*2024/1689\b"],
    },
    "NIS2": {
        "full_name": "Directive (EU) 2022/2555",
        "max_article": 46,
        "key_articles": {
            6: "Definitions", 7: "National strategy", 21: "Risk management measures",
            23: "Reporting obligations", 26: "Jurisdiction", 34: "Administrative fines",
        },
        "patterns": [r"\bNIS\s*2\b", r"\bDirective\s*\(?EU\)?\s*2022/2555\b"],
    },
    "DORA": {
        "full_name": "Regulation (EU) 2022/2554",
        "max_article": 64,
        "key_articles": {
            3: "Definitions", 5: "Governance", 6: "ICT risk framework",
            17: "ICT incident management process", 24: "Testing", 28: "Third-party risk",
        },
        "patterns": [r"\bDORA\b", r"\bRegulation\s*\(?EU\)?\s*2022/2554\b"],
    },
}

# Citation extraction patterns
CITATION_PATTERNS = [
    ("eu_article", re.compile(
        r"(?:Article|Art\.?)\s+(\d+)(?:\((\d+)\))?(?:\(([a-z])\))?"
    )),
    ("us_section", re.compile(
        r"(?:Section|Sec\.?|§)\s*(\d+(?:\.\d+)?)(?:\(([a-z0-9]+)\))?"
    )),
    ("eu_regulation", re.compile(
        r"(?:Regulation|Directive)\s+\(?(?:EU|EC)\)?\s*(?:No\.?\s*)?(\d{4})/(\d+)"
    )),
    ("us_cfr", re.compile(
        r"(\d+)\s+(?:C\.?F\.?R\.?)\s+(?:§\s*)?(\d+(?:\.\d+)?)"
    )),
    ("us_usc", re.compile(
        r"(\d+)\s+U\.?S\.?C\.?\s+(?:§\s*)?(\d+)"
    )),
    ("recital", re.compile(
        r"(?:Recital|recital)\s+\(?(\d+)\)?"
    )),
    ("annex", re.compile(
        r"(?:Annex|Schedule|Appendix)\s+([IVXLCDM]+|\d+)"
    )),
]

# Date extraction
DATE_PATTERN = re.compile(
    r"\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}[/-]\d{1,2}[/-]\d{1,2}|"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2},?\s+\d{4}|\d{1,2}\s+"
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{4})\b",
    re.IGNORECASE,
)

# Monetary amounts
MONEY_PATTERN = re.compile(
    r"(?:EUR|USD|GBP)?\s*[€$£]?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*"
    r"(?:million|billion|thousand|[MBK])?\s*(?:EUR|USD|GBP)?",
    re.IGNORECASE,
)

# Hallucination flag patterns
HALLUCINATION_FLAGS = [
    {
        "id": "H1",
        "name": "Plausible but suspicious article number",
        "pattern": re.compile(r"(?:Article|Art\.?)\s+(\d+)\((\d+)\)", re.IGNORECASE),
        "check": "high_subsection",
        "description": "Article with high subsection number (>6) may not exist",
    },
    {
        "id": "H2",
        "name": "Confident implementation date",
        "pattern": re.compile(
            r"(?:will\s+(?:apply|enter\s+into\s+force|become\s+applicable)|effective|deadline)\s+"
            r"(?:from|on|by)\s+\d{1,2}\s+\w+\s+\d{4}",
            re.IGNORECASE,
        ),
        "check": "date_confidence",
        "description": "Specific implementation date stated with high confidence -- verify against official timeline",
    },
    {
        "id": "H3",
        "name": "Guidance stated as requirement",
        "pattern": re.compile(
            r"(?:(?:ENISA|EDPB|CNIL|ICO|FTC|NIST)\s+(?:requires?|mandates?|obligates?))|"
            r"(?:guidance|recommendation|guideline|best\s+practice)\s+(?:requires?|mandates?|must)",
            re.IGNORECASE,
        ),
        "check": "guidance_as_law",
        "description": "Non-binding guidance or recommendations stated as binding legal requirements",
    },
    {
        "id": "H4",
        "name": "Outdated reference indicator",
        "pattern": re.compile(
            r"(?:Directive\s+95/46|Data\s+Protection\s+Directive|Safe\s+Harbor)|"
            r"(?:repealed|superseded|replaced\s+by|no\s+longer\s+in\s+(?:force|effect))",
            re.IGNORECASE,
        ),
        "check": "outdated_ref",
        "description": "Reference to potentially repealed or superseded legal instrument",
    },
    {
        "id": "H5",
        "name": "Arithmetic in timeline",
        "pattern": re.compile(
            r"(\d+)\s+(?:days?|months?|years?)\s+(?:from|after|before|until)\s+",
            re.IGNORECASE,
        ),
        "check": "timeline_arithmetic",
        "description": "Timeline calculation that should be independently verified",
    },
]

# Speculation language patterns
SPECULATION_PATTERNS = [
    (re.compile(r"\b(?:will\s+likely|is\s+likely\s+to|probably|may\s+well)\b", re.I), "prediction"),
    (re.compile(r"\b(?:it\s+is\s+(?:expected|anticipated|believed))\b", re.I), "expectation"),
    (re.compile(r"\b(?:should\s+be\s+(?:interpreted|understood|read))\b", re.I), "interpretation"),
    (re.compile(r"\b(?:in\s+(?:our|my)\s+(?:view|opinion|assessment))\b", re.I), "opinion"),
    (re.compile(r"\b(?:courts?\s+(?:will|would|might|could)\s+(?:likely|probably))\b", re.I), "judicial_prediction"),
]


def extract_sentences(text: str) -> List[str]:
    """Split text into sentences."""
    abbrevs = ["Art.", "Sec.", "No.", "para.", "e.g.", "i.e.", "et al.", "cf.", "v.", "Ltd.", "Inc."]
    protected = text
    for abbr in abbrevs:
        protected = protected.replace(abbr, abbr.replace(".", "<DOT>"))
    sentences = re.split(r'(?<=[.!?])\s+', protected)
    return [s.replace("<DOT>", ".").strip() for s in sentences if s.strip()]


def identify_statutes(text: str) -> List[str]:
    """Identify which known statutes are referenced in the text."""
    found = []
    for statute_key, info in KNOWN_STATUTES.items():
        for pat in info["patterns"]:
            if re.search(pat, text, re.IGNORECASE):
                found.append(statute_key)
                break
    return found


def extract_citations(text: str) -> List[Dict[str, Any]]:
    """Extract all legal citations from text."""
    citations = []
    sentences = extract_sentences(text)
    for sent in sentences:
        for cit_type, pattern in CITATION_PATTERNS:
            for m in pattern.finditer(sent):
                citation = {
                    "type": cit_type,
                    "full_match": m.group(),
                    "groups": [g for g in m.groups() if g is not None],
                    "raw_groups": m.groups(),
                    "sentence": sent,
                    "context": sent.strip()[:200],
                    "verification_status": "unverified",
                    "flags": [],
                }
                citations.append(citation)
    return citations


def statutes_in(text: str) -> List[str]:
    return identify_statutes(text)


def validate_citations(citations: List[Dict], doc_statutes: List[str]) -> List[Dict]:
    """Validate EU article citations against the statute named in the same sentence
    (or the only statute named in the document). Never against an unrelated one."""
    for c in citations:
        if c["type"] != "eu_article":
            continue
        article, sub, _letter = c["raw_groups"]
        article = int(article)
        sub_n = int(sub) if sub else None
        sentence_statutes = statutes_in(c["sentence"])
        candidates = sentence_statutes or (doc_statutes if len(doc_statutes) == 1 else [])
        if not candidates:
            c["verification_status"] = "unattributed"
            c["note"] = "No known instrument (GDPR, AI Act, NIS2, DORA) named near this citation; range not checked."
            continue
        c["instruments"] = [KNOWN_STATUTES[k]["full_name"] for k in candidates]
        if all(article > KNOWN_STATUTES[k]["max_article"] for k in candidates):
            k = candidates[0]
            info = KNOWN_STATUTES[k]
            c["flags"].append({
                "severity": "CRITICAL",
                "rule": "article-out-of-range",
                "quote": c["full_match"],
                "message": f"Article {article} does not exist: {info['full_name']} ends at Article {info['max_article']}.",
                "fix": f"Find the intended provision on EUR-Lex and correct the number. "
                       f"Known topics: " + ", ".join(f"Art. {n} {t}" for n, t in list(info["key_articles"].items())[:6]) + ".",
                "basis": f"article count of {info['full_name']} (Official Journal text)",
            })
            c["verification_status"] = "likely_invalid"
        else:
            for k in candidates:
                topics = KNOWN_STATUTES[k]["key_articles"]
                if article in topics:
                    c["verification_status"] = "plausible"
                    c["known_topic"] = topics[article]
                    break
            else:
                c["verification_status"] = "unverified"
        if sub_n and sub_n > 6:
            c["flags"].append({
                "severity": "MODERATE",
                "rule": "high-subsection",
                "quote": c["full_match"],
                "message": f"Paragraph ({sub_n}) is unusually high; most articles have fewer than 7 paragraphs (internal heuristic).",
                "fix": f"Open {c['full_match'].split('(')[0].strip()} on EUR-Lex and confirm paragraph ({sub_n}) exists; cite the paragraph that does.",
                "basis": "internal heuristic",
            })
    return citations


HALLUCINATION_FIX = {
    "H1": "Open the article on EUR-Lex and confirm this paragraph exists; cite the correct one.",
    "H2": "Confirm the date in the Official Journal or the instrument's final provisions and cite the article it comes from.",
    "H3": "Reword as 'X recommends ...' unless a binding article makes it mandatory, and cite that article.",
    "H4": "Check whether the instrument is still in force; replace it with its successor (e.g. GDPR for Directive 95/46) or state the repeal.",
    "H5": "Recount with a calendar from the stated start date and write the resulting date next to the interval.",
}


def check_hallucination_patterns(text: str) -> List[Dict[str, Any]]:
    """Check for known AI hallucination patterns."""
    flags = []
    for sent in extract_sentences(text):
        for h in HALLUCINATION_FLAGS:
            if h["id"] == "H1":
                continue  # covered per citation by validate_citations
            for m in h["pattern"].finditer(sent):
                sev = "HIGH" if h["id"] in ("H3", "H4") else "MODERATE"
                flags.append({
                    "severity": sev,
                    "rule": h["id"],
                    "pattern_name": h["name"],
                    "quote": m.group(),
                    "context": sent.strip()[:200],
                    "message": h["description"],
                    "fix": HALLUCINATION_FIX[h["id"]],
                    "basis": "internal heuristic",
                })
    return flags


def extract_dates_with_context(text: str) -> List[Dict[str, str]]:
    """Extract dates for verification."""
    dates = []
    sentences = extract_sentences(text)
    for sent in sentences:
        for m in DATE_PATTERN.finditer(sent):
            dates.append({
                "date": m.group().strip(),
                "context": sent.strip()[:200],
                "status": "requires_verification",
            })
    return dates


def detect_speculation(text: str) -> List[Dict[str, str]]:
    """Detect speculative or opinion language."""
    speculations = []
    sentences = extract_sentences(text)
    for sent in sentences:
        for pattern, spec_type in SPECULATION_PATTERNS:
            for m in pattern.finditer(sent):
                speculations.append({
                    "type": spec_type,
                    "matched_text": m.group(),
                    "context": sent.strip()[:200],
                    "severity": "MODERATE",
                    "rule": "speculation",
                    "quote": m.group(),
                    "message": f"Speculative language ({spec_type}) in a legal document.",
                    "fix": "Mark it as opinion with its basis, or replace it with the cited provision that settles the point.",
                    "basis": "internal heuristic",
                })
    return speculations


def check_disclaimers(text: str) -> Dict[str, Any]:
    """Check for required disclaimers."""
    text_lower = text.lower()
    checks = {
        "not_legal_advice": bool(re.search(
            r"(?:not\s+(?:constitute|intended\s+as)\s+legal\s+advice|"
            r"does\s+not\s+constitute\s+legal\s+advice|"
            r"for\s+informational\s+purposes\s+only)",
            text_lower,
        )),
        "jurisdiction_limitation": bool(re.search(
            r"(?:jurisdiction|applicable\s+(?:in|to)|"
            r"may\s+(?:vary|differ)\s+(?:by|across)\s+jurisdiction)",
            text_lower,
        )),
        "date_of_preparation": bool(re.search(
            r"(?:as\s+of|prepared\s+(?:on|as\s+of)|current\s+as\s+of|"
            r"last\s+(?:updated|reviewed))",
            text_lower,
        )),
        "professional_consultation": bool(re.search(
            r"(?:consult\s+(?:a\s+)?(?:qualified\s+)?(?:legal\s+)?(?:counsel|lawyer|attorney|professional|adviser)|"
            r"seek\s+(?:legal\s+)?(?:advice|counsel))",
            text_lower,
        )),
        "ai_generated_disclosure": bool(re.search(
            r"(?:ai[- ]generated|generated\s+(?:by|using)\s+ai|"
            r"artificial\s+intelligence|machine\s+generated|"
            r"assisted\s+by\s+ai|ai[- ]assisted|with\s+ai\s+assistance)",
            text_lower,
        )),
        "accuracy_limitations": bool(re.search(
            r"(?:accuracy\s+(?:not\s+)?guaranteed|verify\s+(?:independently|against)|"
            r"no\s+(?:warranty|guarantee)\s+(?:of|as\s+to)\s+accuracy)",
            text_lower,
        )),
    }
    present = sum(1 for v in checks.values() if v)
    checks["score"] = f"{present}/6"
    checks["adequate"] = present >= 4
    return checks




DISCLAIMER_FIX = {
    "not_legal_advice": "Add: 'This document is for informational purposes only and does not constitute legal advice.'",
    "jurisdiction_limitation": "Add: 'Covers <jurisdiction(s)> only; the rules may differ in other jurisdictions.'",
    "date_of_preparation": "Add: 'Current as of <DD Month YYYY>.'",
    "professional_consultation": "Add: 'Consult qualified legal counsel before acting on this document.'",
    "ai_generated_disclosure": "Add: 'This document was prepared with AI assistance.'",
    "accuracy_limitations": "Add: 'Verify independently against the official text; no guarantee of accuracy is given.'",
}

SEV_ORDER = {"CRITICAL": 0, "HIGH": 1, "MODERATE": 2, "LOW": 3}
SOURCES = {
    "GDPR": "EUR-Lex, Regulation (EU) 2016/679",
    "EU_AI_ACT": "EUR-Lex, Regulation (EU) 2024/1689",
    "NIS2": "EUR-Lex, Directive (EU) 2022/2555",
    "DORA": "EUR-Lex, Regulation (EU) 2022/2554",
}


def collect_findings(citations, hallucination_flags, speculations, disclaimers) -> List[Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    for c in citations:
        findings.extend(c["flags"])
    findings.extend(hallucination_flags)
    findings.extend(speculations)
    for key, fix in DISCLAIMER_FIX.items():
        if not disclaimers.get(key):
            findings.append({
                "severity": "HIGH" if key in ("not_legal_advice", "professional_consultation") else "MODERATE",
                "rule": "disclaimer-missing",
                "quote": "(absent from the document)",
                "message": f"Required disclaimer missing: {key.replace('_', ' ')}.",
                "fix": fix,
                "basis": "SKILL.md step 6 disclaimer list",
            })
    findings.sort(key=lambda f: SEV_ORDER.get(f["severity"], 4))
    return findings


def next_actions(findings: List[Dict[str, Any]]) -> List[str]:
    actions = []
    for f in findings:
        a = f"[{f['severity']}] {f['quote']}: {f['fix']}"
        if a not in actions:
            actions.append(a)
        if len(actions) == 3:
            break
    return actions


def checklist(citations: List[Dict], doc_statutes: List[str]) -> str:
    rows = ["| Citation | Instrument | Check at | Status |", "|---|---|---|---|"]
    seen = set()
    for c in citations:
        if c["type"] not in ("eu_article", "eu_regulation", "us_cfr", "us_usc"):
            continue
        inst = c["full_match"] if c["type"] == "eu_regulation" else (", ".join(c.get("instruments", [])) or "unattributed")
        where = "eCFR" if c["type"] == "us_cfr" else "uscode.house.gov" if c["type"] == "us_usc" else "EUR-Lex"
        row = (c["full_match"], inst, where, c["verification_status"])
        if row not in seen:
            seen.add(row)
            rows.append("| " + " | ".join(row) + " |")
    return "\n".join(rows) if len(rows) > 2 else ""


def format_human_report(result: Dict[str, Any]) -> str:
    lines = []
    r = result["read"]
    lines.append(f"Read: {r['words']} words, {r['sentences']} sentences; "
                 f"{r['citations']} citations, {r['dates']} dates, statutes: "
                 f"{', '.join(result['referenced_statutes']) or 'none recognised'}")
    lines.append("Not checked against official sources: every citation below still needs a manual lookup.")
    for f in result["findings"]:
        lines.append(f"\n[{f['severity']}] {f['rule']}: \"{f['quote']}\"")
        lines.append(f"  {f['message']}")
        lines.append(f"  Fix: {f['fix']}")
        lines.append(f"  Basis: {f['basis']}")
    if result["dates"]:
        lines.append(f"\nDates to verify manually ({len(result['dates'])}):")
        for d in result["dates"][:10]:
            lines.append(f"  - {d['date']}: {d['context'][:100]}")
    if result["verification_checklist"]:
        lines.append("\n## Verification checklist\n" + result["verification_checklist"])
    if result["next_actions"]:
        lines.append("\nNext actions:")
        for i, a in enumerate(result["next_actions"], 1):
            lines.append(f"  {i}. {a}")
    lines.append("\n" + result["verdict"])
    return "\n".join(lines)


def load_text(args) -> str:
    if args.text is not None:
        return args.text
    path = args.input_pos or args.input
    if path == "-":
        return sys.stdin.read()
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def fail(msg: str) -> None:
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


class OneLineParser(argparse.ArgumentParser):
    """Argument errors print one BLOCKED line and exit 2 (no usage block)."""

    def error(self, message):
        fail(f"bad arguments: {message}")


def main() -> None:
    parser = OneLineParser(
        description="Scan legal text for citations, dates, speculation and hallucination patterns "
                    "(pattern scan only; nothing is verified against official sources). "
                    "Exit 0 no findings, 1 findings, 2 unusable input."
    )
    parser.add_argument("input_pos", nargs="?", metavar="FILE", help="Path to the legal document ('-' for stdin)")
    parser.add_argument("--input", "-i", type=str, help="Path to the legal document (same as FILE)")
    parser.add_argument("--text", "-t", type=str, help="Inline legal text")
    parser.add_argument("--output", "-o", type=str, help="Also save the JSON report to this path")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    if args.text is None and not (args.input_pos or args.input):
        fail("no input: pass a file, --input FILE or --text TEXT")

    try:
        text = load_text(args)
    except FileNotFoundError:
        fail(f"file not found: {args.input_pos or args.input}")
    except (UnicodeDecodeError, IsADirectoryError, PermissionError, OSError) as e:
        fail(f"cannot read input as UTF-8 text ({type(e).__name__})")

    if not text.strip():
        fail("input is empty")

    doc_statutes = identify_statutes(text)
    citations = validate_citations(extract_citations(text), doc_statutes)
    hallucination_flags = check_hallucination_patterns(text)
    dates = extract_dates_with_context(text)
    speculations = detect_speculation(text)
    disclaimers = check_disclaimers(text)

    legal_signal = bool(citations or doc_statutes or dates or hallucination_flags or speculations)
    if not legal_signal:
        fail("no legal citations, statute names, dates or legal claims found; nothing to check "
             "(is this a legal text?)")

    findings = collect_findings(citations, hallucination_flags, speculations, disclaimers)
    sev = {k: 0 for k in SEV_ORDER}
    for f in findings:
        sev[f["severity"]] += 1
    for c in citations:
        c.pop("sentence", None)
        c.pop("raw_groups", None)

    if findings:
        verdict = (f"FIX {len(findings)} issues (CRITICAL {sev['CRITICAL']}, HIGH {sev['HIGH']}, "
                   f"MODERATE {sev['MODERATE']}, LOW {sev['LOW']}); citations still need manual source checks")
    else:
        verdict = "PASS: no pattern findings; citations and dates still need manual source checks"

    result = {
        "verdict": verdict,
        "read": {"words": len(text.split()), "sentences": len(extract_sentences(text)),
                 "citations": len(citations), "dates": len(dates)},
        "referenced_statutes": doc_statutes,
        "findings": findings,
        "severity_counts": sev,
        "next_actions": next_actions(findings),
        "verification_checklist": checklist(citations, doc_statutes),
        "citations": citations,
        "dates": dates,
        "disclaimers": disclaimers,
    }

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)
    if fmt == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_human_report(result))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
