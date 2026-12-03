#!/usr/bin/env python3
"""
NDA Clause Reviewer

Performs deep clause-by-clause NDA analysis from Recipient or Discloser
perspective. Generates structured issue log with redlines, fallbacks,
rationale, owners, and deadlines.

Usage:
    python3 nda_clause_reviewer.py nda_draft.txt
    python3 nda_clause_reviewer.py nda_draft.txt --perspective discloser
    python3 nda_clause_reviewer.py nda_draft.txt --format json --output issues.json

Exit codes: 0 no issues, 1 issues found, 2 unusable input (missing, empty,
or text that does not look like an NDA).
"""

import argparse
import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple


# Issue templates organized by clause area
# Each issue has: detection patterns, risk ratings per perspective, redlines
ISSUE_DEFINITIONS = [
    {
        "id": "overbroad_definition",
        "clause": "Definition of Confidential Information",
        "patterns": [
            r"all\s+information\s+(?:of\s+any\s+(?:kind|nature|type)|whatsoever)",
            r"any\s+(?:and\s+all\s+)?information.*(?:relating|concerning|regarding)",
            r"without\s+limitation.*(?:oral|written|visual|electronic|any\s+(?:form|medium))",
        ],
        "issue": "Overbroad definition with no clear boundaries",
        "risk": {"recipient": "H", "discloser": "L"},
        "preferred": "Narrow definition to information specifically marked or designated as Confidential, with 10-day written confirmation for oral disclosures",
        "fallback": "Add marking requirement for written information; 10-day confirmation window for oral disclosures",
        "rationale": {
            "recipient": "Overbroad definition traps all shared information as confidential, restricting normal business operations",
            "discloser": "Broad definition maximizes protection scope; minor concern",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "no_marking_requirement",
        "clause": "Definition of Confidential Information",
        "patterns": [
            # Negative: detect ABSENCE of marking requirement
            # We check for presence of marking; if not found, this fires
        ],
        "positive_patterns": [
            r"mark(?:ed|ing)\s+(?:as\s+)?(?:\"|')?\s*confidential",
            r"(?:labeled|designated|stamped)\s+(?:as\s+)?confidential",
            r"(?:written|oral).*(?:confirm|identif|summariz).*(?:in\s+writing|\d+\s+(?:day|business))",
        ],
        "negative_check": True,
        "issue": "No marking or identification requirement for confidential information",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Add: Information must be marked 'Confidential' when written; oral disclosures confirmed in writing within 10 business days",
        "fallback": "Add: Information reasonably understood to be confidential given the nature and circumstances of disclosure",
        "rationale": {
            "recipient": "Without marking, all information exchanged could be treated as confidential, creating uncertainty",
            "discloser": "No marking requirement means all information is protected without effort; generally favorable",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "missing_public_knowledge",
        "clause": "Standard Carveouts",
        "patterns": [],
        "positive_patterns": [
            r"public(?:ly)?\s+(?:known|available|domain)",
            r"generally\s+(?:known|available)\s+to\s+the\s+public",
        ],
        "negative_check": True,
        "issue": "Missing public knowledge carveout",
        "risk": {"recipient": "H", "discloser": "M"},
        "preferred": "Add: Information that is or becomes publicly available through no fault of the receiving party",
        "fallback": "Add: Information that is part of the public domain at the time of disclosure or thereafter",
        "rationale": {
            "recipient": "Without this carveout, information that becomes public may still be treated as confidential",
            "discloser": "Standard carveout; absence may raise concerns about enforceability",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "missing_prior_possession",
        "clause": "Standard Carveouts",
        "patterns": [],
        "positive_patterns": [
            r"prior\s+(?:possession|knowledge|receipt)",
            r"already\s+(?:known|possessed|in\s+possession)",
        ],
        "negative_check": True,
        "issue": "Missing prior possession carveout",
        "risk": {"recipient": "H", "discloser": "M"},
        "preferred": "Add: Information already in the receiving party's possession prior to disclosure, as documented by written records",
        "fallback": "Add: Information known to the receiving party prior to disclosure",
        "rationale": {
            "recipient": "Without this, pre-existing knowledge becomes subject to NDA restrictions",
            "discloser": "Standard carveout; documentary evidence requirement protects discloser interests",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "missing_independent_development",
        "clause": "Standard Carveouts",
        "patterns": [],
        "positive_patterns": [
            r"independent(?:ly)?\s+develop",
            r"without\s+(?:use\s+of|reference\s+to)\s+(?:the\s+)?confidential",
        ],
        "negative_check": True,
        "issue": "Missing independent development carveout",
        "risk": {"recipient": "H", "discloser": "M"},
        "preferred": "Add: Information independently developed by the receiving party without use of or reference to Confidential Information",
        "fallback": "Add: Information independently developed as demonstrated by documentary evidence created prior to or independent of any disclosure",
        "rationale": {
            "recipient": "Missing carveout blocks internal R&D; can create contamination claims against entire engineering teams",
            "discloser": "Standard carveout; documentary evidence requirement is acceptable protection",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "missing_third_party_receipt",
        "clause": "Standard Carveouts",
        "patterns": [],
        "positive_patterns": [
            r"(?:received|obtained)\s+from\s+a\s+third\s+party",
            r"third[- ]party\s+(?:source|disclosure|receipt)",
        ],
        "negative_check": True,
        "issue": "Missing third-party receipt carveout",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Add: Information received from a third party not under a confidentiality obligation to the disclosing party",
        "fallback": "Add: Information lawfully obtained from a third party who had the right to disclose it",
        "rationale": {
            "recipient": "Without this, information legitimately received from other sources becomes restricted",
            "discloser": "Standard carveout; low risk to discloser",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "missing_legal_compulsion",
        "clause": "Standard Carveouts",
        "patterns": [],
        "positive_patterns": [
            r"(?:required|compelled|ordered)\s+(?:by|under)\s+law",
            r"court\s+order",
            r"subpoena",
            r"legal(?:ly)?\s+(?:required|compelled)",
        ],
        "negative_check": True,
        "issue": "Missing legal compulsion carveout",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Add: Disclosure required by law, court order, or governmental authority, with prompt notice to disclosing party prior to disclosure",
        "fallback": "Add: Disclosure compelled by legal process, with notice to the extent permitted by law",
        "rationale": {
            "recipient": "Without this, compliance with legal obligations could technically breach the NDA",
            "discloser": "Standard carveout; notice requirement protects discloser's ability to seek protective order",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "non_compete",
        "clause": "Problematic Provisions",
        "patterns": [
            r"non[- ]?compete",
            r"shall\s+not\s+compete",
            r"competitive\s+activit",
            r"refrain\s+from\s+compet",
        ],
        "issue": "Non-compete clause restricting business activities",
        "risk": {"recipient": "H", "discloser": "H"},
        "preferred": "Delete entire non-compete provision; inappropriate for an NDA",
        "fallback": "If counterparty insists, require separate non-compete agreement with independent consideration and limited scope/duration",
        "rationale": {
            "recipient": "Non-compete in NDA restricts business operations without appropriate consideration",
            "discloser": "Non-compete enforceability varies by jurisdiction; separate agreement is more defensible",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "non_solicitation",
        "clause": "Problematic Provisions",
        "patterns": [
            r"non[- ]?solicitation",
            r"shall\s+not\s+solicit",
            r"refrain\s+from\s+soliciting",
        ],
        "issue": "Non-solicitation clause restricting hiring or business solicitation",
        "risk": {"recipient": "H", "discloser": "M"},
        "preferred": "Delete non-solicitation provision entirely",
        "fallback": "Limit to direct solicitation of specific named individuals for 12 months; exclude general advertising and unsolicited inquiries",
        "rationale": {
            "recipient": "Non-solicitation in NDA limits talent acquisition and business development without appropriate context",
            "discloser": "May be appropriate in M&A context; otherwise excessive for standard NDA",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "ip_assignment",
        "clause": "Problematic Provisions",
        "patterns": [
            r"assign(?:s|ment)?\s+(?:all\s+)?(?:right|title|interest)",
            r"work[- ]?(?:for[- ]?hire|made\s+for\s+hire)",
            r"hereby\s+assign",
        ],
        "issue": "IP assignment or work-for-hire clause in NDA",
        "risk": {"recipient": "H", "discloser": "H"},
        "preferred": "Delete IP assignment provision; NDA should protect information, not transfer IP rights",
        "fallback": "If IP transfer needed, negotiate in a separate services or development agreement with appropriate scope and consideration",
        "rationale": {
            "recipient": "IP assignment in NDA transfers rights without appropriate scope or consideration",
            "discloser": "IP assignment in NDA is overbroad and may be unenforceable; use separate IP agreement",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "broad_residuals",
        "clause": "Residuals",
        "patterns": [
            r"residual(?:s)?\s+(?:clause|knowledge|information|rights)",
            r"unaided\s+(?:memory|recall|recollection)",
            r"retained\s+in\s+(?:the\s+)?(?:unaided\s+)?memor",
            r"general\s+(?:knowledge|skills|experience)\s+retained",
        ],
        "issue": "Broad residuals clause allowing use of ideas retained in memory",
        "risk": {"recipient": "L", "discloser": "H"},
        "preferred": {
            "recipient": "Accept if narrowly scoped to exclude trade secrets and specific data",
            "discloser": "Delete residuals clause entirely; it undermines NDA protection",
        },
        "fallback": {
            "recipient": "Accept with requirement that retention was not intentional",
            "discloser": "Narrow to general concepts only, excluding trade secrets, algorithms, and specific data points",
        },
        "rationale": {
            "recipient": "Residuals clause protects freedom to operate after NDA engagement",
            "discloser": "Broad residuals clause effectively creates a carveout that swallows the NDA",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "ip_license_grant",
        "clause": "Problematic Provisions",
        "patterns": [
            r"grant(?:s)?\s+(?:a\s+)?(?:non-exclusive|exclusive|perpetual|irrevocable)\s+license",
            r"license\s+to\s+use.*confidential",
            r"right\s+to\s+(?:use|exploit|commercialize)",
        ],
        "issue": "License grant over confidential information",
        "risk": {"recipient": "H", "discloser": "H"},
        "preferred": "Delete license grant; NDA protects information, it does not license it",
        "fallback": "If license needed, negotiate in separate agreement with appropriate scope and terms",
        "rationale": {
            "recipient": "License grant in NDA creates confusion about permitted use vs. confidentiality obligations",
            "discloser": "License grant undermines the protective purpose of the NDA",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "liquidated_damages",
        "clause": "Remedies",
        "patterns": [
            r"liquidated\s+damages",
            r"stipulated\s+damages",
            r"penalty\s+(?:of|in\s+the\s+amount)",
            r"\$[\d,]+\s+(?:per|for\s+each)\s+(?:breach|violation)",
        ],
        "issue": "Liquidated damages or penalty clause for breach",
        "risk": {"recipient": "H", "discloser": "M"},
        "preferred": "Delete liquidated damages; standard NDA remedies (injunctive relief + actual damages) are sufficient",
        "fallback": "If counterparty insists, require that amount is a reasonable pre-estimate of loss and cap at a defined amount",
        "rationale": {
            "recipient": "Liquidated damages transform NDA from protective agreement into penalty contract",
            "discloser": "Liquidated damages may be unenforceable if deemed a penalty; actual damages are more reliable",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "perpetual_obligations",
        "clause": "Term & Duration",
        "patterns": [
            r"perpetual(?:ly)?\s+(?:confidential|obligat)",
            r"obligations?\b[^.]{0,60}\b(?:are|is|be|remain)\s+perpetual",
            r"continue\s+indefinitely",
            r"obligations?\s+(?:shall\s+)?(?:survive|continue)\s+(?:in\s+)?perpetuit",
            r"indefinite(?:ly)?\s+(?:period|term|duration|obligat)",
            r"forever\s+(?:remain|be\s+kept|maintain)",
        ],
        "issue": "Perpetual or indefinite confidentiality obligations",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Limit obligations to 3 years from date of disclosure or termination of agreement",
        "fallback": "Accept 5-year survival period; perpetual only for information meeting the legal definition of trade secret",
        "rationale": {
            "recipient": "Perpetual obligations create indefinite legal burden with no exit and unclear long-term compliance",
            "discloser": "Longer obligations provide more protection; perpetual may be appropriate for trade secrets",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "indemnification",
        "clause": "Remedies",
        "patterns": [
            r"indemnif(?:y|ication)",
            r"hold\s+harmless",
            r"defend\s+and\s+indemnif",
        ],
        "issue": "Indemnification clause in NDA",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Remove indemnification; standard NDA remedies are sufficient",
        "fallback": "If retained, make mutual and subject to a reasonable cap",
        "rationale": {
            "recipient": "Indemnification in NDA creates additional financial exposure beyond standard breach remedies",
            "discloser": "Indemnification adds protection but may complicate negotiation unnecessarily",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "audit_rights",
        "clause": "Problematic Provisions",
        "patterns": [
            r"(?:unlimited|unrestricted)\s+(?:audit|inspection|access)",
            r"audit\s+(?:at\s+any\s+time|without\s+(?:notice|limitation))",
            r"\baudit\b[^.]{0,80}\b(?:at\s+any\s+time|without\s+(?:prior\s+)?(?:notice|limitation))",
            r"right\s+to\s+inspect.*(?:premises|records|systems)",
            r"audit\s+(?:right|provision|clause)",
        ],
        "issue": "Audit rights allowing inspection of premises, records, or systems",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Remove audit rights; excessive for standard NDA",
        "fallback": "Limit to annual audit with 30 days notice, during business hours, at auditing party's expense",
        "rationale": {
            "recipient": "Audit rights create operational burden and security concerns for receiving party",
            "discloser": "Audit rights provide verification but may be impractical and damage relationship",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
    {
        "id": "one_sided_obligations",
        "clause": "Party Obligations",
        "patterns": [
            r"(?:only|solely)\s+(?:the\s+)?(?:receiving|recipient)\s+(?:party\s+)?(?:shall|agrees?)",
            r"(?:disclos(?:ing|er)|provider)\s+(?:party\s+)?(?:shall\s+have\s+no|is\s+not\s+(?:subject|bound))",
        ],
        "issue": "One-sided obligations in purportedly mutual NDA",
        "risk": {"recipient": "M", "discloser": "L"},
        "preferred": "Make obligations mutual if agreement is structured as mutual NDA",
        "fallback": "Accept one-way obligations if agreement is accurately labeled as unilateral; ensure structure matches title",
        "rationale": {
            "recipient": "One-sided obligations in a 'mutual' NDA create imbalanced risk allocation",
            "discloser": "One-sided obligations are appropriate for unilateral NDAs; ensure labeling matches structure",
        },
        "owner": "legal",
        "deadline": "pre-signing",
    },
]


# Words that mark text as a confidentiality agreement at all. Text with fewer
# than MIN_NDA_SIGNALS distinct signals is refused instead of "reviewed".
NDA_SIGNALS = [
    r"confidential", r"non[- ]?disclosure", r"disclos", r"receiving\s+party|recipient",
    r"disclosing\s+party|discloser", r"agreement", r"\bparty\b|\bparties\b",
]
MIN_NDA_SIGNALS = 4
MIN_WORDS = 40

NEGATION = re.compile(
    r"(?:\bno\b|\bnot\b|\bnor\b|\bwithout\b|\bnothing\b|\bneither\b|\bexcludes?\b|\bdoes\s+not\b)[^.;\n]{0,60}$"
)


class InputError(Exception):
    pass


def read_nda(file_path: str) -> str:
    """Read NDA text; raise InputError when unusable."""
    if not os.path.isfile(file_path):
        raise InputError(f"file not found: {file_path}")
    try:
        with open(file_path, "rb") as f:
            raw = f.read()
    except OSError as e:
        raise InputError(f"cannot read {file_path}: {e}")
    if b"\x00" in raw[:4096]:
        raise InputError(f"{file_path} is binary; export the NDA to .txt or .md first")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    words = len(text.split())
    if words == 0:
        raise InputError(f"{file_path} is empty")
    low = text.lower()
    signals = sum(1 for s in NDA_SIGNALS if re.search(s, low))
    if words < MIN_WORDS or signals < MIN_NDA_SIGNALS:
        raise InputError(
            f"{file_path} does not look like an NDA ({words} words, {signals}/{len(NDA_SIGNALS)} "
            f"confidentiality terms; need >= {MIN_WORDS} words and >= {MIN_NDA_SIGNALS} terms)"
        )
    return text


def get_value(field, perspective: str) -> str:
    """Get perspective-specific value from a field that may be a string or dict."""
    if isinstance(field, dict):
        return field.get(perspective, field.get("recipient", str(field)))
    return str(field)


def sentence_at(text: str, start: int, end: int, limit: int = 240) -> str:
    """Return the sentence/line of `text` containing span [start, end), trimmed."""
    s = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    cands = [i for i in (text.find(".", end), text.find("\n", end)) if i != -1]
    e = (min(cands) + 1) if cands else len(text)
    out = " ".join(text[s:e].split())
    if len(out) > limit:
        out = out[:limit].rstrip() + "..."
    return out


def find_positive(text: str, low: str, patterns: List[str], negation: bool = True) -> Optional[str]:
    """First non-negated match of any pattern; returns the quoted sentence."""
    for pattern in patterns:
        for m in re.finditer(pattern, low):
            before = low[max(0, m.start() - 80):m.start()]
            # only the same sentence counts for negation
            before = re.split(r"[.;\n]", before)[-1]
            if negation and NEGATION.search(before + " "):
                continue
            return sentence_at(text, m.start(), m.end())
    return None


def anchor_quote(text: str, low: str) -> str:
    """Sentence that defines confidential information, to anchor 'missing' findings."""
    m = re.search(r"confidential\s+information", low)
    return sentence_at(text, m.start(), m.end()) if m else ""


def detect_issues(text: str, perspective: str) -> List[Dict]:
    """Detect all issues in NDA text from the given perspective."""
    low = text.lower()
    anchor = anchor_quote(text, low)
    issues: List[Dict] = []

    for d in ISSUE_DEFINITIONS:
        if d.get("negative_check"):
            if find_positive(text, low, d.get("positive_patterns", []), negation=False) is not None:
                continue
            evidence = f"ABSENT: none of {len(d['positive_patterns'])} wording patterns for this protection appear in the {len(text.split())} words read"
            quote = anchor
        else:
            quote = find_positive(text, low, d.get("patterns", []))
            if quote is None:
                continue
            evidence = "FOUND"
        risk = d["risk"].get(perspective, d["risk"].get("recipient", "M"))
        issues.append({
            "issue_key": d["id"],
            "clause": d["clause"],
            "issue": d["issue"],
            "risk": risk,
            "evidence": evidence,
            "quote": quote,
            "preferred_redline": get_value(d["preferred"], perspective),
            "fallback": get_value(d["fallback"], perspective),
            "rationale": get_value(d["rationale"], perspective),
            "owner": d["owner"],
            "deadline": d["deadline"],
        })

    order = {"H": 0, "M": 1, "L": 2}
    issues.sort(key=lambda i: order.get(i["risk"], 1))
    for idx, issue in enumerate(issues, 1):
        issue["id"] = idx
    return issues


def compute_summary(issues: List[Dict]) -> Dict:
    counts = {"H": 0, "M": 0, "L": 0}
    for issue in issues:
        counts[issue["risk"]] = counts.get(issue["risk"], 0) + 1
    return {"total_issues": len(issues), "high": counts["H"],
            "medium": counts["M"], "low": counts["L"]}


def next_actions(issues: List[Dict]) -> List[str]:
    acts = []
    for i in issues[:3]:
        acts.append(f"[{i['risk']}] {i['clause']}: {i['preferred_redline']}")
    return acts


def verdict_line(summary: Dict) -> str:
    n = summary["total_issues"]
    if n == 0:
        return "PASS: no issues detected by the clause rules"
    return f"FIX {n} issue{'s' if n != 1 else ''} (H:{summary['high']} M:{summary['medium']} L:{summary['low']})"


def format_text_output(result: Dict) -> str:
    lines = []
    s = result["summary"]
    lines.append("NDA CLAUSE REVIEW -- ISSUE LOG")
    lines.append("=" * 55)
    lines.append(f"File: {result['file']}")
    lines.append(f"Perspective: {result['perspective'].title()}")
    r = result["read"]
    lines.append(f"Read: {r['words']} words, {r['sentences']} sentences; "
                 f"{r['rules_checked']} clause rules checked")
    lines.append(result["verdict"])
    lines.append("")
    for issue in result["issues"]:
        lines.append(f" {issue['id']:>2}  [{issue['risk']}]  {issue['clause']}: {issue['issue']}")
        lines.append(f"        Evidence:  {issue['evidence']}")
        if issue["quote"]:
            lines.append(f"        Quote:     \"{issue['quote']}\"")
        lines.append(f"        Preferred: {issue['preferred_redline']}")
        lines.append(f"        Fallback:  {issue['fallback']}")
        lines.append(f"        Rationale: {issue['rationale']}")
        lines.append(f"        Owner: {issue['owner']} | Deadline: {issue['deadline']}")
        lines.append("")
    if result["next_actions"]:
        lines.append("NEXT ACTIONS (ranked)")
        for i, a in enumerate(result["next_actions"], 1):
            lines.append(f"  {i}. {a}")
        lines.append("")
    lines.append("Pattern-matching aid, not legal advice; a lawyer must confirm every finding.")
    return "\n".join(lines)


def review_nda(file_path: str, perspective: str) -> Dict:
    text = read_nda(file_path)
    issues = detect_issues(text, perspective)
    summary = compute_summary(issues)
    return {
        "file": os.path.basename(file_path),
        "perspective": perspective,
        "read": {
            "words": len(text.split()),
            "sentences": len([x for x in re.split(r"[.!?]\s", text) if x.strip()]),
            "rules_checked": len(ISSUE_DEFINITIONS),
        },
        "verdict": verdict_line(summary),
        "issues": issues,
        "summary": summary,
        "next_actions": next_actions(issues),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Deep clause-by-clause NDA review with issue log, redlines, and fallbacks. "
                    "Exit 0 no issues, 1 issues found, 2 unusable input.")
    parser.add_argument("nda_file", help="Path to NDA text file (.txt or .md)")
    parser.add_argument("-p", "--perspective", choices=["recipient", "discloser"],
                        default="recipient", help="recipient (default) or discloser")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default text)")
    parser.add_argument("--json", action="store_true", dest="json_output",
                        help="Alias for --format json")
    parser.add_argument("-o", "--output", help="Write output to file")
    args = parser.parse_args()

    try:
        result = review_nda(args.nda_file, args.perspective)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2

    as_json = args.json_output or args.format == "json"
    output = json.dumps(result, indent=2) if as_json else format_text_output(result)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output + "\n")
        except OSError as e:
            print(f"ERROR: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"{result['verdict']} -- written to {args.output}")
    else:
        print(output)
    return 1 if result["summary"]["total_issues"] else 0


if __name__ == "__main__":
    sys.exit(main())
