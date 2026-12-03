#!/usr/bin/env python3
"""
Regulatory Trigger Checker — scan a fintech business description for keywords
that map to US and EU regulatory regimes. Produces a candidate-trigger list,
NOT a legal opinion.

Usage:
    python3 regulatory_trigger_checker.py description.txt
    python3 regulatory_trigger_checker.py description.txt --format json

Exit codes: 0 no trigger found in a substantive description, 1 triggers found,
2 unusable input (missing, empty, binary, too short, no financial vocabulary).
Matching is keyword-based (an internal heuristic), not a legal opinion.
"""

import argparse
import json
import re
import sys
import textwrap
from pathlib import Path


# Each rule: keyword patterns -> regulatory regime -> what it likely triggers
RULES = [
    {
        "name": "Money transmission (US)",
        "regulator": "FinCEN + state banking commissioners",
        "patterns": [
            r"\b(send|transfer|remit|move|pay)(?:ring|ing)? (?:money|funds|cash|payment|payments)\b",
            r"\b(money transmitter|remittance|remittances|cross[- ]border (?:payment|transfer))\b",
            r"\b(p2p (?:payment|transfer)|peer[- ]to[- ]peer payment)\b",
            r"\bhold(?:ing)? customer (?:funds|balances|deposits)\b",
        ],
        "implication": "Likely requires money transmitter licenses (state-by-state US) OR a sponsor-bank / BaaS partner that holds the licenses.",
    },
    {
        "name": "Lending (US)",
        "regulator": "CFPB + state lending licenses",
        "patterns": [
            r"\b(lend|lending|lender|loan|loans|credit line|line of credit|extend credit)\b",
            r"\b(consumer credit|installment|BNPL|buy now pay later)\b",
            r"\b(usury|interest rate|APR|annual percentage rate)\b",
            r"\b(merchant cash advance|invoice (?:financ|factor))\b",
        ],
        "implication": "Likely requires lending licenses (varies by state in US) and CFPB compliance. Many fintechs partner with bank originators (rent-a-charter) to access national lending.",
    },
    {
        "name": "Securities (US)",
        "regulator": "SEC + FINRA + state securities regulators",
        "patterns": [
            r"\b(stock|stocks|equit(?:y|ies)|bond|bonds|treasury|treasuries|ETF|ETFs|mutual fund)\b",
            r"\b(invest(?:ment)?|portfolio|advisory|advisor|RIA|broker[- ]dealer)\b",
            r"\b(securities token|tokenize|tokenization|fractional shares?)\b",
            r"\b(robo[- ]advisor|wealth management|wealth tech)\b",
        ],
        "implication": "Likely requires SEC registration as broker-dealer or RIA, FINRA member, state notice filings. Custody adds Investment Company Act considerations.",
    },
    {
        "name": "Banking / deposit-taking (US)",
        "regulator": "OCC + FDIC + state banking commissioners",
        "patterns": [
            r"\b(deposit|deposits|FDIC|FDIC[- ]insured|checking account|savings account|demand deposit)\b",
            r"\b(bank charter|national bank|state bank|industrial loan company|ILC)\b",
            r"\b(neobank|challenger bank|digital bank)\b",
        ],
        "implication": "Direct deposit-taking requires a bank charter. Most neobanks operate as a non-bank with a sponsor-bank partner that holds deposits FDIC-insured under the bank's charter.",
    },
    {
        "name": "Card issuing / acquiring",
        "regulator": "Card networks (Visa, Mastercard) + sponsor bank + state regulators",
        "patterns": [
            r"\b(debit cards?|credit cards?|prepaid cards?|virtual cards?|card issuing|issue cards?|issuing cards?)\b",
            r"\b(merchant acquir|payment process|payment processing|card present|card not present)\b",
            r"\b(interchange|chargeback|PCI[- ]DSS)\b",
        ],
        "implication": "Card programs require BIN sponsor (issuing bank) or processor relationship. PCI-DSS compliance scope depends on whether you touch the PAN.",
    },
    {
        "name": "Cryptocurrency / digital assets",
        "regulator": "FinCEN MSB + NYDFS BitLicense + SEC + state regulators",
        "patterns": [
            r"\b(crypto|cryptocurrency|bitcoin|BTC|ethereum|ETH|stablecoin|USDC|USDT)\b",
            r"\b(NFT|defi|decentralized finance|web3|crypto wallet|self[- ]custody)\b",
            r"\b(crypto exchange|on[- ]ramp|off[- ]ramp|fiat to crypto)\b",
        ],
        "implication": "Crypto businesses typically need FinCEN MSB registration and NYDFS BitLicense for NY operations. State money transmitter laws often apply. SEC may treat tokens as securities. EU MiCA applies in Europe.",
    },
    {
        "name": "Payment services (EU)",
        "regulator": "EBA + national competent authorities (FCA UK, BaFin DE, ACPR FR, etc.)",
        "patterns": [
            r"\b(PSD2|PSD3|payment services directive|payment institution)\b",
            r"\b(open banking|account information|payment initiation|AISP|PISP)\b",
            r"\b(SEPA|euro payment|euro transfer)\b",
            r"\b(EMI|electronic money institution|e[- ]money)\b",
        ],
        "implication": "EU operations triggering PSD2 require PI or EMI authorization in a member state, with passporting across EU. UK requires separate FCA authorization post-Brexit.",
    },
    {
        "name": "EU MiCA (Markets in Crypto-Assets)",
        "regulator": "ESMA + national competent authorities",
        "patterns": [
            r"\b(MiCA|crypto[- ]asset service provider|CASP)\b",
            r"\b(stablecoin|asset[- ]referenced token|e[- ]money token|EMT)\b",
        ],
        "implication": "EU MiCA applies to crypto-asset issuers and service providers operating in the EU. Authorization required from a member-state regulator.",
    },
    {
        "name": "Custody of customer assets",
        "regulator": "Varies — banking, securities, or both",
        "patterns": [
            r"\b(custod(?:y|ial|ian)|safekeep|safekeeping)\b",
            r"\b(hold (?:assets|securities|crypto|tokens|funds))\b",
        ],
        "implication": "Holding customer assets adds custody-specific obligations (Investment Advisers Act custody rule for securities, separate banking custody for fiat, qualified custodian rules for crypto).",
    },
    {
        "name": "Consumer protection (US CFPB)",
        "regulator": "CFPB",
        "patterns": [
            r"\b(consumers|retail customers?|individual users|natural persons?)\b",
            r"\b(EFTA|electronic fund transfer|Reg E|Reg Z|Reg DD|TILA|truth in lending)\b",
            r"\b(unfair|deceptive|abusive|UDAAP)\b",
        ],
        "implication": "Consumer-facing financial products are subject to CFPB oversight. UDAAP (unfair, deceptive, abusive acts and practices) standards apply broadly.",
    },
    {
        "name": "Data protection (financial PII)",
        "regulator": "GLBA (US) + GDPR (EU) + state laws (CCPA, etc.)",
        "patterns": [
            r"\b(financial data|account data|transaction history|consumer financial information)\b",
            r"\b(SSN|social security|tax ID|EIN)\b",
        ],
        "implication": "Financial data triggers Gramm-Leach-Bliley Act (GLBA) safeguards rule in US and GDPR special-category considerations in EU. CCPA applies in California regardless of regulated-entity status.",
    },
]



# Rule -> (priority 1 high..3 low, concrete fix). Priority is an internal heuristic.
FIXES = {
    "Money transmission (US)": [
        1,
        "Decide now: (a) sponsor-bank/licensed-partner model, or (b) state MTLs. Write down who holds funds and when; if never you, state that explicitly in the architecture doc."
    ],
    "Lending (US)": [
        1,
        "Name the lender of record. If a bank partner originates, document the true-lender analysis; if you originate, list the states and the license each needs."
    ],
    "Securities (US)": [
        1,
        "Decide broker-dealer vs RIA vs partner (e.g. an existing registered entity) before building any order flow or advice feature."
    ],
    "Banking / deposit-taking (US)": [
        1,
        "Do not use 'bank' or imply FDIC cover in copy; name the sponsor bank holding the deposits and describe pass-through insurance accurately."
    ],
    "Card issuing / acquiring": [
        2,
        "Pick a BIN sponsor or processor and confirm in writing whether you ever touch the PAN; that sets PCI DSS scope."
    ],
    "Cryptocurrency / digital assets": [
        1,
        "Split fiat vs token flows; list each state/EU country served and check MSB registration, BitLicense (NY) and MiCA per flow."
    ],
    "Payment services (EU)": [
        2,
        "Choose payment-institution or e-money authorisation in one member state, or run under an authorised partner; record the passporting plan."
    ],
    "EU MiCA (Markets in Crypto-Assets)": [
        2,
        "Classify each token (EMT, ART, other) and the service (CASP); schedule the authorisation or partner decision per member state."
    ],
    "Custody of customer assets": [
        1,
        "State who is the qualified custodian and whether customer assets are segregated; write the safeguarding paragraph into the architecture doc."
    ],
    "Consumer protection (US CFPB)": [
        3,
        "Add UDAAP review of onboarding copy and fees; list which of Reg E / Reg Z / TILA apply to each product."
    ],
    "Data protection (financial PII)": [
        3,
        "Map where SSN/account data is stored; document GLBA safeguards and GDPR lawful basis."
    ]
}

FINANCE_WORDS = re.compile(
    r"\b(money|payments?|funds?|bank|banking|invoices?|customers?|cash|credit|debit|"
    r"transactions?|account|accounts|fees?|revenue|subscriptions?|pay|paid|financial|"
    r"fintech|wallet|loan|invest\w*|currency|currencies)\b", re.I)
MIN_WORDS = 15


def sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


NEGATION = re.compile(r"\b(not|never|no|without|don't|doesn't|cannot|can't|won't|neither|nor)\b", re.I)


def negated(text, start):
    """True if a negation word sits earlier in the same sentence (heuristic)."""
    bounds = [text.rfind(c, 0, start) for c in ".!?\n"]
    return bool(NEGATION.search(text[max(bounds) + 1:start]))


def sentence_at(text, start, end):
    lo = max(text.rfind(c, 0, start) for c in ".!?\n") + 1
    hi_c = [i for i in (text.find(c, end) for c in ".!?\n") if i != -1]
    hi = min(hi_c) + 1 if hi_c else len(text)
    return text[lo:hi].strip()


def detect(text):
    """Return triggers; a match inside a negated clause ("we do not hold funds") is ignored."""
    found = []
    for rule in RULES:
        terms, quote = [], None
        for pattern in rule["patterns"]:
            for m in re.finditer(pattern, text, re.IGNORECASE):
                if negated(text, m.start()):
                    continue
                terms.append(m.group(0).lower())
                if quote is None:
                    quote = sentence_at(text, m.start(), m.end())
                break
        if terms:
            prio, fix = FIXES[rule["name"]]
            found.append({
                "trigger": rule["name"],
                "regulator": rule["regulator"],
                "matched_terms": sorted(set(terms))[:5],
                "quote": quote[:200],
                "implication": rule["implication"],
                "fix": fix,
                "priority": prio,
            })
    found.sort(key=lambda t: (t["priority"], t["trigger"]))
    return found


def read_input(path):
    p = Path(path)
    if not p.is_file():
        return None, f"file not found: {path}"
    try:
        text = p.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as e:
        return None, f"cannot read {path} as UTF-8 text ({type(e).__name__})"
    words = len(text.split())
    if words == 0:
        return None, f"{path} is empty"
    if words < MIN_WORDS:
        return None, f"{path} has {words} words; need at least {MIN_WORDS} to describe who pays whom and who holds funds"
    return text, None


def render_text(res):
    L = [f"Regulatory trigger scan: read {res['words']} words, {res['sentences']} sentences"]
    for i, t in enumerate(res["triggers"], 1):
        L.append("")
        L.append(f"{i}. {t['trigger']}  [{t['regulator']}]")
        L.append(f"   Quote: \"{t['quote']}\"")
        L.append(f"   Matched: {', '.join(t['matched_terms'])}")
        L.append(f"   Implication: {t['implication']}")
        L.append(f"   Fix: {t['fix']}")
    if res["next_actions"]:
        L.append("")
        L.append("Next actions (priority is a heuristic ranking):")
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append("")
    L.append(res["verdict"])
    L.append("Keyword scan, not legal advice; confirm with fintech counsel.")
    return "\n".join(L)


def main():
    parser = argparse.ArgumentParser(
        description="Scan a fintech business description for regulatory triggers. "
                    "Exit 0 none found, 1 triggers found, 2 unusable input.")
    parser.add_argument("description", help="Path to a text file describing the business")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    text, err = read_input(args.description)
    if err is None:
        triggers = detect(text)
        if not triggers and not FINANCE_WORDS.search(text):
            err = "no financial vocabulary found; describe who pays whom, what is held and where you operate"
    if err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 2

    if triggers:
        verdict = f"FIX {len(triggers)} candidate trigger(s) need a licence-or-partner decision"
    else:
        verdict = "PASS no keyword trigger in a description with financial context (verify the description is complete)"
    res = {
        "verdict": verdict,
        "words": len(text.split()),
        "sentences": len(sentences(text)),
        "triggers": triggers,
        "next_actions": [f"{t['trigger']}: {t['fix']}" for t in triggers[:3]],
        "disclaimer": "Keyword scan only. Not legal advice. Engage specialist counsel.",
    }
    print(json.dumps(res, indent=2) if fmt == "json" else render_text(res))
    return 1 if triggers else 0


if __name__ == "__main__":
    sys.exit(main())
