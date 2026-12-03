#!/usr/bin/env python3
"""
Privacy Notice Compliance Checker

Validates a privacy notice text against Art. 13/14 GDPR requirements.
Checks for mandatory disclosure elements, jurisdiction-specific requirements,
and notice type-specific sections. Every finding quotes what was matched (or says
nothing matched) and gives wording to add. No score: a verdict and exit code.

Exit codes: 0 all checks pass, 1 findings, 2 unusable input.

Usage:
    python notice_compliance_checker.py privacy_notice.md
    python notice_compliance_checker.py privacy_notice.md --jurisdiction DE
    python notice_compliance_checker.py privacy_notice.md --jurisdiction FR --notice-type website
    python notice_compliance_checker.py privacy_notice.md --jurisdiction DE --notice-type employee --format json
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# Art. 13 mandatory elements with search patterns
ART13_CHECKS: List[Dict] = [
    {
        "id": "controller_identity",
        "name": "Controller identity and contact details",
        "article": "Art. 13(1)(a)",
        "patterns": [r"controller", r"who we are", r"responsible\s+(for|party)", r"data\s+controller",
                     r"operated\s+by", r"company\s+name", r"registered\s+(address|office)"],
        "weight": 10,
        "category": "mandatory",
    },
    {
        "id": "dpo_contact",
        "name": "Data Protection Officer contact details",
        "article": "Art. 13(1)(b)",
        "patterns": [r"data\s+protection\s+officer", r"\bDPO\b", r"dpo@", r"datenschutzbeauftragte"],
        "weight": 8,
        "category": "mandatory",
    },
    {
        "id": "purposes",
        "name": "Purposes of processing",
        "article": "Art. 13(1)(c)",
        "patterns": [r"purpose", r"why\s+we\s+(process|collect|use)", r"reason.*process",
                     r"we\s+(use|process|collect)\s+your\s+(personal\s+)?data"],
        "weight": 10,
        "category": "mandatory",
    },
    {
        "id": "legal_bases",
        "name": "Legal bases for processing",
        "article": "Art. 13(1)(c)",
        "patterns": [r"legal\s+basis", r"lawful\s+basis", r"Art\.?\s*6", r"legitimate\s+interest",
                     r"contractual\s+necessity", r"legal\s+obligation", r"based\s+on\s+(your\s+)?consent"],
        "weight": 10,
        "category": "mandatory",
    },
    {
        "id": "recipients",
        "name": "Recipients or categories of recipients",
        "article": "Art. 13(1)(e)",
        "patterns": [r"recipient", r"who\s+receives", r"share.*data", r"disclose.*to",
                     r"third\s+part(y|ies)", r"service\s+provider", r"processor"],
        "weight": 8,
        "category": "mandatory",
    },
    {
        "id": "transfers",
        "name": "International transfers information",
        "article": "Art. 13(1)(f)",
        "patterns": [r"transfer", r"outside\s+(the\s+)?(EU|EEA)", r"third\s+countr",
                     r"adequacy", r"standard\s+contractual", r"\bSCCs?\b"],
        "weight": 7,
        "category": "mandatory",
    },
    {
        "id": "retention",
        "name": "Retention periods or criteria",
        "article": "Art. 13(2)(a)",
        "patterns": [r"retention", r"how\s+long", r"storage\s+period", r"keep.*data",
                     r"deleted\s+after", r"retain", r"stored\s+for"],
        "weight": 8,
        "category": "mandatory",
    },
    {
        "id": "right_access",
        "name": "Right of access",
        "article": "Art. 13(2)(b) / Art. 15",
        "patterns": [r"right.*access", r"Art\.?\s*15", r"copy\s+of\s+your\s+data",
                     r"request.*access", r"obtain.*data"],
        "weight": 5,
        "category": "mandatory",
    },
    {
        "id": "right_rectification",
        "name": "Right to rectification",
        "article": "Art. 13(2)(b) / Art. 16",
        "patterns": [r"rectification", r"correction", r"Art\.?\s*16", r"correct.*data",
                     r"inaccurate"],
        "weight": 5,
        "category": "mandatory",
    },
    {
        "id": "right_erasure",
        "name": "Right to erasure",
        "article": "Art. 13(2)(b) / Art. 17",
        "patterns": [r"erasure", r"right\s+to\s+be\s+forgotten", r"Art\.?\s*17",
                     r"delet(e|ion)\s+of\s+your\s+data", r"request.*delet"],
        "weight": 5,
        "category": "mandatory",
    },
    {
        "id": "right_restriction",
        "name": "Right to restriction of processing",
        "article": "Art. 13(2)(b) / Art. 18",
        "patterns": [r"restriction", r"Art\.?\s*18", r"restrict.*process", r"limit.*process"],
        "weight": 5,
        "category": "mandatory",
    },
    {
        "id": "right_portability",
        "name": "Right to data portability",
        "article": "Art. 13(2)(b) / Art. 20",
        "patterns": [r"portability", r"Art\.?\s*20", r"machine.?readable",
                     r"structured.*format", r"transfer.*data.*to\s+another"],
        "weight": 5,
        "category": "mandatory",
    },
    {
        "id": "right_objection",
        "name": "Right to object",
        "article": "Art. 13(2)(b) / Art. 21",
        "patterns": [r"right\s+to\s+object", r"Art\.?\s*21", r"object\s+to\s+process",
                     r"Widerspruch"],
        "weight": 5,
        "category": "mandatory",
    },
    {
        "id": "right_automated",
        "name": "Automated decision-making disclosure",
        "article": "Art. 13(2)(f) / Art. 22",
        "patterns": [r"automated\s+decision", r"Art\.?\s*22", r"profiling",
                     r"automated\s+process.*legal", r"solely\s+automated"],
        "weight": 6,
        "category": "mandatory",
    },
    {
        "id": "consent_withdrawal",
        "name": "Right to withdraw consent",
        "article": "Art. 13(2)(c) / Art. 7(3)",
        "patterns": [r"withdraw.*consent", r"revoke.*consent", r"Art\.?\s*7\s*\(3\)",
                     r"withdrawal\s+does\s+not\s+affect"],
        "weight": 6,
        "category": "mandatory",
    },
    {
        "id": "sa_complaint",
        "name": "Right to complain to supervisory authority",
        "article": "Art. 13(2)(d)",
        "patterns": [r"supervisory\s+authority", r"complain", r"lodge\s+a\s+complaint",
                     r"Aufsichtsbeh", r"CNIL", r"\bICO\b", r"\bDPC\b", r"Garante",
                     r"AEPD", r"Autoriteit", r"\bAPD\b", r"\bDSB\b", r"BfDI"],
        "weight": 7,
        "category": "mandatory",
    },
]

# General quality checks
GENERAL_CHECKS: List[Dict] = [
    {
        "id": "art21_prominence",
        "name": "Art. 21 right to object is prominently displayed",
        "patterns": [r"(###|##)\s*.*(object|Widerspruch)", r"\*\*.*right\s+to\s+object.*\*\*",
                     r"prominently", r"separately\s+(from|listed)"],
        "weight": 4,
        "category": "general",
    },
    {
        "id": "no_placeholders",
        "name": "No placeholder text remaining",
        "patterns": [],  # Special check - inverse
        "weight": 5,
        "category": "general",
    },
    {
        "id": "plain_language",
        "name": "Plain language indicators",
        "patterns": [r"\b(you|your)\b(?:.|\n)*?\b(you|your)\b(?:.|\n)*?\b(you|your)\b(?:.|\n)*?\b(you|your)\b(?:.|\n)*?\b(you|your)\b"],
        "weight": 3,
        "category": "general",
    },
    {
        "id": "version_date",
        "name": "Notice has version date",
        "patterns": [r"last\s+updated", r"version\s*[:\d]", r"effective\s+date", r"updated:"],
        "weight": 3,
        "category": "general",
    },
]

# Jurisdiction-specific checks
JURISDICTION_CHECKS: Dict[str, List[Dict]] = {
    "DE": [
        {"id": "de_widerspruch", "name": "Art. 21 DSGVO Widerspruchsrecht separate section",
         "patterns": [r"Widerspruch", r"Art\.?\s*21\s*(DSGVO|GDPR)"], "weight": 5},
        {"id": "de_tdddg", "name": "TDDDG telecom/telemedia reference (if applicable)",
         "patterns": [r"TDDDG", r"TTDSG", r"Telemedien", r"telemedia"], "weight": 3},
        {"id": "de_bdsg", "name": "BDSG reference for employee/DPO provisions",
         "patterns": [r"BDSG", r"Bundesdatenschutz", r"§\s*26", r"§\s*38"], "weight": 3},
    ],
    "FR": [
        {"id": "fr_cnil", "name": "CNIL reference or guidance compliance",
         "patterns": [r"CNIL", r"Commission\s+Nationale"], "weight": 4},
        {"id": "fr_lil", "name": "Loi Informatique et Libertés reference",
         "patterns": [r"Loi\s+Informatique", r"\bLIL\b", r"Informatique\s+et\s+Libert"], "weight": 3},
    ],
    "UK": [
        {"id": "uk_ico", "name": "ICO reference as supervisory authority",
         "patterns": [r"\bICO\b", r"Information\s+Commissioner"], "weight": 4},
        {"id": "uk_gdpr_ref", "name": "UK GDPR (not EU GDPR) references",
         "patterns": [r"UK\s+GDPR", r"Data\s+Protection\s+Act\s+2018"], "weight": 3},
        {"id": "uk_pecr", "name": "PECR reference for cookies/electronic marketing",
         "patterns": [r"PECR", r"Privacy\s+and\s+Electronic\s+Communications"], "weight": 3},
    ],
    "IT": [
        {"id": "it_garante", "name": "Garante reference",
         "patterns": [r"Garante", r"garanteprivacy"], "weight": 4},
    ],
    "ES": [
        {"id": "es_aepd", "name": "AEPD reference",
         "patterns": [r"AEPD", r"Agencia\s+Espa"], "weight": 4},
        {"id": "es_lopdgdd", "name": "LOPDGDD reference",
         "patterns": [r"LOPDGDD", r"Ley\s+Org.nica\s+3/2018"], "weight": 3},
    ],
    "NL": [
        {"id": "nl_ap", "name": "AP (Autoriteit Persoonsgegevens) reference",
         "patterns": [r"Autoriteit\s+Persoons", r"\bAP\b.*persoons"], "weight": 4},
    ],
    "AT": [
        {"id": "at_dsb", "name": "DSB (Datenschutzbehörde) reference",
         "patterns": [r"\bDSB\b", r"Datenschutzbeh.rde"], "weight": 4},
    ],
    "BE": [
        {"id": "be_apd", "name": "APD/GBA reference",
         "patterns": [r"\bAPD\b", r"\bGBA\b", r"Gegevensbescherming"], "weight": 4},
    ],
    "IE": [
        {"id": "ie_dpc", "name": "DPC (Data Protection Commission) reference",
         "patterns": [r"\bDPC\b", r"Data\s+Protection\s+Commission"], "weight": 4},
    ],
}

# Type-specific checks
TYPE_CHECKS: Dict[str, List[Dict]] = {
    "website": [
        {"id": "web_cookies", "name": "Cookie/tracking technology section",
         "patterns": [r"cookie", r"tracking", r"analytics", r"pixel"], "weight": 5},
    ],
    "applicant": [
        {"id": "app_retention", "name": "Application data retention period specified",
         "patterns": [r"applicat\w*[^\n]{0,100}\d+\s*(month|year|day)", r"\d+\s*(month|year|day)[^\n]{0,100}applicat", r"talent\s+pool"], "weight": 5},
        {"id": "app_bdsg26", "name": "Employment law basis for applicant data (DE: §26 BDSG)",
         "patterns": [r"§\s*26\s*BDSG", r"employment\s+law", r"recruit.*basis"], "weight": 4},
    ],
    "employee": [
        {"id": "emp_works_council", "name": "Works council notification (DE/AT)",
         "patterns": [r"works\s+council", r"Betriebsrat", r"employee\s+representative"], "weight": 4},
        {"id": "emp_monitoring", "name": "IT monitoring disclosure",
         "patterns": [r"monitor", r"surveillance", r"BYOD", r"device\s+management"], "weight": 4},
    ],
    "b2b": [
        {"id": "b2b_art14", "name": "Art. 14 source of data disclosure",
         "patterns": [r"Art\.?\s*14", r"source.*data", r"not\s+collect.*directly",
                     r"obtained\s+from", r"indirect.*collection"], "weight": 6},
    ],
    "b2c": [
        {"id": "b2c_soft_optin", "name": "Soft opt-in rules for existing customers",
         "patterns": [r"soft\s+opt.?in", r"existing\s+customer.*market", r"similar\s+products"], "weight": 4},
    ],
}



# Concrete wording to add for each failed check (examples to adapt, not legal advice).
FIXES: Dict[str, str] = {
    "controller_identity": 'Add: "Controller: <legal name>, <registered address>, <email/phone>."',
    "dpo_contact": 'Add: "Data Protection Officer: <name or role>, dpo@<your-domain>" or, if none is required, "We have not appointed a DPO; privacy queries go to <contact>."',
    "purposes": 'Add a table of purposes: "We use your <data> to <specific purpose>."',
    "legal_bases": 'For each purpose name the basis: "Legal basis: Art. 6(1)(b) GDPR (contract)".',
    "recipients": 'Add: "We share your data with <category, e.g. hosting providers, payment processors> for <purpose>."',
    "transfers": 'Add: "We transfer data to <country> under <adequacy decision / SCCs>" or "We do not transfer your data outside the EU/EEA."',
    "retention": 'Add per category: "We keep <data> for <period> after <trigger>, then delete it."',
    "right_access": 'Add: "You can ask for a copy of your data (Art. 15 GDPR)."',
    "right_rectification": 'Add: "You can have inaccurate data corrected (Art. 16 GDPR)."',
    "right_erasure": 'Add: "You can ask us to erase your data (Art. 17 GDPR)."',
    "right_restriction": 'Add: "You can ask us to restrict processing (Art. 18 GDPR)."',
    "right_portability": 'Add: "You can receive your data in a structured, machine-readable format (Art. 20 GDPR)."',
    "right_objection": 'Add a prominent heading "Your right to object (Art. 21 GDPR)" with the full Art. 21(1) and 21(2) wording.',
    "right_automated": 'Add: "We do not make decisions based solely on automated processing that significantly affect you (Art. 22 GDPR)" or describe the logic and how to get human review.',
    "consent_withdrawal": 'Add: "Where we rely on consent you can withdraw it at any time; this does not affect earlier processing (Art. 7(3) GDPR)."',
    "sa_complaint": 'Add: "You can lodge a complaint with a supervisory authority, e.g. <authority name and URL>."',
    "art21_prominence": 'Give the right to object its own heading or bold paragraph, separate from the other rights.',
    "no_placeholders": 'Replace every [PLACEHOLDER...] / {{variable}} with real information before publishing.',
    "plain_language": 'Rewrite in second person ("you", "your") with short sentences (Recital 58).',
    "version_date": 'Add "Last updated: <date>" and a version number.',
}
FIXES.update({
    "de_widerspruch": 'Add a separate section "Widerspruchsrecht (Art. 21 DSGVO)".',
    "de_tdddg": 'Cite the TDDDG as the basis for storing or reading information on the device (cookies, SDKs).',
    "de_bdsg": 'Cite the BDSG where it applies (para. 26 for employee data, para. 38 for the DPO).',
    "fr_cnil": 'Name the CNIL as the authority to complain to, with its URL.',
    "fr_lil": 'Reference the Loi Informatique et Libertes next to the GDPR.',
    "uk_ico": 'Name the ICO (Information Commissioner) as the authority to complain to.',
    "uk_gdpr_ref": 'Refer to "UK GDPR and the Data Protection Act 2018", not only the EU GDPR.',
    "uk_pecr": 'Reference PECR for cookies and electronic marketing.',
    "it_garante": 'Name the Garante per la protezione dei dati personali as the authority to complain to.',
    "es_aepd": 'Name the AEPD as the authority to complain to.',
    "es_lopdgdd": 'Reference LOPDGDD (Ley Organica 3/2018).',
    "nl_ap": 'Name the Autoriteit Persoonsgegevens as the authority to complain to.',
    "at_dsb": 'Name the Datenschutzbehoerde (DSB) as the authority to complain to.',
    "be_apd": 'Name the APD/GBA as the authority to complain to.',
    "ie_dpc": 'Name the Data Protection Commission (DPC) as the authority to complain to.',
    "web_cookies": 'Add a cookies/tracking section listing each category, its purpose and whether consent is needed.',
    "app_retention": 'State how long application data is kept, e.g. "Application data is deleted <N> months after the process ends."',
    "app_bdsg26": 'For German applicants cite para. 26 BDSG as the basis for recruitment data.',
    "emp_works_council": 'Mention the works council (Betriebsrat) / employee representatives and what they are told.',
    "emp_monitoring": 'Disclose IT monitoring: what is logged, why, for how long, and BYOD rules.',
    "b2b_art14": 'Add a section on the source of the data (Art. 14 GDPR): who supplied it and whether it is public.',
    "b2c_soft_optin": 'Explain marketing to existing customers for similar products and how to opt out (soft opt-in).',
})


def _flags(p: str) -> int:
    return re.IGNORECASE | re.DOTALL if p.startswith("applicat") else re.IGNORECASE


def find_evidence(text: str, patterns: List[str]) -> Optional[Tuple[int, str]]:
    """Return (line_number, quoted line) of the first pattern match, else None."""
    for pattern in patterns:
        m = re.search(pattern, text, _flags(pattern))
        if m:
            line_no = text.count("\n", 0, m.start()) + 1
            line = text.splitlines()[line_no - 1].strip()
            return line_no, (line[:140] + "...") if len(line) > 140 else line
    return None


def placeholder_lines(text: str) -> List[Tuple[int, str]]:
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        if re.search(r"\[PLACEHOLDER|\{\{.*?\}\}", line, re.IGNORECASE):
            out.append((i, line.strip()[:140]))
    return out


# "combined" = one notice serving several audiences: every audience check applies.
TYPE_CHECKS["combined"] = [c for v in list(TYPE_CHECKS.values()) for c in v]


def _run(group: str, checks: List[Dict], text: str, extra: Dict) -> List[Dict]:
    results = []
    for c in checks:
        if c["id"] == "no_placeholders":
            ph = placeholder_lines(text)
            ok = not ph
            ev = None if ok else f"line {ph[0][0]}: {ph[0][1]}"
            detail = "no placeholders found" if ok else f"{len(ph)} line(s) with placeholders"
        else:
            hit = find_evidence(text, c["patterns"])
            ok = hit is not None
            ev = f"line {hit[0]}: {hit[1]}" if hit else None
            detail = "matched" if ok else "no matching wording found in the notice"
        results.append({
            "id": c["id"], "group": group, "name": c["name"],
            "article": c.get("article"), "status": "pass" if ok else "fail",
            "evidence": ev, "detail": detail,
            "fix": None if ok else FIXES.get(c["id"], "Add the missing disclosure."),
            **extra,
        })
    return results


def run_checks(text: str, jurisdiction: Optional[str] = None,
               notice_type: Optional[str] = None) -> Dict:
    items: List[Dict] = []
    items += _run("art13", ART13_CHECKS, text, {})
    items += _run("general", GENERAL_CHECKS, text, {})
    if jurisdiction in JURISDICTION_CHECKS:
        items += _run("jurisdiction", JURISDICTION_CHECKS[jurisdiction], text, {"jurisdiction": jurisdiction})
    if notice_type in TYPE_CHECKS:
        items += _run("type", TYPE_CHECKS[notice_type], text, {"notice_type": notice_type})
    failed = [i for i in items if i["status"] == "fail"]
    art13 = [i for i in items if i["group"] == "art13"]
    return {
        "verdict": "PASS" if not failed else f"FIX {len(failed)} issue{'s' if len(failed) != 1 else ''}",
        "words_read": len(text.split()),
        "checks_run": len(items),
        "art13_present": sum(1 for i in art13 if i["status"] == "pass"),
        "art13_total": len(art13),
        "failed": len(failed),
        "next_actions": [f"{i['name']}: {i['fix']}" for i in
                         sorted(failed, key=lambda i: (i["group"] != "art13", i["group"] != "general"))[:3]],
        "checks": items,
        "method": "keyword/pattern presence check (heuristic): it shows wording exists, not that it is accurate or sufficient. Legal review still required.",
    }


def format_text_report(r: Dict, file: str, jurisdiction: Optional[str], notice_type: Optional[str]) -> str:
    lines = [f"PRIVACY NOTICE CHECK: {file}",
             f"Read {r['words_read']} words; {r['checks_run']} checks"
             + (f"; jurisdiction {jurisdiction}" if jurisdiction else "")
             + (f"; type {notice_type}" if notice_type else ""),
             f"Art. 13 elements present: {r['art13_present']}/{r['art13_total']}", ""]
    for i in r["checks"]:
        if i["status"] == "fail":
            tag = i["group"].upper()
            lines.append(f"[FAIL:{tag}] {i['name']}" + (f" ({i['article']})" if i.get("article") else ""))
            if i["evidence"]:
                lines.append(f"    found: {i['evidence']}")
            else:
                lines.append(f"    found: {i['detail']}")
            lines.append(f"    fix: {i['fix']}")
    if r["failed"]:
        lines += ["", "Next actions:"] + [f"  {n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    lines += ["", r["verdict"], f"Note: {r['method']}"]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Check a privacy notice for Art. 13/14 GDPR disclosures. "
                    "Exit 0 = all checks pass, 1 = findings, 2 = unusable input."
    )
    parser.add_argument("notice_file", nargs="?", help="Path to privacy notice (markdown or text); '-' for stdin")
    parser.add_argument("--input", dest="input_opt", help="Same as the positional path")
    parser.add_argument("--jurisdiction", choices=list(JURISDICTION_CHECKS.keys()),
                        help="Jurisdiction for local requirements")
    parser.add_argument("--notice-type", choices=list(TYPE_CHECKS.keys()),
                        help="Notice type for type-specific checks")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.error = lambda msg: (print(f"BLOCKED: {msg}", file=sys.stderr), sys.exit(2))
    args = parser.parse_args()
    as_json = args.json or args.format == "json"

    path = args.input_opt or args.notice_file
    if not path:
        print("BLOCKED: no notice file given (pass a path, --input, or '-' for stdin)", file=sys.stderr)
        sys.exit(2)
    try:
        if path == "-":
            text = sys.stdin.read()
        else:
            text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"BLOCKED: cannot read {path}: {e.__class__.__name__}", file=sys.stderr)
        sys.exit(2)
    if len(text.split()) < 30:
        print(f"BLOCKED: {path} has {len(text.split())} word{"" if len(text.split()) == 1 else "s"}; a privacy notice needs at least 30 to be checked", file=sys.stderr)
        sys.exit(2)

    r = run_checks(text, args.jurisdiction, args.notice_type)
    r["file"] = path
    if as_json:
        print(json.dumps(r, indent=2))
    else:
        print(format_text_report(r, path, args.jurisdiction, args.notice_type))
    sys.exit(0 if r["failed"] == 0 else 1)


if __name__ == "__main__":
    main()
