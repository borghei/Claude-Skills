#!/usr/bin/env python3
"""
Negotiation Position Analyzer

Reads contract text and classifies the terms it finds in five provisions
(liability, IP ownership, payment, SLA, warranties) as provider-favorable,
balanced or client-favorable. Every finding quotes the sentence it came from,
names the rule, and gives an opening ask.

Usage:
    python3 negotiation_position_analyzer.py contract.txt
    python3 negotiation_position_analyzer.py contract.txt --perspective provider
    python3 negotiation_position_analyzer.py contract.txt --format json

Exit codes: 0 no term works against your side, 1 at least one does,
2 unusable input (missing, unreadable, too short, or no contract terms found).
The indicator weights are an internal heuristic, not a market benchmark.
"""

import argparse
import json
import re
import sys
from typing import Any, Dict, List, Optional, Tuple


# Provision detection patterns: (provision_name, section_patterns)
PROVISION_PATTERNS: Dict[str, List[str]] = {
    "liability": [
        r"(?i)\bliabilit(?:y|ies)\b", r"(?i)\bindemnif(?:y|ication|ied)\b",
        r"(?i)\blimit(?:ation)?\s+of\s+liability\b", r"(?i)\bdamages?\b",
        r"(?i)\bcap\s+on\s+(?:liability|damages)\b",
    ],
    "ip_ownership": [
        r"(?i)\bintellectual\s+property\b", r"(?i)\b(?:ip|i\.p\.)\s+(?:rights|ownership)\b",
        r"(?i)\bwork\s+product\b", r"(?i)\bdeliverables?\s+ownership\b",
        r"(?i)\bbackground\s+ip\b", r"(?i)\bforeground\s+ip\b",
        r"(?i)\blicen[cs]e\s+(?:grant|back)\b",
    ],
    "payment_terms": [
        r"(?i)\bpayment\s+terms?\b", r"(?i)\bnet\s+\d+\b", r"(?i)\binvoic(?:e|ing)\b",
        r"(?i)\bmilestone\s+payment\b", r"(?i)\bpayment\s+schedule\b",
        r"(?i)\blate\s+(?:payment|fee)\b", r"(?i)\bprice\s+(?:increase|escalation)\b",
    ],
    "sla": [
        r"(?i)\bservice\s+level\b", r"(?i)\bsla\b", r"(?i)\buptime\b",
        r"(?i)\bavailabilit(?:y|ies)\b", r"(?i)\bservice\s+credit\b",
        r"(?i)\bresponse\s+time\b", r"(?i)\bresolution\s+time\b",
    ],
    "warranties": [
        r"(?i)\bwarrant(?:y|ies|s)\b", r"(?i)\brepresentation(?:s)?\b",
        r"(?i)\bas[- ]is\b", r"(?i)\bdisclaimer\b",
        r"(?i)\bfitness\s+for\s+(?:a\s+)?particular\s+purpose\b",
        r"(?i)\bmerchantabilit(?:y|ies)\b",
    ],
}

# Position indicators: keyword -> (score_delta, explanation)
# Negative = provider-favorable, Positive = client-favorable
POSITION_INDICATORS: Dict[str, List[Tuple[str, float, str]]] = {
    "liability": [
        (r"(?i)\bunlimited\s+liabilit", 2.0, "Unlimited liability favors client"),
        (r"(?i)\bcap(?:ped)?\s+at\s+(?:the\s+)?fees?\s+paid", -1.5, "Liability capped at fees paid favors provider"),
        (r"(?i)\b(?:12|twelve)\s+months?\s+(?:of\s+)?fees", -1.0, "12-month fee cap is moderately provider-favorable"),
        (r"(?i)\b(?:24|twenty.?four)\s+months?\s+(?:of\s+)?fees", 0.0, "24-month fee cap is balanced"),
        (r"(?i)\bexclud(?:e|es|ing)\s+(?:indirect|consequential|special|incidental)", -1.5, "Excluding indirect damages favors provider"),
        (r"(?i)\bindirect\s+(?:and\s+)?consequential\s+damages?\s+(?:are\s+)?(?:included|recoverable)", 1.5, "Including indirect damages favors client"),
        (r"(?i)\bmutual\s+indemnif", 0.0, "Mutual indemnification is balanced"),
        (r"(?i)\bprovider\s+(?:shall\s+)?indemnif", 1.0, "Provider-only indemnification favors client"),
        (r"(?i)\bclient\s+(?:shall\s+)?indemnif", -1.0, "Client-only indemnification favors provider"),
        (r"(?i)\bsuper[- ]?cap\b", 1.0, "Super-cap for specific claims favors client"),
        (r"(?i)\bcarve[- ]?out", 0.5, "Carve-outs from liability cap favor client"),
    ],
    "ip_ownership": [
        (r"(?i)\bclient\s+(?:shall\s+)?own\s+all", 2.0, "Client owns all IP favors client"),
        (r"(?i)\bprovider\s+(?:shall\s+)?(?:retain|own)\s+all", -2.0, "Provider retains all IP favors provider"),
        (r"(?i)\bjoint\s+ownership", 0.0, "Joint IP ownership is balanced"),
        (r"(?i)\bwork\s+(?:made\s+)?for\s+hire", 1.5, "Work-for-hire favors client"),
        (r"(?i)\blicen[cs]e\s+back\s+to\s+(?:the\s+)?provider", -0.5, "License-back to provider is moderately provider-favorable"),
        (r"(?i)\bperpetual.*\blicen[cs]e\s+to\s+(?:the\s+)?client", 1.0, "Perpetual license to client favors client"),
        (r"(?i)\bnon[- ]?exclusive\s+licen[cs]e", -0.5, "Non-exclusive license is moderately provider-favorable"),
        (r"(?i)\bexclusive\s+licen[cs]e", 1.5, "Exclusive license favors client"),
        (r"(?i)\bassignment\s+of\s+(?:all\s+)?(?:ip|intellectual)", 1.5, "IP assignment favors client"),
        (r"(?i)\bbackground\s+ip\s+(?:remains|retained)", 0.0, "Background IP retained is standard/balanced"),
    ],
    "payment_terms": [
        (r"(?i)\bnet\s+15\b", -1.0, "Net 15 payment favors provider"),
        (r"(?i)\bnet\s+30\b", 0.0, "Net 30 is standard/balanced"),
        (r"(?i)\bnet\s+45\b", 0.5, "Net 45 favors client"),
        (r"(?i)\bnet\s+60\b", 1.5, "Net 60 strongly favors client"),
        (r"(?i)\bnet\s+90\b", 2.0, "Net 90 strongly favors client"),
        (r"(?i)\b(?:advance|upfront)\s+payment", -1.5, "Upfront payment favors provider"),
        (r"(?i)\bmilestone[- ]?based\s+payment", 0.5, "Milestone-based payment favors client"),
        (r"(?i)\bprice\s+(?:increase|escalation)\s+(?:cap|limit)", 1.0, "Price increase cap favors client"),
        (r"(?i)\b(?:annual|yearly)\s+(?:price\s+)?increase", -0.5, "Annual price increase favors provider"),
        (r"(?i)\bright\s+to\s+(?:withhold|offset|set[- ]?off)", 1.0, "Right to withhold payment favors client"),
        (r"(?i)\blate\s+(?:payment\s+)?(?:fee|interest|penalty)", -0.5, "Late payment penalties favor provider"),
        (r"(?i)\bmost[- ]?favou?red[- ]?(?:customer|nation)", 1.5, "MFN pricing favors client"),
    ],
    "sla": [
        (r"(?i)\bservice\s+credit(?:s)?\s+(?:up\s+to\s+)?(?:\d+%|100%)", 1.0, "Service credits favor client"),
        (r"(?i)\b(?:sole|exclusive)\s+remed(?:y|ies)", -1.0, "Service credits as sole remedy favors provider"),
        (r"(?i)\btermination\s+(?:right|for)\s+(?:repeated\s+)?(?:sla|service\s+level)\s+(?:failure|breach)", 1.5, "Termination for SLA failure favors client"),
        (r"(?i)\bexclud(?:e|es|ing)\s+(?:scheduled\s+)?maintenance", -0.5, "Excluding maintenance windows favors provider"),
        (r"(?i)\broot\s+cause\s+analysis", 0.5, "Root cause analysis requirement favors client"),
        (r"(?i)\b(?:financial\s+)?penalt(?:y|ies)", 1.0, "Financial penalties for SLA breach favor client"),
    ],
    "warranties": [
        (r"(?i)\bas[- ]is\b.*\bno\s+warrant", -2.0, "As-is/no warranty strongly favors provider"),
        (r"(?i)\bdisclaim(?:s|er|ed)?\s+(?:all\s+)?(?:other\s+)?warrant", -1.5, "Warranty disclaimer favors provider"),
        (r"(?i)\bwarrant(?:s|ies)?\s+(?:that\s+)?(?:the\s+)?(?:services?|deliverables?)\s+(?:shall|will)\s+(?:conform|comply)", 1.0, "Conformity warranty favors client"),
        (r"(?i)\b(?:12|twelve|1[- ]?year)\s+warrant(?:y|ies)", 0.0, "12-month warranty is standard/balanced"),
        (r"(?i)\b(?:24|twenty.?four|2[- ]?year)\s+warrant(?:y|ies)", 0.5, "24-month warranty favors client"),
        (r"(?i)\b(?:90|ninety)\s+day\s+warrant(?:y|ies)", -1.0, "90-day warranty favors provider"),
        (r"(?i)\bfitness\s+for\s+(?:a\s+)?particular\s+purpose", 1.0, "Fitness for particular purpose warranty favors client"),
        (r"(?i)\bmerchantabilit(?:y|ies)", 0.5, "Merchantability warranty favors client"),
        (r"(?i)\bre[- ]?perform(?:ance)?\s+(?:at\s+)?(?:no\s+)?(?:additional\s+)?(?:cost|charge)", 1.0, "Re-performance at no cost favors client"),
    ],
}



# Opening asks, per provision and per side. Internal framework; see
# references/three_position_framework.md for the full three-position tables.
OPENING_ASK: Dict[str, Dict[str, str]] = {
    "client": {
        "liability": "Ask for a cap of 24 months of fees with a super-cap or no cap for data breach, IP indemnity, confidentiality, gross negligence and wilful misconduct; make indemnities mutual.",
        "ip_ownership": "Ask that the client owns deliverables created for it (assignment on payment), the provider keeps background IP, and embedded background IP is licensed perpetually and irrevocably.",
        "payment_terms": "Ask for net 45 (fall back to net 30), price increases capped at CPI with 90 days' notice, and a right to withhold amounts disputed in good faith.",
        "sla": "Ask for 99.9% monthly availability, tiered service credits that are not the sole remedy, and a termination right after repeated misses.",
        "warranties": "Ask for a 12-month conformity warranty with re-performance at no cost, and strike any blanket as-is disclaimer on paid services.",
    },
    "provider": {
        "liability": "Ask for a cap at 12 months of fees paid, exclusion of indirect and consequential damages, and indemnities limited to third-party IP claims.",
        "ip_ownership": "Ask that the provider retains background IP and tools, with the client receiving a licence to deliverables on payment in full.",
        "payment_terms": "Ask for net 30, a late-payment interest clause, and an annual price adjustment linked to CPI.",
        "sla": "Ask for 99.5% monthly availability with scheduled maintenance excluded and service credits as the sole remedy.",
        "warranties": "Ask for a 90-day conformity warranty limited to re-performance, with a disclaimer of implied warranties.",
    },
}

SENTENCE_SPLIT = re.compile(r"(?<=[.;])\s+|\n+")
UPTIME_RE = re.compile(
    r"(?i)(?:\b(\d{2}(?:\.\d+)?)\s*%\s*(?:monthly\s+|annual\s+)?(?:uptime|availability)"
    r"|\b(?:uptime|availability)\b[^.%\d]{0,40}?(\d{2}(?:\.\d+)?)\s*%)"
)


def split_sentences(text: str) -> List[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text) if s.strip()]


def uptime_indicator(sentence: str) -> Optional[Tuple[float, str]]:
    """Return (score, rule) for a stated uptime percentage, else None."""
    m = UPTIME_RE.search(sentence)
    if not m:
        return None
    pct = float(m.group(1) or m.group(2))
    if pct >= 99.99:
        return 1.5, f"{pct}% uptime commitment favors client (99.99% or higher)"
    if pct >= 99.9:
        return 0.5, f"{pct}% uptime is moderately client-favorable (99.9% to 99.98%)"
    if pct <= 99.5:
        return -0.5, f"{pct}% uptime favors provider (99.5% or lower)"
    return 0.0, f"{pct}% uptime is balanced (between 99.5% and 99.9%)"


def analyze(text: str, perspective: str) -> Dict[str, Any]:
    sentences = split_sentences(text)
    provisions: Dict[str, Dict[str, Any]] = {
        p: {"provision": p, "mentioned": False, "terms": []} for p in PROVISION_PATTERNS
    }
    for sent in sentences:
        for prov, pats in PROVISION_PATTERNS.items():
            if any(re.search(p, sent) for p in pats):
                provisions[prov]["mentioned"] = True
        for prov, inds in POSITION_INDICATORS.items():
            for pattern, score, rule in inds:
                if re.search(pattern, sent):
                    provisions[prov]["terms"].append({"quote": sent[:300], "rule": rule, "weight": score})
                    provisions[prov]["mentioned"] = True
        up = uptime_indicator(sent)
        if up:
            provisions["sla"]["terms"].append({"quote": sent[:300], "rule": up[1], "weight": up[0]})
            provisions["sla"]["mentioned"] = True

    against = (lambda w: w < 0) if perspective == "client" else (lambda w: w > 0)
    findings: List[Dict[str, Any]] = []
    for prov, d in provisions.items():
        net = round(sum(t["weight"] for t in d["terms"]), 2)
        d["net_weight"] = net
        if not d["terms"]:
            d["position"] = "unclassified" if d["mentioned"] else "not_found"
        elif net <= -0.75:
            d["position"] = "provider-favorable"
        elif net >= 0.75:
            d["position"] = "client-favorable"
        else:
            d["position"] = "balanced"
        for t in d["terms"]:
            if against(t["weight"]):
                mag = abs(t["weight"])
                findings.append({
                    "provision": prov,
                    "severity": "HIGH" if mag >= 1.5 else "MEDIUM" if mag >= 1.0 else "LOW",
                    "quote": t["quote"],
                    "rule": t["rule"],
                    "weight": t["weight"],
                    "fix": OPENING_ASK[perspective][prov],
                })
    findings.sort(key=lambda f: -abs(f["weight"]))
    seen_fix: List[str] = []
    next_actions: List[str] = []
    for f in findings:
        if f["provision"] not in seen_fix and len(next_actions) < 3:
            seen_fix.append(f["provision"])
            next_actions.append(f"{f['provision'].replace('_', ' ').title()}: {f['fix']}")
    n_terms = sum(len(d["terms"]) for d in provisions.values())
    return {
        "perspective": perspective,
        "read": {"sentences": len(sentences), "terms_classified": n_terms,
                 "provisions_not_found": [p for p, d in provisions.items() if not d["mentioned"]]},
        "verdict": f"FIX {len(findings)} issues" if findings else "PASS",
        "findings": findings,
        "provisions": list(provisions.values()),
        "next_actions": next_actions,
        "note": "Weights are an internal heuristic, not a market benchmark. Not legal advice.",
    }


def format_text(r: Dict[str, Any]) -> str:
    out = [f"NEGOTIATION POSITION ANALYSIS (perspective: {r['perspective']})",
           f"Read: {r['read']['sentences']} sentences, {r['read']['terms_classified']} recognised terms."]
    if r["read"]["provisions_not_found"]:
        out.append("Not found in text: " + ", ".join(r["read"]["provisions_not_found"]) + " (review manually)")
    out.append("")
    out.append("Position by provision (net weight is a heuristic):")
    for d in r["provisions"]:
        out.append(f"  {d['provision']:<14} {d['position']:<19} net {d['net_weight']:+.2f}")
    out.append("")
    if r["findings"]:
        out.append("Findings (terms that work against the " + r["perspective"] + "):")
        for i, f in enumerate(r["findings"], 1):
            out.append(f"  {i}. [{f['severity']}] {f['provision']}: {f['rule']}")
            out.append(f"     Quote: \"{f['quote']}\"")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
        out.append("Next actions:")
        for i, a in enumerate(r["next_actions"], 1):
            out.append(f"  {i}. {a}")
        out.append("")
    out.append(r["verdict"])
    return "\n".join(out)


def die(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Classify contract provisions by negotiation position. Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input_file", help="Path to contract text file (.txt or .md)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--perspective", choices=["provider", "client"], default="client",
                        help="Whose side you are on (default: client)")
    args = parser.parse_args()

    try:
        with open(args.input_file, "r", encoding="utf-8") as f:
            text = f.read()
    except FileNotFoundError:
        die(f"file not found: {args.input_file}")
    except (OSError, UnicodeDecodeError) as e:
        die(f"cannot read {args.input_file} as UTF-8 text: {e}")

    if len(text.strip()) < 50:
        die("input is empty or too short to contain contract language (under 50 characters).")

    result = analyze(text, args.perspective)
    if result["read"]["terms_classified"] == 0:
        die("no recognised liability, IP, payment, SLA or warranty terms found; cannot judge this text as a contract.")

    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result))
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
