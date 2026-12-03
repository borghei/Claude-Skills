#!/usr/bin/env python3
"""Student Data Compliance Checker.

Reads a plain-text edtech product description, finds which student-data regimes
it likely touches (keyword heuristic), and checks whether the description states
a safeguard for each one. A regime that is triggered but has no stated safeguard
is a finding, quoted from the input, with a concrete fix.

Usage:
    python3 student_data_compliance_checker.py description.txt
    python3 student_data_compliance_checker.py description.txt --format json
    cat description.txt | python3 student_data_compliance_checker.py -

Exit codes: 0 every triggered regime has a stated safeguard, 1 at least one
regime lacks one, 2 unusable input (missing, unreadable, empty, no education terms).

Keyword matching is an internal heuristic, not a legal determination.
"""

import argparse
import json
import re
import sys
from pathlib import Path

DISCLAIMER = "Keyword scan of your own description. Orientation only, not legal advice."

# Terms that show the text describes an education product at all.
EDU_TERMS = re.compile(
    r"\b(student|students|learner|learners|school|schools|district|teacher|teachers|"
    r"classroom|k[- ]?12|kindergarten|elementary|university|college|course|courses|"
    r"curriculum|lms|sis|education|educational|edtech|training|l&d|tutor\w*)\b", re.I)

REGIMES = [
    {
        "id": "FERPA",
        "regime": "FERPA (US Family Educational Rights and Privacy Act)",
        "triggers": [
            r"\b(student records?|education records?|grades|transcripts?|gpa|attendance)\b",
            r"\b(school districts?|districts?|public schools?|charter schools?|colleges?|universities)\b",
            r"\b(k[- ]?12|kindergarten|elementary|middle school|high school)\b",
            r"\b(lms|sis|student information system|learning management)\b",
        ],
        "safeguards": [
            r"school official", r"legitimate educational interest",
            r"data privacy agreement", r"\bsdpa\b", r"\bndpa\b", r"\bdpa\b",
            r"no re-?disclosure", r"directory information",
        ],
        "fix": "State in the description that the school or district is the controller and the vendor acts as a 'school official' with a legitimate educational interest under a signed Student Data Privacy Agreement; add the SDPA to the inventory in assets/sdpa_inventory_template.md.",
    },
    {
        "id": "COPPA",
        "regime": "COPPA (US Children's Online Privacy Protection Act, children under 13)",
        "triggers": [
            r"\b(under 13|under age 13|children under|minors?|kids|children|child|toddlers?|preschool)\b",
            r"\b(elementary|kindergarten|grades? [1-5])\b",
        ],
        "safeguards": [
            r"verifiable parental consent", r"parental consent", r"school authori[sz]ation",
            r"school consent", r"age[- ]?gate", r"on behalf of the school",
        ],
        "fix": "Say which basis covers under-13 users: school authorization for in-school educational use, or verifiable parental consent for direct-to-learner use. Add the matching consent flow to the product description.",
    },
    {
        "id": "GDPR-K",
        "regime": "GDPR / GDPR-K (EU residents; child consent age 13-16 depends on member state)",
        "triggers": [
            r"\b(eu|europe|european union|gdpr|eea|germany|france|italy|spain|netherlands|ireland)\b",
            r"\b(eu students|european students|eu schools)\b",
        ],
        "safeguards": [
            r"standard contractual clauses", r"\bsccs?\b", r"data processing agreement",
            r"\bdpia\b", r"article 8", r"eu representative", r"lawful basis", r"data protection impact",
        ],
        "fix": "Name the lawful basis, add a data processing agreement and transfer mechanism (SCCs) for EU customers, and record the child-consent age per country you sell in.",
    },
    {
        "id": "STATE",
        "regime": "US state student-privacy laws (SOPIPA, NY Ed Law 2-d, SOPPA and others)",
        "triggers": [
            r"\b(sopipa|soppa|ed law 2-d|california|illinois|new york|texas|connecticut|colorado)\b",
            r"\b(student privacy|student data law)\b",
        ],
        "safeguards": [
            r"data privacy agreement", r"\bsdpa\b", r"\bndpa\b", r"parents'? bill of rights",
            r"no targeted advertising", r"no sale of student data", r"does not sell student data",
        ],
        "fix": "List each state you sell in and the agreement it requires (for example a signed SDPA or NY Ed Law 2-d supplemental information) and state that student data is not sold or used for targeted advertising.",
    },
    {
        "id": "HIGHER-ED-L&D",
        "regime": "Higher education and corporate L&D (FERPA for institutions; CCPA/CPRA and GDPR for employers)",
        "triggers": [
            r"\b(undergraduate|graduate|higher education|higher ed)\b",
            r"\b(corporate|enterprise|workforce|employees?|professional development|l&d|learning and development)\b",
        ],
        "safeguards": [
            r"school official", r"data processing agreement", r"\bdpa\b", r"\bccpa\b",
            r"\bcpra\b", r"privacy notice", r"service provider",
        ],
        "fix": "For institutions, document the school-official arrangement; for employers, document a data processing agreement and CCPA/CPRA service-provider terms.",
    },
]


def sentences(text):
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [p.strip() for p in parts if p.strip()]


def scan(text):
    sents = sentences(text)
    findings, covered = [], []
    for r in REGIMES:
        quote, terms = None, []
        for s in sents:
            hits = [m.group(0).lower() for p in r["triggers"] for m in re.finditer(p, s, re.I)]
            if hits:
                terms += hits
                quote = quote or s
        if not terms:
            continue
        safe = sorted({m.group(0).lower() for p in r["safeguards"] for m in re.finditer(p, text, re.I)})
        entry = {"id": r["id"], "regime": r["regime"], "matched_terms": sorted(set(terms))[:6],
                 "quote": quote[:240], "safeguards_stated": safe}
        if safe:
            covered.append(entry)
        else:
            entry["rule"] = "Heuristic: a triggered regime needs at least one stated safeguard in the description."
            entry["fix"] = r["fix"]
            findings.append(entry)
    return findings, covered


def read_input(arg):
    try:
        if arg == "-":
            return sys.stdin.read()
        p = Path(arg)
        if not p.is_file():
            raise ValueError(f"file not found: {arg}")
        return p.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"not a UTF-8 text file: {arg}")
    except OSError as e:
        raise ValueError(f"cannot read {arg}: {e.strerror}")


def render_text(res):
    L = [f"Student Data Compliance Scan ({res['words']} words, {res['sentences']} sentences read)", ""]
    for i, f in enumerate(res["findings"], 1):
        L += [f"{i}. MISSING SAFEGUARD: {f['regime']}",
              f"   Quote: \"{f['quote']}\"",
              f"   Matched: {', '.join(f['matched_terms'])}",
              f"   Rule: {f['rule']}",
              f"   Fix: {f['fix']}", ""]
    for c in res["covered"]:
        L.append(f"OK: {c['regime']} (safeguards stated: {', '.join(c['safeguards_stated'])})")
    if res["covered"]:
        L.append("")
    if res["next_actions"]:
        L.append("Next actions:")
        L += [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
        L.append("")
    L.append(f"Note: {DISCLAIMER}")
    L.append(res["verdict"])
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Scan an edtech product description for student-data regimes and whether it states a safeguard for each.")
    ap.add_argument("description", help="Path to a text file describing the product ('-' for stdin)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format

    try:
        text = read_input(args.description)
    except ValueError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    if not text.strip():
        print("BLOCKED: description is empty", file=sys.stderr)
        return 2
    if len(EDU_TERMS.findall(text)) < 2:
        print("BLOCKED: no education terms found (need at least two such as student, school, learner, course); describe the product and who uses it", file=sys.stderr)
        return 2

    findings, covered = scan(text)
    actions = [f"{f['id']}: {f['fix']}" for f in findings][:3]
    if findings:
        verdict = f"FIX {len(findings)} issue(s): triggered regime(s) without a stated safeguard"
    elif covered:
        verdict = f"PASS: {len(covered)} regime(s) triggered, each with a stated safeguard"
    else:
        verdict = "PASS: no student-data regime keywords triggered (heuristic; vague wording can hide one)"
    res = {"verdict": verdict, "words": len(text.split()), "sentences": len(sentences(text)),
           "findings": findings, "covered": covered, "next_actions": actions, "disclaimer": DISCLAIMER}
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
