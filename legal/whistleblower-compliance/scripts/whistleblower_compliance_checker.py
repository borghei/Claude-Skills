#!/usr/bin/env python3
"""Whistleblower Compliance Checker.

Checks the facts you declare about a whistleblower system against the duties of
EU Directive 2019/1937, US SOX s.806/s.301 and the UK PIDA 1998. It only judges what you
state: anything you did not state is reported as "not confirmed", never assumed to pass.

Input: command-line flags, or a JSON file (positional or --input, "-" for stdin).

Exit codes: 0 no CRITICAL/IMPORTANT gap, 1 gaps to act on, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime

CRITICAL, IMPORTANT, IMPROVEMENT = "CRITICAL", "IMPORTANT", "IMPROVEMENT"
CHANNELS = {"internal", "external", "none"}

REGS = {
    "EU": "EU Directive 2019/1937",
    "US": "SOX s.806 / s.301 and Dodd-Frank s.922",
    "UK": "Public Interest Disclosure Act 1998",
}

# Sector items are an internal best-practice list (heuristic), not statutory text.
SECTOR_CHECKS = {
    "financial": ["aml-integration", "regulator-notification", "market-abuse-separation"],
    "healthcare": ["patient-safety-integration", "clinical-governance", "professional-body-notification"],
    "defense": ["clearance-for-designated-persons", "classified-information-handling"],
    "nuclear": ["nuclear-authority-notification", "radiation-incident-integration"],
}
SECTOR_TEXT = {
    "aml-integration": "Anti-money-laundering reporting integration",
    "regulator-notification": "Financial regulator notification procedure",
    "market-abuse-separation": "Market-abuse reporting channel separation",
    "patient-safety-integration": "Patient-safety reporting integration",
    "clinical-governance": "Clinical governance alignment",
    "professional-body-notification": "Professional-body notification procedure",
    "clearance-for-designated-persons": "Security-clearance rules for designated persons",
    "classified-information-handling": "Classified-information handling procedure",
    "nuclear-authority-notification": "Nuclear safety authority notification procedure",
    "radiation-incident-integration": "Radiation-safety incident integration",
}

BOOL_KEYS = ["designated_person", "confidentiality", "gdpr_measures", "dissemination",
             "acknowledgment_timeline", "feedback_timeline", "public_sector", "listed"]


class OneLineParser(argparse.ArgumentParser):
    """Argument errors become one 'error:' line on stderr, exit 2."""

    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        raise SystemExit(2)


class InputError(Exception):
    pass


def parse_args(argv):
    p = OneLineParser(description="Check a whistleblower system against EU / US / UK duties.")
    p.add_argument("input", nargs="?", help="JSON file describing the system ('-' for stdin)")
    p.add_argument("--input", dest="input_opt", help="same as the positional JSON file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--jurisdiction", choices=list(REGS))
    p.add_argument("--headcount", type=int)
    p.add_argument("--sector", help="financial, healthcare, defense, nuclear, technology ...")
    p.add_argument("--channels", help="comma list: internal, external, none")
    p.add_argument("--has-designated-person", action="store_true")
    p.add_argument("--has-confidentiality", action="store_true")
    p.add_argument("--has-gdpr-measures", action="store_true")
    p.add_argument("--has-dissemination", action="store_true")
    p.add_argument("--has-acknowledgment-timeline", action="store_true", help="7-day acknowledgment met (EU)")
    p.add_argument("--has-feedback-timeline", action="store_true", help="3-month feedback met (EU)")
    p.add_argument("--public-sector", action="store_true", help="organisation is a public-sector body")
    p.add_argument("--listed", action="store_true", help="US-listed issuer (SOX s.301 applies)")
    p.add_argument("--sector-measure", action="append", default=[],
                   help="sector item already in place (repeatable), e.g. aml-integration")
    return p.parse_args(argv)


def load_facts(args):
    facts = {}
    src = args.input_opt or args.input
    if src:
        try:
            raw = sys.stdin.read() if src == "-" else open(src, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as e:
            raise InputError(f"cannot read {src}: {e.__class__.__name__}")
        if not raw.strip():
            raise InputError(f"{src} is empty")
        try:
            facts = json.loads(raw)
        except json.JSONDecodeError as e:
            raise InputError(f"{src} is not valid JSON: {e.msg} (line {e.lineno})")
        if not isinstance(facts, dict):
            raise InputError(f"{src} must be a JSON object")
        unknown = sorted(set(facts) - set(BOOL_KEYS) - {"jurisdiction", "headcount", "sector", "channels", "sector_measures"})
        if unknown:
            raise InputError("unknown field(s): " + ", ".join(unknown))
    flag_map = {
        "jurisdiction": args.jurisdiction, "headcount": args.headcount, "sector": args.sector,
        "channels": args.channels,
    }
    for k, v in flag_map.items():
        if v is not None:
            facts[k] = v
    for k in BOOL_KEYS:
        flag = getattr(args, "has_" + k, None) if k not in ("public_sector", "listed") else getattr(args, k)
        if flag:
            facts[k] = True
    if args.sector_measure:
        facts["sector_measures"] = list(facts.get("sector_measures", [])) + args.sector_measure
    return facts


def validate(f):
    if str(f.get("jurisdiction", "")).upper() not in REGS:
        raise InputError("jurisdiction is required and must be EU, US or UK")
    f["jurisdiction"] = str(f["jurisdiction"]).upper()
    if f.get("headcount") is None:
        raise InputError("headcount is required (a whole number >= 1)")
    hc = f["headcount"]
    if isinstance(hc, bool) or not isinstance(hc, int) or hc < 1:
        raise InputError(f"headcount must be a whole number >= 1, got {hc!r}")
    sector = f.get("sector")
    if not isinstance(sector, str) or not sector.strip():
        raise InputError("sector is required (e.g. financial, healthcare, technology)")
    f["sector"] = sector.strip().lower()
    ch = f.get("channels")
    if ch is None:
        raise InputError("channels is required: comma list of internal, external, none")
    if isinstance(ch, str):
        ch = [c.strip().lower() for c in ch.split(",") if c.strip()]
    if not isinstance(ch, list) or not ch:
        raise InputError("channels must list at least one of: internal, external, none")
    ch = [str(c).lower() for c in ch]
    bad = [c for c in ch if c not in CHANNELS]
    if bad:
        raise InputError(f"unknown channel(s): {', '.join(bad)} (use internal, external, none)")
    if "none" in ch and len(ch) > 1:
        raise InputError("channels cannot combine 'none' with other channels")
    f["channels"] = ch
    for k in BOOL_KEYS:
        if k in f and not isinstance(f[k], bool):
            raise InputError(f"{k} must be true or false")
    ms = f.get("sector_measures", [])
    if not isinstance(ms, list) or not all(isinstance(x, str) for x in ms):
        raise InputError("sector_measures must be a list of text items")
    known = set(SECTOR_TEXT)
    bad = [m for m in ms if m not in known]
    if bad:
        raise InputError("unknown sector measure(s): " + ", ".join(bad) + "; valid: " + ", ".join(sorted(known)))
    f["sector_measures"] = ms
    return f


def gap(phase, item, priority, finding, rule, fix):
    return {"phase": phase, "checkpoint": item, "priority": priority, "finding": finding,
            "rule": rule, "fix": fix}


def assess(f):
    j, hc, sector = f["jurisdiction"], f["headcount"], f["sector"]
    ch = f["channels"]
    gaps, notes = [], []
    get = lambda k: f.get(k, False)
    public = get("public_sector")

    # Applicability (EU Art. 8(3)-(4): 50+ workers; public sector; financial-services entities regardless of size)
    in_scope = True
    if j == "EU" and hc < 50 and not public and sector != "financial":
        in_scope = False
        notes.append(f"EU Art. 8(3): the internal-channel duty applies to private entities with 50+ workers; "
                     f"you stated headcount {hc}, no public-sector status and sector '{sector}'. "
                     "Gaps are downgraded to IMPROVEMENT (voluntary). Check national transposition: some Member States go lower.")
    if j == "EU" and sector == "financial" and hc < 50:
        notes.append("EU Art. 8(4): financial-services entities are covered regardless of size.")
    if j == "US" and not get("listed"):
        notes.append("SOX s.301 complaint procedures bind listed issuers; --listed was not stated, so channel gaps are IMPORTANT, not CRITICAL.")

    def prio(p):
        return p if in_scope else IMPROVEMENT

    ph = "Reception channel"
    has_int, has_ext = "internal" in ch, "external" in ch
    if "none" in ch:
        if j == "EU":
            gaps.append(gap(ph, "System existence", prio(CRITICAL), "channels: none",
                            "EU Art. 8: internal reporting channels are mandatory for covered entities",
                            "Stand up an internal channel supporting written and oral reports (portal plus phone line) and re-run with --channels internal"))
        else:
            gaps.append(gap(ph, "System existence", CRITICAL if get("listed") and j == "US" else IMPORTANT, "channels: none",
                            ("US SOX s.301: listed issuers must have confidential complaint procedures" if j == "US"
                             else "UK: no general statutory duty to have a channel; FCA SYSC 18 applies to FCA-regulated firms"),
                            "Open a confidential internal channel (e.g. a hotline run by the audit committee) and re-run with --channels internal"))
    else:
        if not has_int:
            gaps.append(gap(ph, "Internal channel", prio(IMPORTANT) if j != "EU" else prio(CRITICAL),
                            f"channels: {', '.join(ch)}", {"EU": "EU Art. 7-8: internal channel is the first-line route",
                             "US": "SOX s.301: a confidential internal complaint route is expected of listed issuers",
                             "UK": "PIDA 1998: disclosure to the employer (s.43C) is the first-tier route"}[j],
                            "Add an internal channel; external-only leaves staff without a first-line route"))
        if not has_ext:
            gaps.append(gap(ph, "External channel information", prio(IMPORTANT), f"channels: {', '.join(ch)}",
                            {"EU": "EU Art. 9(1)(g): clear information on external reporting to competent authorities",
                             "US": "Dodd-Frank s.922: SEC whistleblower program accepts direct reports; staff should be told",
                             "UK": "PIDA 1998 s.43F: disclosure to a prescribed person; staff should be told who they are"}[j],
                            "Publish the competent authority's name and contact next to the internal channel and re-run with --channels internal,external"))

    ph = "Designated persons"
    if not get("designated_person"):
        gaps.append(gap(ph, "Person appointed", prio(CRITICAL if j == "EU" else IMPORTANT), "has-designated-person not stated",
                        {"EU": "EU Art. 9(1)(c): an impartial person or department competent to follow up on reports",
                         "US": "SOX s.301: someone must receive and handle complaints (best practice: audit committee oversight)",
                         "UK": "no statutory duty; best practice (FCA SYSC 18 for regulated firms) is a named whistleblowers' champion"}[j],
                        "Appoint a named primary and alternate (not in the reporter's management line) and record the mandate in writing"))

    ph = "Processing timelines"
    if j == "EU":
        if not get("acknowledgment_timeline"):
            gaps.append(gap(ph, "Acknowledgment within 7 days", prio(CRITICAL), "has-acknowledgment-timeline not stated",
                            "EU Art. 9(1)(b): acknowledge receipt within 7 days",
                            "Add an automatic acknowledgment (7-day SLA) to the intake workflow and track it per case"))
        if not get("feedback_timeline"):
            gaps.append(gap(ph, "Feedback within 3 months", prio(CRITICAL), "has-feedback-timeline not stated",
                            "EU Art. 9(1)(f): feedback within 3 months of acknowledgment",
                            "Set a case diary entry at day 80 to send feedback to the reporter before the 3-month limit"))
    else:
        notes.append(f"{j}: no statutory acknowledgment/feedback timeline; those flags were not assessed.")

    ph = "Confidentiality"
    if not get("confidentiality"):
        gaps.append(gap(ph, "Identity protection", prio(CRITICAL if j == "EU" else IMPORTANT), "has-confidentiality not stated",
                        {"EU": "EU Art. 16: reporter identity must not be disclosed without consent",
                        "US": "SOX s.301: complaints must be submittable confidentially and anonymously",
                        "UK": "PIDA 1998 protects the worker from detriment; keep identity confidential as best practice"}[j],
                        "Restrict case files to designated persons, log every access, and require written consent before identity disclosure"))

    ph = "Dissemination"
    if not get("dissemination"):
        gaps.append(gap(ph, "Policy dissemination", prio(IMPORTANT), "has-dissemination not stated",
                        {"EU": "EU Art. 9(1)(g) / Art. 7: clear and accessible information on channels and procedures",
                        "US": "best practice (heuristic): staff must know the SOX s.301 complaint route exists",
                        "UK": "best practice (heuristic): staff must know how to raise a PIDA disclosure"}[j],
                        "Publish the policy on the intranet, add it to onboarding, and send it to contractors"))

    ph = "Data protection"
    if j in ("EU", "UK"):
        if not get("gdpr_measures"):
            gaps.append(gap(ph, "GDPR measures", prio(IMPORTANT if j == "UK" else CRITICAL), "has-gdpr-measures not stated",
                            ("EU Art. 17: processing must follow GDPR" if j == "EU"
                             else "UK GDPR and Data Protection Act 2018 apply to case files"),
                            "Complete a DPIA, record the Art. 6 legal basis and set a retention period for case files"))
    else:
        notes.append("US: GDPR not assessed. If you process EU residents' data, run again with --jurisdiction EU.")

    ph = "Sector"
    items = SECTOR_CHECKS.get(sector)
    if items is None:
        notes.append(f"No sector checklist for '{sector}'; nothing sector-specific was assessed.")
    else:
        for it in items:
            if it not in f["sector_measures"]:
                gaps.append(gap(ph, SECTOR_TEXT[it], prio(IMPORTANT), f"sector_measures lacks '{it}'",
                                f"internal best-practice list for {sector} (heuristic, not statute)",
                                f"Document the {SECTOR_TEXT[it].lower()}, then pass --sector-measure {it}"))
    return gaps, notes, in_scope


def build(f):
    gaps, notes, in_scope = assess(f)
    order = {CRITICAL: 0, IMPORTANT: 1, IMPROVEMENT: 2}
    gaps.sort(key=lambda g: order[g["priority"]])
    act = [g for g in gaps if g["priority"] in (CRITICAL, IMPORTANT)]
    counts = {p.lower(): sum(1 for g in gaps if g["priority"] == p) for p in order}
    if act:
        verdict = f"FIX {len(act)} issue{'s' if len(act) != 1 else ''}"
    else:
        verdict = "PASS"
    return {
        "verdict": verdict,
        "assessed_date": datetime.now().strftime("%Y-%m-%d"),
        "regulation": REGS[f["jurisdiction"]],
        "read": {k: f.get(k) for k in ["jurisdiction", "headcount", "sector", "channels"]} |
                {"confirmed": sorted(k for k in BOOL_KEYS if f.get(k)),
                 "sector_measures": f["sector_measures"]},
        "duty_applies": in_scope,
        "gap_counts": counts,
        "gaps": gaps,
        "notes": notes,
        "next_actions": [f"{g['checkpoint']}: {g['fix']}" for g in act[:3]],
    }, bool(act)


def render(r):
    L = []
    rd = r["read"]
    L.append(f"Read: {r['regulation']}, headcount {rd['headcount']}, sector {rd['sector']}, channels {','.join(rd['channels'])}; "
             f"confirmed: {', '.join(rd['confirmed']) or 'nothing'}")
    L.append("Anything not confirmed above is treated as not in place. No percentage score is shown: the tool checks "
             "declared facts only and cannot score quality.")
    for g in r["gaps"]:
        L += ["", f"[{g['priority']}] {g['phase']} / {g['checkpoint']}",
              f"  input: {g['finding']}", f"  rule:  {g['rule']}", f"  fix:   {g['fix']}"]
    if r["notes"]:
        L.append("")
        L += [f"note: {n}" for n in r["notes"]]
    if r["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main(argv=None):
    try:
        args = parse_args(argv)
        f = validate(load_facts(args))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    result, has_gaps = build(f)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    return 1 if has_gaps else 0


if __name__ == "__main__":
    sys.exit(main())
