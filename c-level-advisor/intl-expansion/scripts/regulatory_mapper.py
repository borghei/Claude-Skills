#!/usr/bin/env python3
"""Regulatory Mapper - check your compliance position for a target region.

Input is a JSON file describing what you do in the region and which controls you already have (or
flags for the same facts). The tool lists the obligations your situation triggers (personal data,
employees, contractors, sales, industry), marks each one confirmed or not, and gives the action for
every gap. A control you did not state is "not confirmed", never assumed. Cost and timeline estimates
were unsourced and are left out; get quotes from local counsel. Penalties and rates are statutory
figures as understood at 2026-12 - this is an orientation aid, not legal advice; verify with local
counsel before relying on any figure.

Input JSON (only "region" is required):
    {"region": "eu", "industry": "saas", "processes_personal_data": true,
     "employees_in_region": 2, "hiring_model": "eor", "contractors_in_region": 0, "sells_in_region": true,
     "controls": {"lawful_basis": true, "records_of_processing": true, "breach_process": true,
                  "transfer_mechanism": true, "local_representative": true, "tax_registration": true,
                  "industry_reviewed": true}}
  regions: eu, uk, apac, latam. industries: saas, healthtech, fintech, edtech, other.
  hiring_model: "eor", "entity" or "none" (matters only when employees_in_region > 0).

Usage:
    python3 regulatory_mapper.py position.json
    python3 regulatory_mapper.py --region latam --industry fintech --data-processing yes --format json

Exit codes: 0 every triggered obligation is confirmed; 1 at least one is open or not confirmed;
2 unusable input (missing/unreadable file, bad JSON, unknown region/industry, wrong types).
"""

import argparse
import json
import sys

REGIONS = {
    "eu": {
        "name": "European Union",
        "privacy": "GDPR (Regulation 2016/679)",
        "penalty": "up to 4% of annual worldwide turnover or EUR 20M, whichever is higher (GDPR Art. 83(5))",
        "rep": "Appoint a DPO where processing is at scale (Art. 37) and an EU representative if you have no EU establishment (Art. 27)",
        "breach": "Notify the supervisory authority within 72 hours of becoming aware of a breach (Art. 33)",
        "transfer": "Use SCCs or an adequacy decision for any transfer of EU personal data to a non-adequate country (Chapter V)",
        "tax": "Register for VAT where you supply (digital services to consumers: use the OSS scheme); VAT standard rates range roughly 17-27% by member state",
        "emp": "Employees carry strong protections (notice periods, works councils in some states, mandatory leave); engage via EOR or a local entity",
        "contractor": "Contractor use in the EU carries misclassification risk that differs by state; get a local-law review before relying on it",
    },
    "uk": {
        "name": "United Kingdom",
        "privacy": "UK GDPR + Data Protection Act 2018",
        "penalty": "up to GBP 17.5M or 4% of annual worldwide turnover, whichever is higher (DPA 2018)",
        "rep": "Appoint a UK representative if you have no UK establishment; pay the ICO data protection fee where required",
        "breach": "Report notifiable breaches to the ICO within 72 hours",
        "transfer": "Use the UK IDTA / UK Addendum to EU SCCs, or a UK adequacy regulation, for restricted transfers",
        "tax": "Register for UK VAT: the usual threshold is GBP 90,000 (from April 2024) but a business not established in the UK has no threshold; 20% standard rate",
        "emp": "Statutory notice, 28 days minimum holiday, auto-enrolment pension and employer National Insurance apply; use an EOR or a UK Ltd",
        "contractor": "Check IR35 status for every UK contractor",
    },
    "apac": {
        "name": "Asia-Pacific (Japan, Singapore, Australia, South Korea, India: country rules differ)",
        "privacy": "APPI (Japan), PDPA (Singapore), Privacy Act 1988 (Australia), PIPA (South Korea), DPDP Act 2023 (India)",
        "penalty": "varies by country; Singapore PDPA: up to 10% of annual turnover or S$1M, whichever is higher, for larger organisations (as amended 2022); Japan: criminal penalties possible",
        "rep": "Name an accountable privacy owner per country (Singapore: DPO mandatory; Japan, Korea, India have local-contact or officer rules); confirm per country",
        "breach": "Notification deadlines differ by country (Singapore: 3 calendar days once assessed as notifiable; Australia: as soon as practicable once an eligible breach is assessed); confirm per country",
        "transfer": "Cross-border transfer rules differ (Japan APPI requires consent or equivalent safeguards; Korea and India have restrictions); data localisation applies in some countries",
        "tax": "Register for GST/consumption tax where required (Japan 10%, Singapore 9%, Australia 10%); check withholding tax on cross-border payments",
        "emp": "Protections vary: strong in Japan and Korea, lighter in Singapore and Australia (Australia superannuation 12% from 1 July 2025); use an EOR for first hires",
        "contractor": "Contractor rules differ by country; get a local-law check before relying on contractors",
    },
    "latam": {
        "name": "Latin America (Brazil, Mexico, Argentina, Colombia: country rules differ)",
        "privacy": "LGPD (Brazil), LFPDPPP (Mexico), Law 25.326 (Argentina), others developing",
        "penalty": "Brazil LGPD: up to 2% of Brazilian revenue, capped at R$50M per infraction",
        "rep": "Brazil: appoint an encarregado (DPO) and publish contact details",
        "breach": "Brazil: notify the ANPD and affected people of relevant incidents within the deadline in current ANPD regulation (confirm the current period with counsel)",
        "transfer": "Brazil: transfers need a LGPD Art. 33 basis (adequacy, standard clauses or consent); check Mexico and Argentina separately",
        "tax": "Brazil: Nota Fiscal, ICMS/ISS/PIS-COFINS and withholding on cross-border service payments; Mexico VAT 16%; engage a local tax adviser before invoicing",
        "emp": "Strong protections and high termination cost (Brazil CLT incl. 13th salary and FGTS; Mexico profit sharing and severance); use an EOR for first hires",
        "contractor": "High misclassification risk in Brazil and Mexico; get a local-law review before relying on contractors",
    },
}

# generic control keys shared by every region; the text comes from REGIONS
DATA_CONTROLS = [
    ("lawful_basis", "Lawful basis / consent documented for each processing purpose", "Write the purpose-by-purpose lawful-basis register and update the privacy notice."),
    ("records_of_processing", "Records of processing activities kept", "Create a processing register: purposes, data categories, recipients, retention, transfers."),
    ("breach_process", "{breach}", "Write an incident runbook with a named owner and the notification deadline; rehearse it once."),
    ("transfer_mechanism", "{transfer}", "List every cross-border data flow (vendors, hosting, support tools) and attach a transfer mechanism to each."),
    ("local_representative", "{rep}", "Appoint the role and publish its contact details in the privacy notice."),
]
OVERLAYS = {
    "saas": ["Digital-services-tax applicability", "Data-processing agreement template", "SLA commitments", "Data portability at termination"],
    "healthtech": ["Health data as special-category data", "Medical device rules (EU MDR where applicable)", "Local health-data regulation", "Clinical data storage requirements", "Health authority registration"],
    "fintech": ["Financial-services licensing", "AML/KYC", "Payment-services regulation (PSD2 in the EU)", "Capital requirements where applicable", "Regulatory sandbox options"],
    "edtech": ["Student/children's data protection", "Local educational-content requirements", "Accessibility (WCAG)", "Institutional procurement rules"],
    "other": [],
}


class InputError(Exception):
    pass


def build(d):
    region = str(d.get("region", "")).strip().lower()
    if not region:
        raise InputError("missing 'region' (eu, uk, apac, latam)")
    if region not in REGIONS:
        raise InputError(f"unknown region {d.get('region')!r}; known: {', '.join(REGIONS)}")
    industry = str(d.get("industry", "saas")).strip().lower()
    if industry not in OVERLAYS:
        raise InputError(f"unknown industry {d.get('industry')!r}; known: {', '.join(OVERLAYS)}")
    for k in ("processes_personal_data", "sells_in_region"):
        if d.get(k) is not None and not isinstance(d[k], bool):
            raise InputError(f"'{k}' must be true or false")
    for k in ("employees_in_region", "contractors_in_region"):
        v = d.get(k, 0)
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise InputError(f"'{k}' must be a whole number >= 0")
    model = d.get("hiring_model", "none")
    if model not in ("eor", "entity", "none"):
        raise InputError("'hiring_model' must be eor, entity or none")
    controls = d.get("controls", {})
    if not isinstance(controls, dict) or not all(isinstance(v, bool) for v in controls.values()):
        raise InputError("'controls' must be an object of true/false values")
    r = REGIONS[region]
    data = d.get("processes_personal_data", True)
    sells = d.get("sells_in_region", True)
    emp, con = d.get("employees_in_region", 0), d.get("contractors_in_region", 0)
    obligations = []

    def add(cat, key, text, fix, trigger):
        status = "confirmed" if controls.get(key) is True else "open" if controls.get(key) is False else "not confirmed"
        quote = f"controls.{key} = {str(controls[key]).lower()}" if key in controls else f"controls.{key} not provided"
        obligations.append({"category": cat, "control": key, "obligation": text, "triggered_by": trigger, "status": status, "input": quote, "fix": fix if status != "confirmed" else ""})

    if data:
        for key, text, fix in DATA_CONTROLS:
            add("Data privacy", key, text.format(breach=r["breach"], transfer=r["transfer"], rep=r["rep"]), fix, f"processes_personal_data = true ({r['privacy']})")
    if sells:
        add("Tax", "tax_registration", r["tax"], "Ask a local tax adviser for the registration threshold and filing calendar, then register before the first invoice.", "sells_in_region = true")
    if emp > 0:
        if model == "none":
            obligations.append({"category": "Employment", "control": "hiring_model", "obligation": r["emp"], "triggered_by": f"employees_in_region = {emp}", "status": "open", "input": "hiring_model = none",
                                "fix": "Do not employ people there without a vehicle: engage an EOR now, or set up a local entity if ARR from the region justifies it."})
        else:
            add("Employment", "employment_terms_reviewed", r["emp"], "Have local counsel review contracts, notice terms and mandatory benefits for the roles you hire.", f"employees_in_region = {emp}, hiring_model = {model}")
    if con > 0:
        add("Employment", "contractor_review", r["contractor"], "Get a written local-counsel opinion on each contractor engagement, or convert to EOR employment.", f"contractors_in_region = {con}")
    if OVERLAYS[industry]:
        add(f"Industry ({industry})", "industry_reviewed", "Review: " + "; ".join(OVERLAYS[industry]), f"Commission a regulatory review of these items for {industry} in {r['name']}.", f"industry = {industry}")
    if not obligations:
        raise InputError("nothing triggered: set processes_personal_data, sells_in_region, employees or an industry")
    gaps = [o for o in obligations if o["status"] != "confirmed"]
    rank = {"Data privacy": 0, "Tax": 1, "Employment": 2}
    gaps.sort(key=lambda o: (o["status"] != "open", rank.get(o["category"], 3)))
    verdict = f"PASS: all {len(obligations)} triggered obligations confirmed for {r['name']}" if not gaps else \
        f"FIX {len(gaps)} of {len(obligations)} triggered obligations open or not confirmed for {r['name']}"
    return {
        "verdict": verdict,
        "read": f"{len(obligations)} obligation(s) triggered; {sum(1 for o in obligations if o['status'] != 'not confirmed')} had a stated control value",
        "region": r["name"], "privacy_regime": r["privacy"], "max_penalty": r["penalty"], "industry": industry,
        "disclaimer": "Statutory figures as understood at 2026-12; orientation aid, not legal advice. Verify with local counsel.",
        "obligations": obligations, "next_actions": [g["fix"] for g in gaps[:3]],
    }, (1 if gaps else 0)


def load(a):
    if a.input:
        try:
            text = sys.stdin.read() if a.input == "-" else open(a.input, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"cannot read {a.input}: {exc.__class__.__name__}")
        if not text.strip():
            raise InputError(f"{a.input}: file is empty")
        try:
            d = json.loads(text)
        except json.JSONDecodeError as exc:
            raise InputError(f"{a.input}: invalid JSON ({exc.msg} at line {exc.lineno})")
        if not isinstance(d, dict):
            raise InputError(f"{a.input}: expected a JSON object")
        return d
    if not a.region:
        raise InputError("no input: pass a JSON file or --region")
    return {"region": a.region, "industry": a.industry, "processes_personal_data": a.data_processing == "yes"}


def print_text(o):
    print(o["verdict"])
    print("Read:", o["read"])
    print(f"Region: {o['region']} | Regime: {o['privacy_regime']}")
    print(f"Max penalty: {o['max_penalty']}")
    mark = {"confirmed": "[x]", "open": "[ ]", "not confirmed": "[?]"}
    cat = None
    for ob in o["obligations"]:
        if ob["category"] != cat:
            cat = ob["category"]
            print(f"\n--- {cat.upper()} ---")
        print(f"  {mark[ob['status']]} {ob['obligation']}")
        print(f"      Triggered by: {ob['triggered_by']}; {ob['input']}")
        if ob["fix"]:
            print(f"      Fix: {ob['fix']}")
    if o["next_actions"]:
        print("\nNext actions:")
        for a in o["next_actions"]:
            print(f"  - {a}")
    print(f"\n{o['disclaimer']}")


def main():
    ap = argparse.ArgumentParser(description="Regulatory position check by region")
    ap.add_argument("input", nargs="?", help="position JSON file, or - for stdin")
    ap.add_argument("--region", choices=list(REGIONS))
    ap.add_argument("--industry", default="saas", choices=list(OVERLAYS))
    ap.add_argument("--data-processing", default="yes", choices=["yes", "no"], help="does the product process personal data?")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    try:
        out, code = build(load(a))
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(out, indent=2) if (a.json or a.format == "json") else "", end="\n" if (a.json or a.format == "json") else "")
    if not (a.json or a.format == "json"):
        print_text(out)
    sys.exit(code)


if __name__ == "__main__":
    main()
