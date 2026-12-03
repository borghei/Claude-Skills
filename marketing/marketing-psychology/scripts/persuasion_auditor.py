#!/usr/bin/env python3
"""Persuasion auditor: checks copy against Cialdini's principles.

Reports claims that are unverifiable (proof with no source, scarcity with no date)
and core principles with no evidence in the copy, each with a paste-ready fix.

Usage:
    python3 persuasion_auditor.py page.html
    python3 persuasion_auditor.py page.txt --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing/unreadable/under 15 words).
"""
import argparse
import re
import sys

sys.path.insert(0, __import__("os").path.dirname(__file__))
from psy_common import DATE_RE, add_format_args, emit, finding, load_copy, render_findings, scan  # noqa: E402

I = re.IGNORECASE
PRINCIPLES = {
    "reciprocity": [re.compile(r"\b(free (?:[\w-]+ ){0,3}(guide|tool|audit|template|ebook|download|trial|checklist)|complimentary|bonus)\b", I)],
    "commitment_consistency": [re.compile(r"\b(step 1|get started|first step|quiz|assessment|your progress|pick up where)\b", I)],
    "social_proof": [
        re.compile(r"\b\d[\d,]*\+?\s+(?:\w+\s+){0,2}(teams|companies|customers|users|businesses|people|clients)\b", I),
        re.compile(r"\b(testimonial|\d(\.\d)?\s*/\s*5|\d(\.\d)?\s+stars|most popular|best.?seller|top rated)\b", I),
        re.compile(r"[\"“][^\"”]{15,}[\"”]\s*[-—–]\s*[A-Z]\w+"),
    ],
    "authority": [
        re.compile(r"\b(certified|award[- ]winning|featured in|as seen (in|on)|accredited|published in|author of)\b", I),
        re.compile(r"\b\d+\+?\s+years\b", I),
        re.compile(r"\b(forbes|techcrunch|bloomberg|y combinator|gartner|g2)\b", I),
    ],
    "liking": [re.compile(r"\b(our story|meet the team|built by|founded by|made for|we believe)\b", I)],
    "scarcity": [
        re.compile(r"\b(limited|only \d+|last chance|ends? (soon|today|tonight)|expires|deadline|sold out|few (left|remaining))\b", I),
        re.compile(r"\b\d+\s+(spots|seats|slots)\s+(left|remaining|available)\b", I),
    ],
    "unity": [re.compile(r"\b(community|fellow \w+|people like you|your peers|members?)\b", I)],
}
CORE_FIXES = {
    "social_proof": ("No social proof found.",
                     'Add one specific, sourced line near the CTA, e.g. "Used by 1,240 finance teams (customer count, <month year>) - “<named customer quote>”, <Name>, <Role>, <Company>".'),
    "authority": ("No authority signal found.",
                  'Add one verifiable credential, e.g. "Certified <standard>, audited <year>" or "Featured in <publication>, <month year>" with a link.'),
    "reciprocity": ("Nothing is offered before the ask.",
                    'Offer a no-signup asset next to the CTA, e.g. "Free <asset> - no card needed" and link it.'),
}
BASIS_CIALDINI = "Cialdini, Influence (1984; 2021 ed. adds Unity)"


def audit(plain, words):
    found, findings = {}, []
    for name, pats in PRINCIPLES.items():
        hits = scan(plain, pats)
        if hits:
            found[name] = [h[0] for h in hits][:5]
    for name, (issue, fix) in CORE_FIXES.items():
        if name not in found:
            findings.append(finding(f"missing-{name.replace('_', '-')}", f"(absent in {words} words read)", issue, fix, BASIS_CIALDINI + "; internal heuristic that conversion copy needs it"))
    # social proof claims with no source/date
    for text, sent in scan(plain, PRINCIPLES["social_proof"]):
        if re.search(r"\b\d[\d,]*\+?\s+(?:\w+\s+){0,2}(teams|companies|customers|users|businesses|people|clients)\b", text, I):
            if not re.search(r"\b(20\d\d|as of|source|according|survey|g2|capterra|trustpilot)\b", sent, I):
                findings.append(finding("unsourced-proof", sent,
                                        f'"{text}" has no date or source.',
                                        f'Rewrite as "{text} (<source>, <month year>)", or remove it if the number cannot be verified.',
                                        "Advertising-substantiation principle (FTC Guides, 16 CFR 255); internal check"))
    # scarcity without a date
    seen = set()
    for text, sent in scan(plain, PRINCIPLES["scarcity"]):
        if sent in seen:
            continue
        seen.add(sent)
        if not DATE_RE.search(sent):
            findings.append(finding("unverifiable-scarcity", sent,
                                    f'"{text}" gives no concrete date or cause, so a reader cannot tell it is real.',
                                    f'State the real constraint: "Cohort closes <date>; <n> seats because <reason>". If it is not real, delete the line.',
                                    "Fake urgency is a dark pattern (FTC 'Bringing Dark Patterns to Light', 2022)"))
    return {
        "read": f"{words} words",
        "principles_found": found,
        "principles_not_found": [n for n in PRINCIPLES if n not in found],
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def text_out(r):
    lines = ["Persuasion audit (Cialdini)"]
    lines.append("Found: " + (", ".join(f"{k} ({v[0]!r})" for k, v in r["principles_found"].items()) or "none"))
    lines.append("Not found: " + (", ".join(r["principles_not_found"]) or "none"))
    return render_findings(r, lines[0], lines[1:])


def main():
    ap = argparse.ArgumentParser(description="Audit marketing copy for persuasion principles. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("file", help="text or HTML file with at least 15 words of copy")
    add_format_args(ap)
    a = ap.parse_args()
    plain, words = load_copy(a.file)
    emit(audit(plain, words), a.format, text_out)


if __name__ == "__main__":
    main()
