#!/usr/bin/env python3
"""
Contract Analyzer

Analyzes contract text files for clause types, identifies missing standard
clauses, and flags risk indicators with GREEN/YELLOW/RED severity.

Exit codes: 0 no findings, 1 findings (flagged clauses or missing standard
clauses), 2 unusable input (missing, empty, too short, no contract language).

Usage:
    python contract_analyzer.py contract.txt
    python contract_analyzer.py agreement.md --format json
    python contract_analyzer.py --input contract.txt --format json --output analysis.json
    cat contract.txt | python contract_analyzer.py -
"""

import argparse
import json
import os
import re
import sys
from typing import Dict, List, Optional, Tuple


# Clause type definitions with detection patterns and risk indicators
CLAUSE_TYPES = {
    "limitation_of_liability": {
        "headings": [
            r"limitation\s+of\s+liability", r"liability\s+cap",
            r"damages?\s+cap", r"limit\s+of\s+liability",
            r"limitation\s+on\s+liability",
        ],
        "keywords": ["liability", "aggregate", "damages", "limitation of"],
        "description": "Limitation of Liability",
    },
    "indemnification": {
        "headings": [
            r"indemnif", r"hold\s+harmless", r"defense\s+and\s+indemnity",
        ],
        "keywords": ["indemnify", "indemnification", "hold harmless"],
        "description": "Indemnification",
    },
    "intellectual_property": {
        "headings": [
            r"intellectual\s+property", r"\bip\s+rights", r"ownership\s+of\s+work",
            r"work\s+product", r"proprietary\s+rights",
        ],
        "keywords": ["intellectual property", "copyright", "patent", "trademark",
                      "work for hire", "work-for-hire", "license grant", "ip rights"],
        "description": "Intellectual Property",
    },
    "data_protection": {
        "headings": [
            r"data\s+protection", r"data\s+privacy", r"data\s+processing",
            r"personal\s+data", r"dpa\b",
        ],
        "keywords": ["data protection", "personal data", "data processing",
                      "sub-processor", "data breach", "gdpr", "ccpa", "dpa"],
        "description": "Data Protection",
    },
    "audit_rights": {
        "headings": [r"\baudit"],
        "keywords": ["audit", "inspection rights"],
        "description": "Audit Rights",
    },
    "term_and_termination": {
        "headings": [
            r"^\W*(?:\d+(?:\.\d+)*[.)]?\s*)?(?:term|term\s+of\s+(?:the\s+)?agreement)\s*[:.]?\s*$",
            r"term\s+and\s+termination", r"\btermination\b", r"\bterm\b.*agreement",
            r"duration\s+and\s+termination",
        ],
        "keywords": ["terminate", "termination", "renewal", "cure period", "expiration"],
        "description": "Term & Termination",
    },
    "governing_law": {
        "headings": [
            r"governing\s+law", r"applicable\s+law", r"jurisdiction",
            r"choice\s+of\s+law", r"dispute\s+resolution",
        ],
        "keywords": ["governing law", "jurisdiction", "arbitration", "venue",
                      "dispute resolution", "jury waiver"],
        "description": "Governing Law",
    },
    "representations_warranties": {
        "headings": [
            r"representations?\s+and\s+warrant", r"representations?",
            r"warranties", r"covenants?\s+and\s+warrant",
        ],
        "keywords": ["represents", "warrants", "warranty", "representation",
                      "as-is", "disclaimer"],
        "description": "Representations & Warranties",
    },
    "force_majeure": {
        "headings": [
            r"force\s+majeure", r"excused\s+performance", r"unforeseeable\s+events",
        ],
        "keywords": ["force majeure", "act of god", "pandemic", "natural disaster",
                      "unforeseeable"],
        "description": "Force Majeure",
    },
    "confidentiality": {
        "headings": [
            r"confidential", r"non-disclosure", r"nda\b", r"proprietary\s+information",
        ],
        "keywords": ["confidential", "non-disclosure", "proprietary information",
                      "trade secret"],
        "description": "Confidentiality",
    },
    "payment_terms": {
        "headings": [
            r"payment\s+terms", r"fees\s+and\s+payment", r"compensation",
            r"pricing", r"invoic",
        ],
        "keywords": ["payment", "invoice", "fees", "compensation", "net 30",
                      "net 60", "pricing"],
        "description": "Payment Terms",
    },
}

# Risk indicator patterns with severity and explanation
RISK_INDICATORS = [
    {
        "id": "uncapped_liability",
        "fix": 'Add a cap: "aggregate liability of either party shall not exceed the fees paid or payable in the 12 months preceding the claim."',
        "patterns": [
            r"liability\s+shall\s+not\s+be\s+limited",
            r"unlimited\s+liability",
            r"no\s+limit\s+on\s+liability",
            r"without\s+limitation\s+as\s+to\s+amount",
            r"liability\s+is\s+not\s+capped",
        ],
        "clause": "limitation_of_liability",
        "severity": "RED",
        "description": "Uncapped liability exposure",
    },
    {
        "id": "no_consequential_damages_exclusion",
        "fix": 'Add a mutual exclusion: "Neither party is liable for indirect, incidental, special, consequential or punitive damages."',
        "patterns": [
            r"consequential\s+damages\s+shall\s+apply",
            r"including\s+consequential",
            r"special,?\s+incidental,?\s+and\s+consequential",
        ],
        "clause": "limitation_of_liability",
        "severity": "YELLOW",
        "description": "Consequential damages not excluded",
    },
    {
        "id": "unilateral_indemnification",
        "fix": 'Make it mutual: "Each party shall indemnify the other against third-party claims arising from its breach or negligence."',
        "patterns": [
            r"(?:you|customer|client|buyer|licensee)\s+shall\s+indemnify",
            r"(?:you|customer|client)\s+agrees?\s+to\s+indemnify",
            r"sole\s+indemnification\s+obligation",
        ],
        "clause": "indemnification",
        "severity": "YELLOW",
        "description": "One-sided indemnification obligation",
    },
    {
        "id": "broad_ip_assignment",
        "fix": 'Limit the assignment to deliverables paid for; state that pre-existing IP and general know-how stay with their owner.',
        "patterns": [
            r"assigns?\s+all\s+(?:right|title|interest)",
            r"transfer\s+of\s+all\s+ip",
            r"work\s+(?:made\s+)?for\s+hire.*all\s+rights",
            r"irrevocable.*license.*(?:sublicens|transfer)",
        ],
        "clause": "intellectual_property",
        "severity": "RED",
        "description": "Broad IP assignment or transfer",
    },
    {
        "id": "perpetual_term",
        "fix": 'Replace with a fixed initial term and a termination right, e.g. "initial term of [24] months; either party may terminate on [60] days written notice."',
        "patterns": [
            r"perpetual\s+(?:term|license|agreement)",
            r"no\s+expiration",
            r"in\s+perpetuity",
            r"shall\s+continue\s+indefinitely",
        ],
        "clause": "term_and_termination",
        "severity": "RED",
        "description": "Perpetual term with no termination path",
    },
    {
        "id": "auto_renewal_no_opt_out",
        "fix": 'State the opt-out window: "renews for [12]-month periods unless either party gives written notice [60] days before the term ends."',
        "patterns": [
            r"automatically\s+renew(?:s|ed)?\s+(?:for|unless)",
            r"auto[- ]?renewal",
            r"evergreen\s+(?:clause|provision|term)",
        ],
        "clause": "term_and_termination",
        "severity": "YELLOW",
        "description": "Automatic renewal clause detected",
    },
    {
        "id": "no_cure_period",
        "fix": 'Add: "the breaching party has [30] days after written notice to cure before termination takes effect."',
        "patterns": [
            r"immediate\s+termination",
            r"terminat(?:e|ion)\s+without\s+(?:notice|cure)",
            r"no\s+(?:cure|remedy)\s+period",
        ],
        "clause": "term_and_termination",
        "severity": "YELLOW",
        "description": "Termination without cure period",
    },
    {
        "id": "unlimited_audit_rights",
        "fix": 'Limit audits: "once per 12 months, 30 days written notice, business hours, paid by the auditing party."',
        "patterns": [
            r"unlimited\s+audit",
            r"audit\b.{0,40}at\s+any\s+time",
            r"unrestricted\s+(?:access|audit|inspection)",
        ],
        "clause": "audit_rights",
        "severity": "YELLOW",
        "description": "Unlimited or unrestricted audit rights",
    },
    {
        "id": "no_data_breach_notification",
        "fix": 'Add: "notify the other party without undue delay and within 72 hours of becoming aware of a personal data breach."',
        "patterns": [
            r"no\s+(?:obligation|requirement)\s+to\s+notify",
            r"breach\s+notification\s+waived",
        ],
        "clause": "data_protection",
        "severity": "RED",
        "description": "No data breach notification obligation",
    },
    {
        "id": "unfavorable_jurisdiction",
        "fix": 'Name a neutral or home governing law and venue (for example Delaware, New York or England).',
        "patterns": [
            r"exclusive\s+jurisdiction.*(?:foreign|overseas)",
            r"laws?\s+of\s+(?:the\s+)?(?:people'?s?\s+republic|china|russia)",
        ],
        "clause": "governing_law",
        "severity": "YELLOW",
        "description": "Potentially unfavorable jurisdiction",
    },
    {
        "id": "jury_waiver",
        "fix": 'Delete the waiver, or accept it only together with binding arbitration under agreed rules.',
        "patterns": [
            r"waiv(?:e|es|er)\s+(?:of\s+)?(?:the\s+)?(?:right\s+to\s+)?(?:a\s+)?jury\s+trial",
            r"jury\s+trial\s+waiver",
        ],
        "clause": "governing_law",
        "severity": "YELLOW",
        "description": "Jury trial waiver present",
    },
    {
        "id": "as_is_no_warranty",
        "fix": 'Add minimum warranties: services conform to documentation, are performed in a professional manner, and the provider has authority to contract.',
        "patterns": [
            r"as[- ]is\b.*(?:without|no)\s+warrant",
            r"disclaim(?:s|ed)?\s+all\s+warranties",
            r"no\s+representations?\s+or\s+warranties",
        ],
        "clause": "representations_warranties",
        "severity": "YELLOW",
        "description": "Full warranty disclaimer (as-is)",
    },
]

# Internal heuristic (not a legal standard): clauses a commercial agreement usually contains.
# Standard clauses expected in commercial contracts
STANDARD_CLAUSES = [
    "limitation_of_liability",
    "indemnification",
    "intellectual_property",
    "data_protection",
    "term_and_termination",
    "governing_law",
    "confidentiality",
]



CAP_LANGUAGE = [
    r"shall\s+not\s+exceed", r"\bcapped\b", r"aggregate\s+liability",
    r"limited\s+to\s+(?:the\s+)?(?:fees|amounts?|total)", r"in\s+no\s+event.{0,80}exceed",
    r"\bexceed\b", r"total\s+liability", r"neither\s+(?:party\s+)?(?:is|shall\s+be)\s+liable",
]
MIN_WORDS = 30
FIX_NO_CAP = ('Add a cap sentence to the liability section, e.g. "aggregate liability '
              'shall not exceed the fees paid in the prior 12 months."')


class InputError(Exception):
    pass


def read_contract(path: str) -> str:
    """Read contract text from a file or stdin ('-'). Raises InputError."""
    if path == "-":
        raw = sys.stdin.buffer.read()
    else:
        if not os.path.isfile(path):
            raise InputError(f"file not found: {path}")
        try:
            with open(path, "rb") as f:
                raw = f.read()
        except OSError as e:
            raise InputError(f"cannot read {path}: {e}")
    if b"\x00" in raw[:4096]:
        raise InputError("input looks binary; extract the contract to plain text first")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def _line_no(text: str, pos: int) -> int:
    return text.count("\n", 0, pos) + 1


def detect_clauses(text: str) -> List[Dict]:
    """Detect clause types by heading (match near line start) then keyword density."""
    clauses_found: List[Dict] = []
    text_lower = text.lower()
    lines = text.split("\n")

    for clause_id, clause_def in CLAUSE_TYPES.items():
        heading_line = None
        snippet = ""
        for i, line in enumerate(lines):
            if len(line) > 400:
                continue
            for pattern in clause_def["headings"]:
                m = re.search(pattern, line, re.IGNORECASE)
                if m and m.start() <= 40:
                    heading_line = i + 1
                    snippet = "\n".join(lines[i:i + 6]).strip()
                    break
            if heading_line:
                break

        keyword_count = 0
        if not heading_line:
            for kw in clause_def["keywords"]:
                keyword_count += len(re.findall(re.escape(kw), text_lower))

        if heading_line or keyword_count >= 3:
            clauses_found.append({
                "type": clause_id,
                "description": clause_def["description"],
                "detected_by": "heading" if heading_line else "keywords",
                "line": heading_line,
                "text_snippet": snippet[:300],
                "severity": "GREEN",
                "risk_flags": [],
                "findings": [],
                "notes": "",
            })
    return clauses_found


def _body_line(lines: List[str], heading_line: int) -> str:
    """First non-empty line after a heading (the clause text), else the heading."""
    for ln in lines[heading_line:heading_line + 6]:
        if ln.strip():
            return ln.strip()[:240]
    return lines[heading_line - 1].strip()[:240]


def _add_flag(clause: Dict, ind_id: str, severity: str, description: str,
              fix: str, line: int, quote: str) -> None:
    clause["risk_flags"].append(ind_id)
    clause["findings"].append({
        "flag": ind_id, "severity": severity, "rule": description,
        "line": line, "quote": quote, "fix": fix,
    })
    if severity == "RED":
        clause["severity"] = "RED"
    elif clause["severity"] != "RED":
        clause["severity"] = "YELLOW"
    clause["notes"] = (clause["notes"] + "; " if clause["notes"] else "") + description


def assess_risks(text: str, clauses: List[Dict]) -> List[Dict]:
    """Match risk indicators; each finding records the matching line as a quote."""
    clause_map = {c["type"]: c for c in clauses}
    lines = text.split("\n")

    def get_clause(cid: str) -> Dict:
        if cid not in clause_map:
            clauses.append({
                "type": cid,
                "description": CLAUSE_TYPES.get(cid, {}).get("description", cid),
                "detected_by": "risk_indicator", "line": None, "text_snippet": "",
                "severity": "GREEN", "risk_flags": [], "findings": [], "notes": "",
            })
            clause_map[cid] = clauses[-1]
        return clause_map[cid]

    for ind in RISK_INDICATORS:
        for pattern in ind["patterns"]:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                ln = _line_no(text, m.start())
                quote = lines[ln - 1].strip()[:240]
                _add_flag(get_clause(ind["clause"]), ind["id"], ind["severity"],
                          ind["description"], ind["fix"], ln, quote)
                break

    # A liability section that never states a cap
    lol = clause_map.get("limitation_of_liability")
    if lol and lol["detected_by"] == "heading" and not lol["risk_flags"] \
            and not any(re.search(p, text, re.IGNORECASE) for p in CAP_LANGUAGE):
        _add_flag(lol, "no_liability_cap_language", "YELLOW",
                  "Liability section found but no cap language (internal heuristic)",
                  FIX_NO_CAP, lol["line"], _body_line(lines, lol["line"]))
    return clauses


def check_missing_clauses(clauses: List[Dict]) -> List[str]:
    found = {c["type"] for c in clauses if c["detected_by"] != "risk_indicator"}
    return [c for c in STANDARD_CLAUSES if c not in found]


def compute_summary(clauses: List[Dict], missing: List[str]) -> Dict:
    counts = {"RED": 0, "YELLOW": 0, "GREEN": 0}
    for c in clauses:
        counts[c["severity"]] += 1
    if counts["RED"]:
        overall = "RED"
    elif counts["YELLOW"] or missing:
        overall = "YELLOW"
    else:
        overall = "GREEN"
    return {"RED": counts["RED"], "YELLOW": counts["YELLOW"],
            "GREEN": counts["GREEN"], "missing": len(missing), "overall": overall}


def next_actions(clauses: List[Dict], missing: List[str]) -> List[str]:
    acts = []
    for sev in ("RED", "YELLOW"):
        for c in clauses:
            for f in c["findings"]:
                if f["severity"] == sev:
                    acts.append(f"{sev} {c['description']}: {f['fix']}")
    for m in missing:
        d = CLAUSE_TYPES[m]["description"]
        acts.append(f"MISSING {d}: add a {d.lower()} clause (run redline_generator.py for draft wording).")
    return acts[:3]


def analyze_text(text: str, name: str) -> Dict:
    words = len(text.split())
    if words < MIN_WORDS:
        raise InputError(f"only {words} words read (need at least {MIN_WORDS}); not a contract")
    clauses = detect_clauses(text)
    clauses = assess_risks(text, clauses)
    if not clauses:
        raise InputError(f"no contract clauses recognised in the text (checked {len(CLAUSE_TYPES)} clause types)")
    missing = check_missing_clauses(clauses)
    summary = compute_summary(clauses, missing)
    for c in clauses:
        c.pop("detected_by", None)
    n_findings = sum(len(c["findings"]) for c in clauses) + len(missing)
    return {
        "file": name,
        "read": {"words": words, "lines": text.count("\n") + 1,
                 "clauses_recognised": len(clauses)},
        "verdict": "PASS" if n_findings == 0 else f"FIX {n_findings} issues",
        "clauses_found": clauses,
        "missing_clauses": missing,
        "risk_summary": summary,
        "overall_risk": summary["overall"],
        "next_actions": next_actions(clauses, missing),
        "limits": "Keyword and pattern matching on English text; not legal advice.",
    }


def format_text_output(result: Dict) -> str:
    r = result["read"]
    L = ["CONTRACT ANALYSIS REPORT", "=" * 50,
         f"File: {result['file']}  (read {r['words']} words, {r['lines']} lines, "
         f"{r['clauses_recognised']} clause types recognised)",
         f"Overall Risk: {result['overall_risk']}"]
    rs = result["risk_summary"]
    L.append(f"Risk Summary: RED={rs['RED']}  YELLOW={rs['YELLOW']}  GREEN={rs['GREEN']}  MISSING={rs['missing']}")
    L.append("")
    for sev in ("RED", "YELLOW", "GREEN"):
        group = [c for c in result["clauses_found"] if c["severity"] == sev]
        if not group:
            continue
        L.append(f"--- {sev} ---")
        for c in group:
            L.append(f"  [{sev}] {c['description']} ({c['type']})")
            for f in c["findings"]:
                L.append(f"    - {f['rule']} [line {f['line']}]")
                L.append(f'      Quote: "{f["quote"]}"')
                L.append(f"      Fix:   {f['fix']}")
        L.append("")
    if result["missing_clauses"]:
        L.append("--- MISSING CLAUSES ---")
        for m in result["missing_clauses"]:
            d = CLAUSE_TYPES[m]["description"]
            L.append(f"  [!] {d} ({m}) -- not found in the text; add one (see redline_generator.py)")
        L.append("")
    if result["next_actions"]:
        L.append("Next actions:")
        for i, a in enumerate(result["next_actions"], 1):
            L.append(f"  {i}. {a}")
        L.append("")
    L.append(result["verdict"])
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(
        description="Analyze contract text for clause types, missing clauses and risk indicators. "
                    "Exit 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("contract_file", nargs="?", help="Contract text file (.txt/.md), or - for stdin")
    p.add_argument("--input", dest="input_opt", help="Same as the positional path")
    p.add_argument("--format", choices=["text", "json"], default=None, help="Output format (default text)")
    p.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    p.add_argument("-o", "--output", help="Write output to file")
    args = p.parse_args()
    path = args.input_opt or args.contract_file
    if not path:
        print("error: give a contract file (positional, --input, or - for stdin)", file=sys.stderr)
        return 2
    try:
        text = read_contract(path)
        result = analyze_text(text, "stdin" if path == "-" else os.path.basename(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    as_json = args.json_output or args.format == "json"
    output = json.dumps(result, indent=2) if as_json else format_text_output(result)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output + "\n")
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"Output written to {args.output}; {result['verdict']}")
    else:
        print(output)
    return 0 if result["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
