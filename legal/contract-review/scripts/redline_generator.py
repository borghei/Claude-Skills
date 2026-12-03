#!/usr/bin/env python3
"""
Redline Generator

Takes contract analysis JSON and generates formatted redline suggestions
with priority tiers, rationale, and fallback positions.

Templates are written from the customer/buyer side; swap sides if you
represent the vendor. Exit codes: 0 no redlines needed, 1 redlines produced,
2 unusable input (missing file, invalid JSON, wrong shape).

Usage:
    python redline_generator.py analysis.json
    python redline_generator.py analysis.json --format json
    python redline_generator.py --input analysis.json --output redlines.md
"""

import argparse
import json
import os
import sys
from typing import Dict, List, Optional


# Redline templates keyed by risk flag ID
REDLINE_TEMPLATES = {
    "uncapped_liability": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Limitation of Liability",
        "issue": "Uncapped Liability",
        "preferred": (
            'Add: "The aggregate liability of either party under this Agreement '
            'shall not exceed the total fees paid or payable by Customer in the '
            'twelve (12) month period immediately preceding the claim."'
        ),
        "rationale": (
            "Uncapped liability creates unlimited financial exposure. A common negotiating position "
            "for SaaS and services agreements is 12 months of fees."
        ),
        "fallback": (
            'Accept: "Aggregate liability shall not exceed the greater of (a) fees '
            'paid in the prior 24 months or (b) [agreed minimum amount]."'
        ),
        "negotiation_note": (
            "If counterparty insists on higher cap, ensure super-cap carveouts "
            "(IP infringement, confidentiality breach, willful misconduct) are explicit."
        ),
    },
    "no_consequential_damages_exclusion": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Limitation of Liability",
        "issue": "Consequential Damages Not Excluded",
        "preferred": (
            'Add: "Neither party shall be liable for any indirect, incidental, '
            'special, consequential, or punitive damages, including loss of profits, '
            'data, or business opportunity."'
        ),
        "rationale": (
            "Consequential damages exposure is unpredictable and potentially massive. "
            "Mutual exclusion is a common negotiating position."
        ),
        "fallback": (
            'Accept mutual exclusion with carveouts for: (a) indemnification obligations, '
            '(b) breach of confidentiality, (c) willful misconduct.'
        ),
        "negotiation_note": (
            "Most sophisticated counterparties will accept mutual consequential damages "
            "exclusion. Push hard on this one."
        ),
    },
    "unilateral_indemnification": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Indemnification",
        "issue": "Unilateral Indemnification",
        "preferred": (
            'Revise to: "Each party shall indemnify, defend, and hold harmless the '
            'other party from and against any third-party claims arising from the '
            "indemnifying party's breach of this Agreement or negligence.\""
        ),
        "rationale": (
            "One-sided indemnification shifts all risk to one party. Mutual "
            "indemnification balanced by scope is a common negotiating position."
        ),
        "fallback": (
            'Accept one-sided indemnification if: (a) subject to the liability cap, '
            '(b) limited to third-party claims only, (c) standard indemnification '
            'procedures apply (notice, control, cooperation).'
        ),
        "negotiation_note": (
            "If vendor refuses mutual indemnification, ensure the obligation is capped "
            "and includes proper indemnification procedures."
        ),
    },
    "broad_ip_assignment": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Intellectual Property",
        "issue": "Broad IP Assignment",
        "preferred": (
            'Revise to: "All pre-existing IP remains the property of the originating '
            "party. Deliverables created specifically for Customer shall be assigned "
            'to Customer upon full payment. Provider retains rights to general tools, '
            'methodologies, and know-how."'
        ),
        "rationale": (
            "Blanket IP assignment may transfer pre-existing IP and tools, preventing "
            "the provider from serving other clients. Scope IP assignment to deliverables only."
        ),
        "fallback": (
            'Accept: Provider grants Customer an exclusive, perpetual, royalty-free '
            'license to all deliverables, with Provider retaining ownership of '
            'pre-existing IP and general tools.'
        ),
        "negotiation_note": (
            "IP ownership is often the hardest clause to negotiate. Be prepared to "
            "discuss work-for-hire vs. license models in detail."
        ),
    },
    "perpetual_term": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Term & Termination",
        "issue": "Perpetual Term",
        "preferred": (
            'Revise to: "This Agreement shall have an initial term of [12/24/36] '
            "months, with renewal upon mutual written agreement. Either party may "
            'terminate with [30/60/90] days written notice."'
        ),
        "rationale": (
            "Perpetual terms lock parties into agreements with no exit path. "
            "Fixed terms with renewal options are common."
        ),
        "fallback": (
            'Accept: Perpetual term with either party having the right to terminate '
            'for convenience with 90 days written notice.'
        ),
        "negotiation_note": (
            "If counterparty needs long-term commitment, offer a longer initial term "
            "(36 months) with termination for convenience after the initial period."
        ),
    },
    "auto_renewal_no_opt_out": {
        "tier": 3,
        "tier_label": "Nice-to-Have",
        "clause_type": "Term & Termination",
        "issue": "Automatic Renewal",
        "preferred": (
            'Add: "This Agreement shall automatically renew for successive [12]-month '
            "periods unless either party provides written notice of non-renewal at "
            'least [60] days prior to the end of the then-current term."'
        ),
        "rationale": (
            "Auto-renewal is acceptable if the opt-out window is reasonable (30-90 days) "
            "and clearly documented."
        ),
        "fallback": (
            'Accept auto-renewal with 30-day opt-out window and no penalty for '
            'non-renewal.'
        ),
        "negotiation_note": "This is a common concession candidate. Easy to accept with minor tweaks.",
    },
    "no_cure_period": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Term & Termination",
        "issue": "No Cure Period",
        "preferred": (
            'Add: "Upon material breach, the non-breaching party shall provide '
            "written notice specifying the breach. The breaching party shall have "
            '[30] days to cure the breach before termination takes effect."'
        ),
        "rationale": (
            "Immediate termination without cure leaves no opportunity to remediate. "
            "30-day cure periods are common."
        ),
        "fallback": (
            'Accept: 15-day cure period for material breach, with immediate '
            'termination only for breach of confidentiality or insolvency.'
        ),
        "negotiation_note": (
            "Most counterparties will agree to a cure period. Push for 30 days, "
            "accept 15 if necessary."
        ),
    },
    "unlimited_audit_rights": {
        "tier": 3,
        "tier_label": "Nice-to-Have",
        "clause_type": "Data Protection",
        "issue": "Unlimited Audit Rights",
        "preferred": (
            'Revise to: "Audits shall be conducted no more than once per twelve-month '
            "period, with at least 30 days' prior written notice, during normal "
            'business hours, and at the auditing party\'s expense."'
        ),
        "rationale": (
            "Unlimited audit rights create operational burden. Annual audits with "
            "notice are common."
        ),
        "fallback": (
            'Accept: Up to two audits per year with 15 days notice, with provision '
            'for additional audits upon reasonable suspicion of breach.'
        ),
        "negotiation_note": "Good concession candidate -- accept with reasonable frequency limits.",
    },
    "no_data_breach_notification": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Data Protection",
        "issue": "No Breach Notification Obligation",
        "preferred": (
            'Add: "In the event of a data breach affecting personal data, the '
            "processing party shall notify the other party without undue delay and "
            'in no event later than 72 hours after becoming aware of the breach."'
        ),
        "rationale": (
            "Breach notification is required by GDPR (72 hours), state laws, and "
            "most compliance frameworks. Absence creates legal and regulatory exposure."
        ),
        "fallback": (
            'Accept: Notification within 5 business days of confirmed breach, '
            'with preliminary notice within 72 hours of suspected breach.'
        ),
        "negotiation_note": "Non-negotiable in regulated industries. Most counterparties expect this.",
    },
    "unfavorable_jurisdiction": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Governing Law",
        "issue": "Potentially Unfavorable Jurisdiction",
        "preferred": (
            'Revise to: "This Agreement shall be governed by and construed in '
            'accordance with the laws of [your preferred state/country], without '
            'regard to conflict of laws principles."'
        ),
        "rationale": (
            "Home jurisdiction reduces litigation cost and increases predictability. "
            "Neutral jurisdictions (Delaware, England) are common alternatives."
        ),
        "fallback": (
            'Accept: Neutral jurisdiction (Delaware, New York, England) with '
            'option for arbitration under ICC or AAA rules.'
        ),
        "negotiation_note": "Jurisdiction is often traded for other concessions. Know your priorities.",
    },
    "jury_waiver": {
        "tier": 3,
        "tier_label": "Nice-to-Have",
        "clause_type": "Governing Law",
        "issue": "Jury Trial Waiver",
        "preferred": (
            "Remove jury trial waiver clause and retain right to jury trial."
        ),
        "rationale": (
            "Jury trial waivers benefit the party with more resources. Retaining "
            "jury rights preserves optionality."
        ),
        "fallback": (
            'Accept: Jury trial waiver if coupled with binding arbitration clause '
            'under mutually agreed rules (AAA, JAMS).'
        ),
        "negotiation_note": "Low-priority item. Trade this for a Tier 1 or Tier 2 win.",
    },
    "as_is_no_warranty": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Representations & Warranties",
        "issue": "Full Warranty Disclaimer",
        "preferred": (
            'Add: "Provider represents and warrants that (a) the services will '
            "perform materially in accordance with the documentation, (b) services "
            "will be provided in a professional and workmanlike manner, and (c) "
            'Provider has the authority to enter into this Agreement."'
        ),
        "rationale": (
            "A complete warranty disclaimer shifts all performance risk to the buyer. "
            "Minimum warranties for conformance and authority are common."
        ),
        "fallback": (
            'Accept: Limited warranty for 90 days post-delivery that services '
            'materially conform to specifications.'
        ),
        "negotiation_note": "Warranty scope depends on deal size. Larger deals warrant stronger warranties.",
    },
}

# Missing clause redline templates
MISSING_CLAUSE_REDLINES = {
    "limitation_of_liability": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Limitation of Liability",
        "issue": "Missing Liability Cap",
        "preferred": (
            'Add entire section: "LIMITATION OF LIABILITY. The aggregate liability '
            "of either party shall not exceed the total fees paid in the 12 months "
            'preceding the claim. Neither party shall be liable for indirect, '
            'incidental, special, or consequential damages."'
        ),
        "rationale": "No liability cap means unlimited exposure for both parties.",
        "fallback": "Accept 24-month cap with mutual consequential damages exclusion.",
        "negotiation_note": "Absence of this clause is unusual and should be addressed immediately.",
    },
    "indemnification": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Indemnification",
        "issue": "Missing Indemnification Section",
        "preferred": (
            'Add mutual indemnification clause covering third-party claims '
            'arising from breach, negligence, and IP infringement.'
        ),
        "rationale": "Without indemnification, parties have no contractual right to defense and hold-harmless.",
        "fallback": "Accept IP-only indemnification from provider at minimum.",
        "negotiation_note": "Critical for any agreement involving third-party deliverables or IP.",
    },
    "data_protection": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Data Protection",
        "issue": "Missing Data Protection Provisions",
        "preferred": (
            'Add: Data Processing Addendum covering roles, purposes, sub-processors, '
            'breach notification (72 hours), cross-border transfers, and audit rights.'
        ),
        "rationale": "Required by GDPR, CCPA, and most compliance frameworks when personal data is processed.",
        "fallback": "Accept reference to provider standard DPA with annual review right.",
        "negotiation_note": "Non-negotiable if personal data is involved. Regulatory requirement.",
    },
    "force_majeure": {
        "tier": 3,
        "tier_label": "Nice-to-Have",
        "clause_type": "Force Majeure",
        "issue": "Missing Force Majeure Clause",
        "preferred": (
            'Add: "Neither party shall be liable for failure to perform obligations '
            'due to events beyond reasonable control, including natural disasters, '
            'pandemics, government actions, or infrastructure failures, provided '
            'the affected party notifies the other within 5 business days."'
        ),
        "rationale": "Protects both parties from liability for unforeseeable disruptions.",
        "fallback": "Accept limitation of force majeure to 90 days before termination right triggers.",
        "negotiation_note": "Common clause, easy to add. Good goodwill item.",
    },
    "confidentiality": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Confidentiality",
        "issue": "Missing Confidentiality Section",
        "preferred": (
            'Add mutual confidentiality obligations with 3-year survival, '
            'standard carveouts, and return/destruction upon termination.'
        ),
        "rationale": "Without confidentiality provisions, shared information has no contractual protection.",
        "fallback": "Accept reference to separate mutual NDA if already executed.",
        "negotiation_note": "If separate NDA exists, ensure it covers the scope of this agreement.",
    },
    "governing_law": {
        "tier": 2,
        "tier_label": "Should-Have",
        "clause_type": "Governing Law",
        "issue": "Missing Governing Law Clause",
        "preferred": (
            'Add: "This Agreement shall be governed by the laws of [preferred jurisdiction]."'
        ),
        "rationale": "Without governing law, disputes default to complex conflict-of-laws analysis.",
        "fallback": "Accept neutral jurisdiction (Delaware, New York, England).",
        "negotiation_note": "Straightforward to add. Most counterparties will agree to a neutral venue.",
    },
    "term_and_termination": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Term & Termination",
        "issue": "Missing Term and Termination Provisions",
        "preferred": (
            'Add: an initial term, renewal mechanics with a written opt-out window, '
            'termination for convenience on notice, and termination for breach after a cure period.'
        ),
        "rationale": "Without a term clause, duration and exit rights are unclear.",
        "fallback": "Accept a fixed term with termination for material breach after a 30-day cure period.",
        "negotiation_note": "Check what survives termination and how data is returned.",
    },
    "intellectual_property": {
        "tier": 1,
        "tier_label": "Must-Have",
        "clause_type": "Intellectual Property",
        "issue": "Missing IP Ownership Provisions",
        "preferred": (
            'Add: Clear IP ownership clause specifying pre-existing IP, deliverable '
            'ownership, license grants, and feedback/improvements handling.'
        ),
        "rationale": "Without IP provisions, ownership of deliverables and work product is ambiguous.",
        "fallback": "Accept license-based model with exclusive rights to deliverables.",
        "negotiation_note": "Critical for any engagement producing deliverables or custom work.",
    },
}


class InputError(Exception):
    pass


def load_analysis(file_path: str) -> Dict:
    """Load and validate contract analysis JSON (from contract_analyzer.py --format json)."""
    if file_path == "-":
        raw = sys.stdin.read()
    else:
        if not os.path.isfile(file_path):
            raise InputError(f"file not found: {file_path}")
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                raw = f.read()
        except (OSError, UnicodeDecodeError) as e:
            raise InputError(f"cannot read {file_path}: {e}")
    if not raw.strip():
        raise InputError("input is empty; expected analysis JSON from contract_analyzer.py --format json")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise InputError(f"invalid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("clauses_found"), list) \
            or not isinstance(data.get("missing_clauses", []), list):
        raise InputError("not an analysis file: needs a 'clauses_found' list "
                         "(run contract_analyzer.py --format json first)")
    for c in data["clauses_found"]:
        if not isinstance(c, dict) or "type" not in c or c.get("severity") not in ("RED", "YELLOW", "GREEN"):
            raise InputError("each clauses_found entry needs 'type' and severity RED/YELLOW/GREEN")
        for key in ("findings", "risk_flags"):
            v = c.get(key, [])
            if not isinstance(v, list) or any(
                    not isinstance(i, dict if key == "findings" else str) for i in v):
                raise InputError(f"clause '{c['type']}': '{key}' must be a list of "
                                 f"{'objects' if key == 'findings' else 'strings'}")
        if c["severity"] != "GREEN" and not c.get("findings") and not c.get("risk_flags"):
            raise InputError(f"clause '{c['type']}' is {c['severity']} but lists no findings or risk_flags")
    for m in data.get("missing_clauses", []):
        if not isinstance(m, str) or m not in MISSING_CLAUSE_REDLINES:
            raise InputError(f"missing_clauses entry {m!r} is not a known clause id "
                             f"({', '.join(MISSING_CLAUSE_REDLINES)})")
    return data


def generate_redlines(analysis: Dict) -> List[Dict]:
    """Generate redline suggestions from analysis findings, quoting the flagged text."""
    redlines: List[Dict] = []
    seen: set = set()

    for clause in analysis["clauses_found"]:
        if clause["severity"] == "GREEN":
            continue
        quotes = {f.get("flag"): f for f in clause.get("findings", []) if isinstance(f, dict)}
        for flag in clause.get("risk_flags", []):
            key = "uncapped_liability" if flag == "no_liability_cap_language" else flag
            if key in REDLINE_TEMPLATES and key not in seen:
                t = dict(REDLINE_TEMPLATES[key])
                t["source"] = "risk_flag"
                t["source_clause"] = clause["type"]
                t["source_severity"] = clause["severity"]
                f = quotes.get(flag, {})
                t["flagged_quote"] = f.get("quote", "")
                t["flagged_line"] = f.get("line")
                redlines.append(t)
                seen.add(key)

    for m in analysis.get("missing_clauses", []):
        if m in MISSING_CLAUSE_REDLINES and m not in seen:
            t = dict(MISSING_CLAUSE_REDLINES[m])
            t["source"] = "missing_clause"
            t["source_clause"] = m
            t["source_severity"] = "MISSING"
            t["flagged_quote"] = ""
            t["flagged_line"] = None
            redlines.append(t)
            seen.add(m)

    order = {"RED": 0, "YELLOW": 1, "MISSING": 1, "GREEN": 2}
    redlines.sort(key=lambda r: (r["tier"], order.get(r["source_severity"], 2)))
    return redlines


def format_text_output(redlines: List[Dict], analysis: Dict) -> str:
    L = ["REDLINE SUGGESTIONS", "=" * 50,
         f"Source: {analysis.get('file', 'unknown')}  "
         f"(read {len(analysis['clauses_found'])} clauses, "
         f"{len(analysis.get('missing_clauses', []))} missing)",
         f"Overall Risk: {analysis.get('overall_risk', 'N/A')}",
         "Wording is drafted for the customer/buyer side.",
         f"Total Redlines: {len(redlines)}", ""]
    if not redlines:
        L.append("PASS: no redlines needed for the findings in this analysis")
        return "\n".join(L)
    cur = None
    for r in redlines:
        if r["tier"] != cur:
            cur = r["tier"]
            L += [f"--- TIER {cur}: {r['tier_label'].upper()} ---", ""]
        L.append(f"[{r['tier_label'].upper()}] {r['clause_type']} -- {r['issue']}")
        L.append(f"  Severity: {r['source_severity']}")
        if r["flagged_quote"]:
            L.append(f'  Flagged (line {r["flagged_line"]}): "{r["flagged_quote"]}"')
        L.append(f"  Preferred: {r['preferred']}")
        L.append(f"  Rationale: {r['rationale']}")
        L.append(f"  Fallback:  {r['fallback']}")
        if r.get("negotiation_note"):
            L.append(f"  Note:      {r['negotiation_note']}")
        L.append("")
    top = [f"{r['clause_type']} -- {r['issue']}" for r in redlines[:3]]
    L.append("Next actions:")
    for i, t in enumerate(top, 1):
        L.append(f"  {i}. Send the {t} redline first.")
    L.append("")
    L.append(f"FIX {len(redlines)} redlines")
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(
        description="Generate redline suggestions from contract analysis JSON. "
                    "Exit 0 none needed, 1 redlines produced, 2 unusable input.")
    p.add_argument("analysis_json", nargs="?", help="Analysis JSON file, or - for stdin")
    p.add_argument("--input", dest="input_opt", help="Same as the positional path")
    p.add_argument("--format", choices=["text", "json"], default=None, help="Output format (default text)")
    p.add_argument("--json", action="store_true", dest="json_output", help="Alias for --format json")
    p.add_argument("-o", "--output", help="Write output to file")
    args = p.parse_args()
    path = args.input_opt or args.analysis_json
    if not path:
        print("error: give an analysis JSON file (positional, --input, or - for stdin)", file=sys.stderr)
        return 2
    try:
        analysis = load_analysis(path)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    redlines = generate_redlines(analysis)
    if args.json_output or args.format == "json":
        output = json.dumps({"verdict": "PASS" if not redlines else f"FIX {len(redlines)} redlines",
                             "redlines": redlines, "total": len(redlines),
                             "source_file": analysis.get("file", "unknown"),
                             "side": "customer"}, indent=2)
    else:
        output = format_text_output(redlines, analysis)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(output + "\n")
        except OSError as e:
            print(f"error: cannot write {args.output}: {e}", file=sys.stderr)
            return 2
        print(f"Output written to {args.output}; {len(redlines)} redlines")
    else:
        print(output)
    return 1 if redlines else 0


if __name__ == "__main__":
    sys.exit(main())
