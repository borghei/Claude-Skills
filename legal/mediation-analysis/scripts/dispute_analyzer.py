#!/usr/bin/env python3
"""
Dispute Analyzer

Reads a dispute description and reports what it actually contains: parties,
claim types, money amounts, dated events, evidence references and interest
keywords. Then lists the gaps that would stop a mediation analysis, each one
with the text it concerns and a concrete fix.

Usage:
    python3 dispute_analyzer.py dispute.txt
    python3 dispute_analyzer.py --input dispute.txt --format json
    python3 dispute_analyzer.py --text "Acme Ltd v Beta Inc. Acme claims ..."
    cat dispute.txt | python3 dispute_analyzer.py -

Exit codes: 0 description is complete enough to analyse, 1 gaps found,
2 unusable input (missing, empty, unreadable, or not a dispute description).
"""

import argparse
import json
import re
import sys
from typing import Any, Dict, List

PARTY_ROLES = [
    "plaintiff", "claimant", "petitioner", "applicant", "complainant",
    "defendant", "respondent", "opposing party",
    "company", "employer", "employee", "tenant", "landlord", "buyer", "seller",
    "contractor", "client", "vendor", "supplier", "customer", "insured",
    "insurer", "licensor", "licensee",
]
CLAIMANT_ROLES = {"plaintiff", "claimant", "petitioner", "applicant", "complainant"}

CLAIM_PATTERNS: Dict[str, List[str]] = {
    "breach_of_contract": [r"\bbreach(?:ed)?\s+(?:of\s+)?(?:the\s+)?(?:contract|agreement)\b",
                           r"\bfail(?:ed|ure)\s+to\s+(?:perform|deliver|pay)\b",
                           r"\bnon-?performance\b", r"\bcontractual\s+(?:breach|violation)\b"],
    "negligence": [r"\bnegligen(?:ce|t)\b", r"\bduty\s+of\s+care\b", r"\breasonable\s+care\b"],
    "employment": [r"\bwrongful(?:ly)?\s+(?:termination|dismissal|dismissed|terminated)\b",
                   r"\bdiscriminat", r"\bharass", r"\bunfair\s+(?:dismissal|treatment)\b"],
    "intellectual_property": [r"\binfring", r"\btrademark\b", r"\bcopyright\b", r"\bpatent\b",
                              r"\btrade\s+secret\b", r"\bmisappropriat"],
    "property": [r"\bland(?:lord|lady)\b", r"\btenant\b", r"\blease\b", r"\beviction\b",
                 r"\bproperty\s+(?:damage|dispute)\b"],
    "debt_collection": [r"\bunpaid\b", r"\bdebt\b", r"\bowed\b", r"\bowes\b",
                        r"\bpayment\s+(?:due|owed|outstanding)\b", r"\boverdue\b"],
    "personal_injury": [r"\bpersonal\s+injury\b", r"\bbodily\s+harm\b",
                        r"\bmedical\s+(?:expenses|bills)\b", r"\binjured\b"],
    "professional_liability": [r"\bmalpractice\b", r"\bprofessional\s+(?:negligence|liability)\b",
                               r"\bfiduciary\b", r"\bstandard\s+of\s+care\b"],
}

CURRENCY = r"(?:USD|EUR|GBP|CAD|AUD|CHF)"
MONEY_PATTERN = re.compile(
    rf"(?:{CURRENCY}\s?\d[\d,]*(?:\.\d{{1,2}})?(?:\s?(?:million|thousand|[MKk])\b)?"
    rf"|[$€£]\s?\d[\d,]*(?:\.\d{{1,2}})?(?:\s?(?:million|thousand|[MKk])\b)?"
    rf"|\d[\d,]*(?:\.\d{{1,2}})?\s?(?:million|thousand)?\s?{CURRENCY}\b)",
    re.IGNORECASE,
)

MONTHS = ("January|February|March|April|May|June|July|August|September|October|November|December")
DATE_PATTERN = re.compile(
    rf"\b(?:\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}|"
    rf"(?:{MONTHS})\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+(?:{MONTHS})\s+\d{{4}}|(?:{MONTHS})\s+\d{{4}})",
    re.IGNORECASE,
)

EVIDENCE_PATTERNS = [
    (r"\b(?:exhibit|evidence)\s+[A-Z\d]+\b", "formal_exhibit"),
    (r"\b(?:emails?|correspondence|letters?)\b", "correspondence"),
    (r"\b(?:contract|agreement)\s+(?:dated|signed|executed)\b", "contract"),
    (r"\binvoices?\b", "invoice"),
    (r"\bwitness(?:es)?\b", "witness"),
    (r"\bexpert\s+(?:report|opinion|testimony)\b", "expert"),
    (r"\bphoto(?:graph)?s?\b", "photograph"),
    (r"\brecordings?\b", "recording"),
    (r"\bbank\s+(?:statements?|records?)\b", "financial_record"),
    (r"\bmedical\s+records?\b", "medical_record"),
    (r"\bdelivery\s+(?:note|receipt|log)s?\b", "delivery_record"),
]

INTEREST_PATTERNS: Dict[str, List[str]] = {
    "legal": [r"\bright\b", r"\bentitle", r"\bliabilit", r"\bobligat", r"\bprecedent\b"],
    "commercial": [r"\bbusiness\b", r"\brevenue\b", r"\bprofit\b", r"\bcosts?\b",
                   r"\bmarket\b", r"\breputation\b", r"\bfinancial\b"],
    "relational": [r"\brelationship\b", r"\bpartnership\b", r"\bongoing\b",
                   r"\bfuture\s+(?:business|dealings|work)\b", r"\btrust\b"],
    "emotional": [r"\bfairness\b", r"\brespect\b", r"\backnowledg", r"\bapolog",
                  r"\bfrustrat", r"\bangry\b", r"\bdisappoint", r"\bprinciple\b"],
    "procedural": [r"\bspeed", r"\bquick", r"\bprivacy\b", r"\bconfidential",
                   r"\bcontrol\b", r"\bavoid\s+(?:court|litigation|trial)\b"],
}

MIN_WORDS = 8


class InputError(Exception):
    pass


def sentences_of(text: str) -> List[str]:
    protected = text
    for abbr in ["Mr.", "Mrs.", "Ms.", "Dr.", "Jr.", "Sr.", "No.", "Art.", "Sec.", "Ltd.", "Inc.", "v."]:
        protected = protected.replace(abbr, abbr.replace(".", "<DOT>"))
    parts = re.split(r"(?<=[.!?])\s+|\n+", protected)
    return [p.replace("<DOT>", ".").strip() for p in parts if p.strip()]


def extract_parties(text: str) -> List[Dict[str, str]]:
    parties: List[Dict[str, str]] = []
    seen = set()

    def add(name: str, role: str, quote: str) -> None:
        key = name.lower()
        if key not in seen:
            seen.add(key)
            parties.append({"name": name, "role": role, "quote": quote[:120]})

    m = re.search(r"([A-Z][\w&.,' -]{1,60}?)\s+(?:v\.?|vs\.?|versus)\s+([A-Z][\w&.,' -]{1,60}?)(?=[.;:(\n]|$|\s{2})", text)
    if m:
        add(m.group(1).strip(" ,"), "claimant", m.group(0))
        add(m.group(2).strip(" ,"), "respondent", m.group(0))
    for m in re.finditer(r"\b([Pp]arty\s+[A-Z])\b", text):
        add(m.group(1).title(), "unspecified", m.group(0))
    low = text.lower()
    has_named = bool(parties)
    for role in PARTY_ROLES:
        if has_named:
            break
        mm = re.search(rf"\b(?:the\s+)?{role}\b", low)
        if mm:
            add(role.title(), "claimant" if role in CLAIMANT_ROLES else "respondent"
                if role in ("defendant", "respondent", "opposing party") else "role-only", mm.group())
    return parties


def extract_claims(sents: List[str]) -> List[Dict[str, str]]:
    claims = []
    for ctype, pats in CLAIM_PATTERNS.items():
        done = False
        for s in sents:
            for p in pats:
                m = re.search(p, s, re.IGNORECASE)
                if m:
                    claims.append({"type": ctype, "matched": m.group(), "quote": s[:200]})
                    done = True
                    break
            if done:
                break
    return claims


def extract_all(sents: List[str], pats) -> List[Dict[str, str]]:
    out = []
    for s in sents:
        for m in pats.finditer(s):
            out.append({"value": m.group().strip(), "quote": s[:200]})
    return out


def extract_evidence(sents: List[str]) -> List[Dict[str, str]]:
    out = []
    for s in sents:
        for pat, etype in EVIDENCE_PATTERNS:
            m = re.search(pat, s, re.IGNORECASE)
            if m and not any(o["type"] == etype and o["reference"].lower() == m.group().lower() for o in out):
                out.append({"type": etype, "reference": m.group(), "quote": s[:200]})
    return out


def extract_interests(text: str) -> Dict[str, List[str]]:
    found: Dict[str, List[str]] = {}
    for cat, pats in INTEREST_PATTERNS.items():
        hits = sorted({m.group().lower() for p in pats for m in re.finditer(p, text, re.IGNORECASE)})
        if hits:
            found[cat] = hits
    return found


def build_findings(a: Dict[str, Any], first: str) -> List[Dict[str, str]]:
    f: List[Dict[str, str]] = []
    named = [p for p in a["parties"] if p["role"] != "role-only"]
    if len(a["parties"]) < 2:
        only = a["parties"][0]["quote"] if a["parties"] else first
        f.append({"rule": "two parties named", "quote": only,
                  "fix": "Name both sides, e.g. 'Acme Ltd (claimant) v Beta Inc (respondent)', so positions can be mapped per party."})
    elif not named:
        f.append({"rule": "parties named", "quote": a["parties"][0]["quote"],
                  "fix": "Only role words were found. Replace 'the buyer'/'the seller' with the real names at least once."})
    if not a["claims"]:
        f.append({"rule": "claim type identifiable", "quote": first,
                  "fix": "State the legal basis in one sentence, e.g. 'Claimant alleges breach of contract for failure to deliver by 1 March 2026.'"})
    if not a["amounts"]:
        f.append({"rule": "amount stated", "quote": first,
                  "fix": "Add the claimed amount with a currency, e.g. 'Claimant seeks USD 250,000'. settlement_calculator.py needs it."})
    if not a["timeline"]:
        f.append({"rule": "dated events", "quote": first,
                  "fix": "Add at least the contract date, the trigger event and the date the dispute was raised, e.g. 'On 14 May 2026 ...'."})
    if not a["evidence"]:
        f.append({"rule": "evidence referenced", "quote": first,
                  "fix": "Name the documents each side relies on, e.g. 'the signed contract', 'email of 3 June 2026', 'Exhibit A'."})
    if not a["interests"]:
        f.append({"rule": "interests visible", "quote": first,
                  "fix": "Say why each side wants the outcome (relationship, reputation, speed, privacy, acknowledgment), not only what it demands."})
    return f


def analyze(text: str) -> Dict[str, Any]:
    words = re.findall(r"[A-Za-z]{2,}", text)
    if len(words) < MIN_WORDS:
        raise InputError(f"input has {len(words)} words; a dispute description needs at least {MIN_WORDS}")
    sents = sentences_of(text)
    a: Dict[str, Any] = {
        "read": {"characters": len(text), "words": len(text.split()), "sentences": len(sents)},
        "parties": extract_parties(text),
        "claims": extract_claims(sents),
        "amounts": extract_all(sents, MONEY_PATTERN),
        "timeline": extract_all(sents, DATE_PATTERN),
        "evidence": extract_evidence(sents),
        "interests": extract_interests(text),
    }
    if not (a["claims"] or a["amounts"] or a["timeline"] or a["evidence"] or
            a["parties"] or a["interests"]):
        raise InputError("text does not read as a dispute description (no claim, amount, date, evidence or named party found)")
    a["findings"] = build_findings(a, sents[0][:120] if sents else text[:120])
    a["verdict"] = "PASS" if not a["findings"] else f"FIX {len(a['findings'])} gap{'s' if len(a['findings']) != 1 else ''}"
    nxt = []
    for fnd in a["findings"][:3]:
        nxt.append(fnd["fix"])
    if not nxt:
        nxt = ["Run scripts/settlement_calculator.py with the claimed amount, each side's litigation costs and your probability estimate.",
               "Map each party's interests using the categories found below."]
    a["next_actions"] = nxt[:3]
    return a


def render_text(a: Dict[str, Any]) -> str:
    L = [a["verdict"], ""]
    r = a["read"]
    L.append(f"Read: {r['words']} words, {r['sentences']} sentences")
    L.append(f"\nParties ({len(a['parties'])})")
    for p in a["parties"]:
        L.append(f"  - {p['name']} [{p['role']}]  \"{p['quote']}\"")
    if not a["parties"]:
        L.append("  none found")
    L.append(f"\nClaims ({len(a['claims'])})")
    for c in a["claims"]:
        L.append(f"  - {c['type']}: \"{c['quote'][:140]}\"")
    L.append(f"\nAmounts ({len(a['amounts'])})")
    for m in a["amounts"]:
        L.append(f"  - {m['value']}: \"{m['quote'][:120]}\"")
    L.append(f"\nTimeline ({len(a['timeline'])})")
    for d in a["timeline"]:
        L.append(f"  - {d['value']}: \"{d['quote'][:120]}\"")
    L.append(f"\nEvidence ({len(a['evidence'])})")
    for e in a["evidence"]:
        L.append(f"  - [{e['type']}] {e['reference']}")
    L.append("\nInterest keywords (keyword match, heuristic; confirm with the parties)")
    for cat, kws in a["interests"].items():
        L.append(f"  - {cat}: {', '.join(kws)}")
    if not a["interests"]:
        L.append("  none found")
    if a["findings"]:
        L.append("\nGaps")
        for i, fd in enumerate(a["findings"], 1):
            L.append(f"  {i}. {fd['rule']} -- \"{fd['quote']}\"\n     Fix: {fd['fix']}")
    L.append("\nNext actions")
    for i, n in enumerate(a["next_actions"], 1):
        L.append(f"  {i}. {n}")
    L.append("\n" + a["verdict"])
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser(description="Read a dispute description and report parties, claims, amounts, dates, evidence and gaps.")
    ap.add_argument("file", nargs="?", help="dispute description file, or - for stdin")
    ap.add_argument("--input", "-i", help="dispute description file (same as the positional argument)")
    ap.add_argument("--text", "-t", help="inline dispute text")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", help="also write the report to this file")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        src = args.input or args.file
        if args.text is not None:
            text = args.text
        elif src == "-":
            text = sys.stdin.read()
        elif src:
            try:
                with open(src, "r", encoding="utf-8") as fh:
                    text = fh.read()
            except FileNotFoundError:
                raise InputError(f"file not found: {src}")
            except (UnicodeDecodeError, IsADirectoryError, PermissionError) as e:
                raise InputError(f"cannot read {src} as UTF-8 text: {e.__class__.__name__}")
        else:
            raise InputError("no input: give a file, --input, --text or - for stdin")
        if not text.strip():
            raise InputError("input is empty")
        a = analyze(text)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    out = json.dumps(a, indent=2, ensure_ascii=False) if fmt == "json" else render_text(a)
    print(out)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as fh:
                fh.write(out + "\n")
        except OSError as e:
            print(f"BLOCKED: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
    return 1 if a["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
