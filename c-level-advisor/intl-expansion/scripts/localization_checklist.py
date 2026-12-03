#!/usr/bin/env python3
"""Localization Checklist - audit your readiness for a target market and list what is still open.

Input is a JSON file describing where you are today (or flags for the same facts). The tool compares
it with the market's profile (language, currency, usual payment methods, privacy regime) and reports
every must-have that is missing, with the exact thing to do. A must-have you did not state is listed
as "not confirmed", never assumed done. Dollar cost and duration estimates are deliberately left out:
they were unsourced and vary too much by company; get quotes for the items you decide to do.

Input JSON (all keys except "market" optional):
    {"market": "germany", "product_type": "saas", "languages": ["en"], "currencies": ["USD"],
     "payment_methods": ["Credit Card"], "privacy_compliant": false, "local_contract_template": false,
     "local_pricing": false, "local_icp": false, "has_entity": false, "arr_from_market": 300000}
  privacy_compliant, local_contract_template, local_pricing, local_icp: true = done, false = not done.
  Entity/EOR rule: heuristic graduation path of this skill - EOR hire from 200,000 ARR, legal entity
  from 500,000 ARR, in the same currency as arr_from_market.

Usage:
    python3 localization_checklist.py readiness.json
    python3 localization_checklist.py --market Japan --current-languages en --currencies USD --format json
    python3 localization_checklist.py --list-markets

Exit codes: 0 every must-have confirmed done; 1 at least one must-have open or not confirmed;
2 unusable input (missing/unreadable file, bad JSON, unknown market, wrong types).
"""

import argparse
import json
import sys

# Profile facts: language, currency, usual local payment rails, privacy regime (public law names)
MARKETS = {
    "germany": {"language": "German", "currency": "EUR", "privacy": "GDPR", "payments": ["SEPA", "Giropay", "Credit Card"], "tz": "CET (UTC+1)", "note": "Enterprise-heavy, formal, strong data-privacy expectations", "entity": "medium"},
    "france": {"language": "French", "currency": "EUR", "privacy": "GDPR", "payments": ["Carte Bancaire", "SEPA", "Credit Card"], "tz": "CET (UTC+1)", "note": "French expected in business, strong labour law, relationship-driven", "entity": "high"},
    "uk": {"language": "English", "currency": "GBP", "privacy": "UK GDPR", "payments": ["Direct Debit", "Credit Card"], "tz": "GMT (UTC+0)", "note": "English-speaking, post-Brexit data-transfer rules", "entity": "low"},
    "japan": {"language": "Japanese", "currency": "JPY", "privacy": "APPI", "payments": ["Konbini", "Bank Transfer", "Credit Card"], "tz": "JST (UTC+9)", "note": "Local partner usually needed, long relationship-led sales cycles", "entity": "very_high"},
    "singapore": {"language": "English", "currency": "SGD", "privacy": "PDPA", "payments": ["PayNow", "Credit Card", "Bank Transfer"], "tz": "SGT (UTC+8)", "note": "Regional hub, English common", "entity": "low"},
    "australia": {"language": "English", "currency": "AUD", "privacy": "Privacy Act 1988", "payments": ["BPAY", "Direct Debit", "Credit Card"], "tz": "AEST (UTC+10)", "note": "English-speaking, large timezone gap to US/EU", "entity": "low"},
    "brazil": {"language": "Portuguese", "currency": "BRL", "privacy": "LGPD", "payments": ["Pix", "Boleto", "Credit Card"], "tz": "BRT (UTC-3)", "note": "Portuguese required, complex tax invoicing (Nota Fiscal)", "entity": "very_high"},
    "india": {"language": "English/Hindi", "currency": "INR", "privacy": "DPDP Act 2023", "payments": ["UPI", "Net Banking", "Credit Card"], "tz": "IST (UTC+5:30)", "note": "Price-sensitive, English common in business", "entity": "high"},
    "netherlands": {"language": "Dutch/English", "currency": "EUR", "privacy": "GDPR", "payments": ["iDEAL", "SEPA", "Credit Card"], "tz": "CET (UTC+1)", "note": "Multilingual, direct communication style", "entity": "low"},
    "south_korea": {"language": "Korean", "currency": "KRW", "privacy": "PIPA", "payments": ["KakaoPay", "Bank Transfer", "Credit Card"], "tz": "KST (UTC+9)", "note": "Tech-savvy, hierarchical, relationship-important", "entity": "high"},
}
CODES = {"german": "de", "french": "fr", "japanese": "ja", "portuguese": "pt", "korean": "ko", "hindi": "hi", "dutch": "nl", "english": "en"}
EOR_ARR, ENTITY_ARR = 200_000, 500_000
FLAGS = {
    "privacy_compliant": ("compliance", "Data handling meets {p}", "Name an owner and run a gap assessment against {p} (lawful basis, records, transfer mechanism, breach process); `python3 scripts/regulatory_mapper.py` lists the obligations."),
    "local_contract_template": ("legal", "Contracts reviewed for local law", "Have local counsel adapt your MSA/DPA for {m}: governing law, liability cap, data-processing terms, local-language version if required."),
    "local_pricing": ("gtm", "Market-specific pricing set from local willingness to pay", "Run 10+ pricing conversations in {m} and publish a {c} price list; do not just convert the USD price."),
    "local_icp": ("gtm", "Local ICP and value proposition documented", "Write the {m} ICP and top 3 pain points from 10+ local interviews, then adapt the pitch (messaging, not just translation)."),
}


class InputError(Exception):
    pass


def norm(name):
    return str(name).strip().lower().replace(" ", "_").replace("-", "_")


def lower_list(v, key):
    if v is None:
        return None
    if isinstance(v, str):
        v = [x for x in v.split(",") if x.strip()]
    if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
        raise InputError(f"'{key}' must be a list of text values")
    return [x.strip().lower() for x in v]


def audit(d):
    key = norm(d.get("market", ""))
    if not key:
        raise InputError("missing 'market'")
    if key not in MARKETS:
        raise InputError(f"unknown market {d.get('market')!r}; known: {', '.join(sorted(MARKETS))} (no profile is invented for others)")
    prof = MARKETS[key]
    m = "UK" if key == "uk" else key.replace("_", " ").title()
    langs, curs = lower_list(d.get("languages", d.get("current_languages")), "languages"), lower_list(d.get("currencies"), "currencies")
    pays = lower_list(d.get("payment_methods"), "payment_methods")
    arr = d.get("arr_from_market")
    if arr is not None and (isinstance(arr, bool) or not isinstance(arr, (int, float)) or arr < 0):
        raise InputError("'arr_from_market' must be a number >= 0")
    for f in FLAGS:
        if d.get(f) is not None and not isinstance(d[f], bool):
            raise InputError(f"'{f}' must be true or false")
    has_entity = d.get("has_entity")
    items = []  # each: phase, status (done/open/unconfirmed), item, quote, fix

    def add(phase, cat, item, status, quote, fix):
        items.append({"phase": phase, "category": cat, "item": item, "status": status, "input": quote, "fix": fix})

    wanted = {w.strip().lower() for w in prof["language"].split("/")}
    wanted |= {CODES[w] for w in list(wanted) if w in CODES}
    if langs is None:
        add(1, "product", f"UI in {prof['language']}", "unconfirmed", "languages not provided", f"State supported UI languages; {prof['language']} is the market language.")
    elif any(l.split("-")[0] in wanted for l in langs):
        add(1, "product", f"UI in {prof['language']}", "done", f"languages = {langs}", "")
    else:
        add(1, "product", f"UI in {prof['language']}", "open", f"languages = {langs}", f"Translate the core product UI and billing/e-mail templates to {prof['language']} (externalise strings first).")
    if curs is None:
        add(1, "product", f"Display and charge in {prof['currency']}", "unconfirmed", "currencies not provided", f"State billing currencies; {prof['currency']} is the local one.")
    elif prof["currency"].lower() in curs:
        add(1, "product", f"Display and charge in {prof['currency']}", "done", f"currencies = {curs}", "")
    else:
        add(1, "product", f"Display and charge in {prof['currency']}", "open", f"currencies = {curs}", f"Enable {prof['currency']} price lists and invoicing in your billing system.")
    local_rail = prof["payments"][0]
    if pays is None:
        add(1, "product", f"Local payment method ({local_rail})", "unconfirmed", "payment_methods not provided", f"State accepted methods; the usual local rail is {local_rail}.")
    elif any(p.lower() in pays for p in prof["payments"] if p != "Credit Card"):
        add(1, "product", f"Local payment method ({local_rail})", "done", f"payment_methods = {pays}", "")
    else:
        add(1, "product", f"Local payment method ({local_rail})", "open", f"payment_methods = {pays}", f"Add {local_rail} at checkout (alternatives: {', '.join(p for p in prof['payments'][1:] if p != 'Credit Card') or 'none listed'}); cards alone miss local buyers.")
    for f, (cat, label, fix) in FLAGS.items():
        label = label.format(p=prof["privacy"], m=m, c=prof["currency"])
        v = d.get(f)
        fx = fix.format(p=prof["privacy"], m=m, c=prof["currency"])
        add(1, cat, label, "unconfirmed" if v is None else "done" if v else "open", f"{f} not provided" if v is None else f"{f} = {str(v).lower()}", fx if not v else "")
    # entity / EOR gate by ARR (heuristic graduation path)
    if arr is None:
        add(1, "legal", "Entity / EOR decision", "unconfirmed", "arr_from_market not provided", f"State ARR from {m}: EOR from {EOR_ARR:,}, entity from {ENTITY_ARR:,} (skill heuristic).")
    elif arr >= ENTITY_ARR and has_entity is not True:
        add(1, "legal", f"Legal entity in {m}", "open", f"arr_from_market = {arr:,.0f}, has_entity = {str(has_entity).lower()}", f"ARR is past {ENTITY_ARR:,}: start entity formation (complexity: {prof['entity']}) with local counsel and a bank.")
    elif arr >= EOR_ARR and has_entity is not True:
        add(1, "people", "First local hire via EOR", "open", f"arr_from_market = {arr:,.0f}", f"ARR is past {EOR_ARR:,}: hire the first sales/CS person through an Employer of Record; no entity yet.")
    else:
        add(1, "legal", "Entity / EOR decision", "done", f"arr_from_market = {arr:,.0f}, has_entity = {str(has_entity).lower()}", "")
    # Phase 2/3 are informational follow-ups, not scored
    later = [
        (2, "gtm", f"Translate marketing site and local SEO content to {prof['language']}"),
        (2, "product", f"Add remaining local payment methods: {', '.join(p for p in prof['payments'][1:] if p != 'Credit Card') or 'none beyond the first'}"),
        (2, "gtm", "Publish 2-3 local customer references"),
        (2, "operations", f"Support coverage for {prof['tz']}"),
        (3, "people", "Country manager and a 3-8 person local team (only after the entity gate and proven demand)"),
        (3, "product", "Market-specific features from local feedback"),
    ]
    musts = [i for i in items if i["phase"] == 1]
    gaps = [i for i in musts if i["status"] != "done"]
    ranked = sorted(gaps, key=lambda i: (i["status"] != "open", ["compliance", "legal", "product", "people", "gtm"].index(i["category"]) if i["category"] in ["compliance", "legal", "product", "people", "gtm"] else 9))
    return {
        "verdict": "PASS: all %d must-haves confirmed for %s" % (len(musts), m) if not gaps else
        "FIX %d of %d must-haves open or unconfirmed for %s" % (len(gaps), len(musts), m),
        "read": f"market profile for {m}; {sum(1 for i in musts if i['status'] != 'unconfirmed')} of {len(musts)} must-haves had input",
        "market": m, "profile": {"language": prof["language"], "currency": prof["currency"], "privacy_regime": prof["privacy"],
                                 "usual_payment_methods": prof["payments"], "timezone": prof["tz"], "notes": prof["note"], "entity_complexity": prof["entity"]},
        "must_haves": items, "later_phases": [{"phase": p, "category": c, "item": t} for p, c, t in later],
        "next_actions": [i["fix"] for i in ranked[:3]],
    }, (1 if gaps else 0)


def load(args):
    if args.input:
        try:
            text = sys.stdin.read() if args.input == "-" else open(args.input, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"cannot read {args.input}: {exc.__class__.__name__}")
        if not text.strip():
            raise InputError(f"{args.input}: file is empty")
        try:
            d = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputError(f"{args.input}: invalid JSON ({exc.msg} at line {exc.lineno})")
        if not isinstance(d, dict):
            raise InputError(f"{args.input}: expected a JSON object")
        return d
    if not args.market:
        raise InputError("no input: pass a JSON file or --market")
    d = {"market": args.market}
    if args.current_languages:
        d["languages"] = args.current_languages
    if args.currencies:
        d["currencies"] = args.currencies
    if args.payment_methods:
        d["payment_methods"] = args.payment_methods
    if args.has_entity:
        d["has_entity"] = True
    if args.arr_from_market is not None:
        d["arr_from_market"] = args.arr_from_market
    return d


def print_text(o):
    print(o["verdict"])
    print("Read:", o["read"])
    p = o["profile"]
    print(f"Profile: {p['language']} | {p['currency']} | {p['privacy_regime']} | {p['timezone']} | entity complexity {p['entity_complexity']}")
    print(f"         {p['notes']}")
    print("\nMust-haves (phase 1):")
    mark = {"done": "[x]", "open": "[ ]", "unconfirmed": "[?]"}
    for i in o["must_haves"]:
        print(f"  {mark[i['status']]} [{i['category']}] {i['item']}  ({i['input']})")
        if i["fix"]:
            print(f"      Fix: {i['fix']}")
    print("\nLater (informational, revenue-gated):")
    for i in o["later_phases"]:
        print(f"  - phase {i['phase']} [{i['category']}] {i['item']}")
    if o["next_actions"]:
        print("\nNext actions:")
        for a in o["next_actions"]:
            print(f"  - {a}")


def main():
    ap = argparse.ArgumentParser(description="Localization readiness audit for a target market")
    ap.add_argument("input", nargs="?", help="readiness JSON file, or - for stdin")
    ap.add_argument("--market")
    ap.add_argument("--current-languages", help="comma-separated UI languages, e.g. en,de")
    ap.add_argument("--currencies", help="comma-separated billing currencies, e.g. USD,EUR")
    ap.add_argument("--payment-methods", help="comma-separated, e.g. 'Credit Card,SEPA'")
    ap.add_argument("--has-entity", action="store_true")
    ap.add_argument("--arr-from-market", type=float)
    ap.add_argument("--list-markets", action="store_true", help="print the markets with a built-in profile")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    if a.list_markets:
        print("\n".join(sorted(MARKETS)))
        return
    try:
        out, code = audit(load(a))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    if a.json or a.format == "json":
        print(json.dumps(out, indent=2))
    else:
        print_text(out)
    sys.exit(code)


if __name__ == "__main__":
    main()
