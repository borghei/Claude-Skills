#!/usr/bin/env python3
"""
Proptech Market Segment Classifier — classify a proptech business description
into one or more segments and surface regulatory considerations.

Usage:
    python market_segment_classifier.py description.txt
    python market_segment_classifier.py description.txt --format json
    python market_segment_classifier.py - < description.txt

Exit codes: 0 one clear primary segment, 1 findings (no segment detected, or
no dominant segment), 2 unusable input (missing, unreadable, empty, too short).
"""

import argparse
import json
import re
import sys
from pathlib import Path


SEGMENTS = [
    {
        "name": "Transaction",
        "patterns": [
            r"\b(iBuyer|instant buy|cash offer|cash buyer|sell my home|home buying|home buyer)\b",
            r"\b(brokerage|broker|listing agent|buyer's agent|buying agent|selling agent)\b",
            r"\b(transaction coordinator|escrow|closing process)\b",
            r"\b(marketplace for (?:homes|properties|real estate))\b",
        ],
        "regulatory": "Real estate brokerage license required (state-by-state). Antitrust scrutiny on commission structures. RESPA on settlement-service kickbacks. Fair housing compliance.",
        "business_model": "Commission-based, take-rate, or markup on iBuyer transactions. Capital-intensive at iBuyer scale.",
    },
    {
        "name": "Listings & Search",
        "patterns": [
            r"\b(MLS|listing|listings|home search|property search|find a home)\b",
            r"\b(valuation|AVM|automated valuation|comparables|home value)\b",
            r"\b(Zillow|Redfin|Trulia|Realtor\.com)\b",
        ],
        "regulatory": "MLS access requires broker membership or syndication agreement (IDX/VOW/RESO Web API). State display rules. Fair housing on ranking and recommendations.",
        "business_model": "Lead-gen to agents (per-lead or referral fees), advertising, premium listings, brokerage adjacent.",
    },
    {
        "name": "Financing",
        "patterns": [
            r"\b(mortgage|mortgage tech|home loan|home financing|origination|originator)\b",
            r"\b(refinanc(?:e|ing)|HELOC|home equity)\b",
            r"\b(rent[- ]to[- ]own|alternative financing|fractional ownership|home equity (?:investment|sharing))\b",
            r"\b(down payment assistance|DPA)\b",
        ],
        "regulatory": "Mortgage origination requires NMLS license + state lender licenses. CFPB oversight. RESPA for settlement services. State-by-state lending rules. Fair lending (ECOA / HMDA).",
        "business_model": "Origination fees, broker fees, interest rate spread, or fee-for-service.",
    },
    {
        "name": "Property Management",
        "patterns": [
            r"\b(property management|property manager|landlord|rental property)\b",
            r"\b(multifamily|apartment|tenant|lease|leasing)\b",
            r"\b(short[- ]term rental|STR|vacation rental|Airbnb host)\b",
            r"\b(operating expense|opex|maintenance request|work order)\b",
        ],
        "regulatory": "Property management licenses (varies by state — some require, some don't). Fair housing in screening. State landlord-tenant laws on screening, deposits, evictions. Local STR regulations.",
        "business_model": "% of rent collected, SaaS per-unit/month, transaction fees on services.",
    },
    {
        "name": "Services (Insurance, Title, Escrow, Inspection)",
        "patterns": [
            r"\b(title insurance|title company|escrow|escrow services)\b",
            r"\b(home inspection|property inspection|inspector)\b",
            r"\b(home insurance|homeowners insurance|landlord insurance)\b",
            r"\b(home warranty|home warranties)\b",
            r"\b(moving services|movers)\b",
        ],
        "regulatory": "Title and escrow are licensed services in most states. Insurance requires producer/agency licenses (state-by-state). RESPA Section 8 prohibits kickbacks for referrals to settlement services.",
        "business_model": "Fee per transaction, commission on insurance premiums, referral fees (subject to RESPA).",
    },
    {
        "name": "Data & Infrastructure (B2B SaaS)",
        "patterns": [
            r"\b(CRM for (?:agents|brokers|real estate))\b",
            r"\b(MLS data|property data|real estate data)\b",
            r"\b(SaaS for (?:brokerages|agents|landlords|property managers))\b",
            r"\b(real estate API|property API|API for (?:agents|brokers|brokerages|lenders|property managers))\b",
        ],
        "regulatory": "Lower direct regulatory exposure, but customers (brokerages, lenders) face their own; product must support their compliance. Fair lending / fair housing implications if your data feeds decision-making.",
        "business_model": "SaaS subscription, per-seat, per-user, per-transaction.",
    },
    {
        "name": "Commercial Real Estate (CRE)",
        "patterns": [
            r"\b(commercial real estate|CRE|office space|industrial real estate|warehouse|logistics real estate)\b",
            r"\b(REIT|real estate investment trust|institutional investor)\b",
            r"\b(net lease|triple net|NNN|cap rate|capitalization rate)\b",
        ],
        "regulatory": "Different from residential — sophisticated parties, fewer consumer-protection rules, but securities (REITs, syndications) apply.",
        "business_model": "Subscription, transaction, advisory fees, asset management fees.",
    },
]


MIN_WORDS = 8
DOMINANCE = 0.5  # primary segment must hold >= 50% of all keyword hits (internal heuristic)

NEXT_SEGMENT_FIX = {
    "Transaction": "State in one sentence whether you will hold a brokerage license, partner with a licensed broker, or stay outside the transaction.",
    "Listings & Search": "State where listing data comes from (IDX/VOW/RESO Web API feed or broker membership) and which MLSs.",
    "Financing": "State whether you originate (NMLS + state licenses) or refer to a licensed lender; referral fees fall under RESPA Section 8.",
    "Property Management": "State the states you operate in and whether each requires a property-management license.",
    "Services (Insurance, Title, Escrow, Inspection)": "State which service you perform yourself versus refer; referral payments for settlement services fall under RESPA Section 8.",
    "Data & Infrastructure (B2B SaaS)": "Name the customer type (brokerage, lender, landlord) and which of their compliance duties your product touches.",
    "Commercial Real Estate (CRE)": "State asset class and whether any product involves securities (REIT, syndication) rather than software only.",
}


def classify(text):
    matched = []
    for segment in SEGMENTS:
        hits = []
        for pattern in segment["patterns"]:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                hits.append(m.group(0).lower())
        if hits:
            counts = {}
            for h in hits:
                counts[h] = counts.get(h, 0) + 1
            top = sorted(counts, key=lambda k: (-counts[k], k))[:5]
            matched.append({
                "segment": segment["name"],
                "hits": len(hits),
                "matched_terms": top,
                "regulatory_considerations": segment["regulatory"],
                "business_model_pattern": segment["business_model"],
            })
    matched.sort(key=lambda m: -m["hits"])
    return matched


def build_report(text):
    words = len(text.split())
    segments = classify(text)
    total = sum(s["hits"] for s in segments)
    findings = []
    primary = None
    if not segments:
        findings.append({
            "rule": "no-segment-detected",
            "quote": text.strip()[:120],
            "threshold": "at least 1 proptech keyword",
            "fix": "Rewrite the description to name what the product does, who pays, and which transaction step it touches, e.g. 'We sell SaaS for property managers to collect rent and route work orders.'",
        })
    else:
        top = segments[0]
        share = top["hits"] / total
        if share >= DOMINANCE:
            primary = top["segment"]
        if len(segments) > 1 and share < DOMINANCE:
            findings.append({
                "rule": "no-dominant-segment",
                "quote": ", ".join(f"{s['segment']} ({s['hits']})" for s in segments[:3]),
                "threshold": f"primary segment holds >= {int(DOMINANCE*100)}% of keyword hits (internal heuristic); top holds {int(share*100)}%",
                "fix": "Pick one segment for the first $1M-$5M ARR and rewrite the description around it. " + NEXT_SEGMENT_FIX[top["segment"]],
            })
    for s in segments:
        s["share_of_hits"] = round(s["hits"] / total, 2)
    actions = []
    for f in findings:
        actions.append(f["fix"])
    if primary:
        actions.append(NEXT_SEGMENT_FIX[primary])
        actions.append("Read references/proptech_segments.md for " + primary + " and engage real-estate-licensed counsel before launch.")
    return {
        "words_read": words,
        "segments": segments,
        "primary_segment": primary,
        "findings": findings,
        "next_actions": actions[:3],
        "verdict": ("PASS: primary segment %s" % primary) if not findings else "FIX %d issue%s" % (len(findings), "" if len(findings) == 1 else "s"),
        "disclaimer": "Keyword scan only, not legal advice. Real estate is regulated state-by-state.",
    }


def render_human(r):
    lines = ["Proptech Market Segment Classification", "=" * 60,
             "Read %d words; %d segment(s) matched." % (r["words_read"], len(r["segments"])), ""]
    for i, s in enumerate(r["segments"], 1):
        lines.append("%d. %s  (%d hits, %d%%)" % (i, s["segment"], s["hits"], round(s["share_of_hits"] * 100)))
        lines.append("   Matched terms: " + ", ".join(s["matched_terms"]))
        lines.append("   Regulatory: " + s["regulatory_considerations"])
        lines.append("   Business model pattern: " + s["business_model_pattern"])
        lines.append("")
    for f in r["findings"]:
        lines.append("FINDING %s: %s" % (f["rule"], f["quote"]))
        lines.append("   Threshold: " + f["threshold"])
        lines.append("   Fix: " + f["fix"])
        lines.append("")
    if r["next_actions"]:
        lines.append("Next actions:")
        for i, a in enumerate(r["next_actions"], 1):
            lines.append("  %d. %s" % (i, a))
        lines.append("")
    lines.append("Keyword scan, not legal advice. Real estate is regulated state-by-state.")
    lines.append(r["verdict"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Classify a proptech business description into segments with regulatory notes.")
    parser.add_argument("description", help="Path to a text file describing the product, or - for stdin")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()

    try:
        if args.description == "-":
            text = sys.stdin.read()
        else:
            text = Path(args.description).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print("BLOCKED: cannot read %s (%s)" % (args.description, exc.__class__.__name__), file=sys.stderr)
        return 2
    if len(text.split()) < MIN_WORDS:
        print("BLOCKED: description has %d words; need at least %d describing the product" % (len(text.split()), MIN_WORDS), file=sys.stderr)
        return 2

    report = build_report(text)
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_human(report))
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
