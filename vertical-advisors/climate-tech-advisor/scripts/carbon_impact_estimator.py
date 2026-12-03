#!/usr/bin/env python3
"""Carbon Impact Estimator: check a climate-tech business description.

Classifies the description into climate categories from the mechanism words it
contains, then checks the impact claim: vague claims, tonnage without a basis,
and missing physical mechanism. It is a categorization and claim-quality check,
not GHG accounting.

Usage:
    carbon_impact_estimator.py description.txt
    carbon_impact_estimator.py --input description.txt --format json
    cat description.txt | carbon_impact_estimator.py -

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""
import argparse
import json
import re
import sys

I = re.IGNORECASE
# Sector shares of 2019 global GHG: IPCC AR6 WGIII Summary for Policymakers, 2022
# (energy supply 34%, industry 24%, AFOLU 22%, transport 15%, buildings 6% direct / 16% incl. indirect).
CATEGORIES = [
    {"name": "Energy generation", "share": "energy supply ~34% of 2019 global GHG (IPCC AR6 WGIII, 2022)",
     "patterns": [(r"\b(solar|wind turbines?|wind farms?|geothermal|hydroelectric|hydropower|nuclear|fission|fusion)\b", I),
                  (r"\b(renewable energy|clean energy|utility[- ]scale|power plants?|electricity generation)\b", I)],
     "scope": "Scope 2 for electricity buyers; Scope 1 for grid operators",
     "verification": "Grid emission factor and displacement baseline; credits via Verra VCS, Gold Standard; US IRA 45/48 tax credits"},
    {"name": "Energy storage", "share": "indirect: enables renewables; no direct sector share",
     "patterns": [(r"\b(battery|batteries|grid storage|energy storage|long[- ]duration storage|LDES|thermal storage|pumped hydro)\b", I),
                  (r"\b(hydrogen|electrolyzers?|electrolysis)\b", I)],
     "scope": "Indirect: impact comes from avoided fossil generation",
     "verification": "Hard to credit directly (additionality); usually monetised through grid services and IRA credits"},
    {"name": "Transport", "share": "transport ~15% of 2019 global GHG (IPCC AR6 WGIII, 2022)",
     "patterns": [(r"\b(electric vehicles?|battery electric|fuel cell vehicles?|EVs?|EV charging|charging network|charging infrastructure)\b", 0),
                  (r"\b(SAF|sustainable aviation fuel|biofuels?|biodiesel|renewable diesel|e[- ]fuels?)\b", I),
                  (r"\b(electric fleet|fleet electrification|electric trucks?)\b", I)],
     "scope": "Scope 1 for fleet operators; Scope 3 for OEMs and suppliers",
     "verification": "Fuel-switching methodologies, LCFS (CA), CORSIA (aviation), IRA credits"},
    {"name": "Industry", "share": "industry ~24% of 2019 global GHG (IPCC AR6 WGIII, 2022)",
     "patterns": [(r"\b(cement|concrete|steelmaking|green steel|aluminium|aluminum|ammonia|fertili[sz]er|industrial heat|hard[- ]to[- ]abate|process emissions)\b", I),
                  (r"\b(carbon capture|CCUS|CCS|industrial decarbonization)\b", I)],
     "scope": "Scope 1 for the producer; Scope 3 for downstream users",
     "verification": "ISO 14064 / product EPDs; 45Q credit for US sequestration"},
    {"name": "Buildings", "share": "buildings ~6% direct, ~16% incl. indirect (IPCC AR6 WGIII, 2022)",
     "patterns": [(r"\b(heat pumps?|HVAC|insulation|building efficiency|building decarbonization|passive house|LEED|retrofits?)\b", I)],
     "scope": "Scope 1 for gas heating; Scope 2 for electricity",
     "verification": "LEED / Passive House, utility programs, IRA 25C/25D (US residential)"},
    {"name": "Food and agriculture", "share": "AFOLU ~22% of 2019 global GHG (IPCC AR6 WGIII, 2022)",
     "patterns": [(r"\b(alternative protein|plant[- ]based|cultivated meat|precision fermentation|regenerative agriculture|cover crops?|no[- ]till|soil carbon)\b", I),
                  (r"\b(precision (?:agriculture|farming)|enteric methane|methane reduction|food waste|food loss)\b", I)],
     "scope": "Scope 1 (livestock, fertilizer); Scope 3 (food supply chain)",
     "verification": "Soil-carbon and enteric-methane methodologies (Verra, CAR); soil sequestration measurement is contested"},
    {"name": "Carbon removal", "share": "removal volume is a project claim; no sector share",
     "patterns": [(r"\b(carbon removal|CDR|direct air capture|DAC|negative emissions|biochar|enhanced weathering|ocean alkalinity|mineralization)\b", I),
                  (r"\b(reforestation|afforestation|forest carbon)\b", I)],
     "scope": "Issues removal credits; durability matters (nature-based vs engineered storage)",
     "verification": "Puro.earth, Isometric, Verra; 45Q for engineered removal; additionality and durability must be shown"},
    {"name": "Software, data and measurement", "share": "indirect: leverage through customers' reduction targets",
     "patterns": [(r"\b(carbon accounting|GHG accounting|emissions tracking|sustainability software|MRV|ESG reporting|CSRD reporting|scope 3 data|emissions data|net[- ]zero planning)\b", I)],
     "scope": "Indirect: helps others measure and reduce",
     "verification": "GHG Protocol, ISO 14064; customer-side reporting (CSRD, SEC rule status) sets the data bar"},
]

VAGUE = [
    (r"significant (?:climate|environmental|carbon) impact", "name the tonnes: e.g. \"abates 40,000 t CO2e/yr vs a diesel baseline (method: ...)\""),
    (r"carbon[- ]neutral", "state scope and method: \"net-zero Scope 1+2 by 2030 under SBTi\" or drop the claim"),
    (r"climate[- ]positive", "state the removal tonnes, durability and registry, or drop the claim"),
    (r"eco[- ]friendly", "replace with the measured change: \"X% lower kg CO2e per unit vs <named baseline>\""),
    (r"(?:save|saving) the planet", "replace with the tonnes abated per year and the basis"),
    (r"\bsustainable\b", "say what is reduced and by how much, or remove the word"),
    (r"\b100% (?:green|clean|renewable)\b", "give the boundary (scope, hours matched) and the certificate type"),
]
QTY = re.compile(r"\b\d[\d,.]*\s*(?:k|m|g)?(?:t|tons?|tonnes?|mt|kt|gt)\b(?:\s*of)?\s*(?:co2e?|co2-?eq|ghg|carbon)?(?:\s*(?:per|/|a)\s*(?:year|yr))?", I)
CO2_QTY = re.compile(r"\b\d[\d,.]*\s*(?:k|m|g)?(?:t|tons?|tonnes?|mt|kt|gt)?\s*(?:of\s*)?co2e?\b|\b\d[\d,.]*\s*(?:tons?|tonnes?|mt|kt|gt)\b[^.\n]{0,40}\b(?:abate|avoid|remov|captur|reduc)", I)
BASIS = re.compile(r"\b(baseline|LCA|life[- ]cycle|ISO 14064|ISO 14067|GHG Protocol|Verra|Gold Standard|Puro|Isometric|EPD|metered|measured|methodology|emission factor|SBTi)\b", I)
MECH = re.compile(r"\b(replaces?|displaces?|captures?|stores?|converts?|reduces?|removes?|generates?|cuts?|avoids?|electrifies|measures?|tracks?|abates?)\b", I)


def fail(msg):
    print(f"BLOCKED: {msg}")
    sys.exit(2)


def read(arg):
    try:
        raw = sys.stdin.buffer.read() if arg == "-" else open(arg, "rb").read()
    except OSError as e:
        fail(f"cannot read {arg}: {e.strerror}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        fail("input is not UTF-8 text")
    if "\x00" in text:
        fail("input looks binary")
    return text


def sentence_of(text, start):
    a = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    b = min([i for i in (text.find(".", start), text.find("\n", start)) if i != -1] or [len(text)])
    return text[a:b].strip()


def analyze(text):
    cats = []
    first = None
    for c in CATEGORIES:
        terms = []
        for pat, fl in c["patterns"]:
            for m in re.finditer(pat, text, fl):
                terms.append(m.group(0))
                first = m.start() if first is None else min(first, m.start())
        if terms:
            seen = list(dict.fromkeys(t.lower() if len(t) > 4 else t for t in terms))
            cats.append({"category": c["name"], "matched_terms": seen[:5], "sector_share": c["share"],
                         "scope_affected": c["scope"], "verification_landscape": c["verification"]})
    findings = []
    if not cats:
        findings.append({"rule": "no-category", "quote": sentence_of(text, 0)[:160] or text.strip()[:160],
                         "fix": "Describe what the product physically changes using category words (e.g. \"heat pump\", \"direct air capture\", \"carbon accounting\")."})
    groups = {}
    for pat, fix in VAGUE:
        for m in re.finditer(pat, text, I):
            sent = sentence_of(text, m.start())
            fixes = groups.setdefault(sent, [])
            if fix not in fixes:
                fixes.append(fix)
    for sent, fixes in groups.items():
        findings.append({"rule": "vague-claim", "quote": sent[:160], "fix": "; ".join(fixes)})
    anchor = sentence_of(text, first)[:160] if first is not None else ""
    has_qty = bool(CO2_QTY.search(text))
    if cats and not has_qty:
        findings.append({"rule": "no-quantity", "quote": anchor,
                         "fix": "Add a tonnage: \"<N> t CO2e abated per year at <scale>\" (heuristic: an impact claim needs a number)."})
    if has_qty and not BASIS.search(text):
        m = CO2_QTY.search(text)
        findings.append({"rule": "no-basis", "quote": sentence_of(text, m.start())[:160],
                         "fix": "Name the baseline and method behind the number (GHG Protocol, ISO 14067 LCA, Verra/Isometric methodology)."})
    if cats and not MECH.search(text):
        findings.append({"rule": "no-mechanism", "quote": anchor,
                         "fix": "State the physical mechanism with a verb: what it replaces, captures or measures."})
    return cats, findings, has_qty


def main():
    ap = argparse.ArgumentParser(description="Classify a climate-tech description and check its impact claim.")
    ap.add_argument("description", nargs="?", help="text file, or - for stdin")
    ap.add_argument("--input", help="text file (alternative to the positional argument)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    src = a.input or a.description
    if not src:
        fail("no input: give a description file, --input FILE, or - for stdin")
    text = read(src)
    words = re.findall(r"[A-Za-z]{2,}", text)
    if len(words) < 8:
        fail(f"only {len(words)} words read; need a description of at least 8 words")
    cats, findings, has_qty = analyze(text)
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    actions = []
    for rule in ("no-category", "no-mechanism", "vague-claim", "no-quantity", "no-basis"):
        for f in findings:
            if f["rule"] == rule and f["fix"] not in actions:
                actions.append(f["fix"])
    actions = actions[:3]
    if a.format == "json" or a.json:
        print(json.dumps({"verdict": verdict, "words_read": len(words), "categories": cats,
                          "findings": findings, "next_actions": actions,
                          "note": "Categorization and claim check only; not verified GHG accounting."}, indent=2))
    else:
        print(f"Read {len(words)} words; {len(cats)} categor{'y' if len(cats) == 1 else 'ies'} detected.")
        for c in cats:
            print(f"- {c['category']} (matched: {', '.join(c['matched_terms'])})")
            print(f"    share: {c['sector_share']}")
            print(f"    scope: {c['scope_affected']}")
            print(f"    verification: {c['verification_landscape']}")
        for f in findings:
            print(f"[{f['rule']}] \"{f['quote']}\"\n    fix: {f['fix']}")
        if actions:
            print("Next actions:")
            for i, x in enumerate(actions, 1):
                print(f"  {i}. {x}")
        print("Categorization and claim check only; not verified GHG accounting.")
        print(verdict)
    return 0 if not findings else 1


if __name__ == "__main__":
    sys.exit(main())
