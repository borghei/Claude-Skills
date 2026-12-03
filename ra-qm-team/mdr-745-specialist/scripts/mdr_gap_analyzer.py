#!/usr/bin/env python3
"""MDR Gap Analyzer - EU MDR 2017/745 compliance gap assessment.

Reads a JSON status file describing the device and, per requirement, its status and the
evidence on file. Reports which requirements are open, unassessed, or marked complete
without the evidence that would support the claim.

Usage:
    python3 mdr_gap_analyzer.py status.json
    python3 mdr_gap_analyzer.py status.json --format json
    python3 mdr_gap_analyzer.py --list-ids          # print requirement ids and evidence
    python3 mdr_gap_analyzer.py --template --class IIa   # print a blank status file

Exit codes: 0 all applicable requirements complete with evidence, 1 gaps found, 2 unusable input.
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from typing import Dict, List

CLASSES = ["I", "Is", "Im", "Ir", "IIa", "IIb", "III"]
STATUSES = ["not started", "in progress", "complete", "n/a"]
PRIORITY_RANK = {"Critical": 0, "High": 1, "Medium": 2}


@dataclass
class Req:
    rid: str
    requirement: str
    category: str
    description: str
    priority: str
    evidence_needed: List[str] = field(default_factory=list)


def _r(rid, requirement, category, description, priority, ev):
    return Req(rid, requirement, category, description, priority, ev)


BASE = [
    _r("tech-device-description", "Annex II - Device Description", "Technical Documentation",
       "Complete device description including variants, accessories, intended purpose", "High",
       ["Device specification", "Intended purpose statement", "Variant listing"]),
    _r("tech-information-supplied", "Annex II - Information Supplied", "Technical Documentation",
       "Label and IFU meeting Article 13 requirements", "High",
       ["Label artwork", "Instructions for use", "Symbol glossary"]),
    _r("tech-design-manufacturing", "Annex II - Design and Manufacturing", "Technical Documentation",
       "Design history file and manufacturing documentation", "High",
       ["Design history file", "Process flow diagram", "Validation reports"]),
    _r("tech-gspr", "Annex II - GSPR Compliance", "Technical Documentation",
       "General Safety and Performance Requirements checklist (Annex I)", "Critical",
       ["GSPR matrix", "Standard compliance evidence", "Risk management file"]),
    _r("clin-cer", "Annex XIV Part A - Clinical Evaluation", "Clinical Evaluation",
       "Clinical evaluation report with systematic literature review", "Critical",
       ["Clinical evaluation report", "Literature search protocol", "Data appraisal"]),
    _r("clin-pmcf", "Annex XIV Part B - PMCF", "Clinical Evaluation",
       "Post-market clinical follow-up plan and evaluation report", "High",
       ["PMCF plan", "PMCF evaluation report", "Residual risk assessment"]),
    _r("clin-evaluator", "Qualified Evaluator for CER", "Clinical Evaluation",
       "Clinical evaluation by qualified evaluator per Annex XIV", "High",
       ["Evaluator CV", "Qualification evidence", "Signed CER"]),
    _r("risk-iso14971", "ISO 14971 Risk Management", "Risk Management",
       "Complete risk management file per ISO 14971:2019", "Critical",
       ["Risk management plan", "Risk analysis", "Risk evaluation", "Risk control"]),
    _r("risk-benefit-risk", "Benefit-Risk Analysis", "Risk Management",
       "Documented benefit-risk determination", "High",
       ["Benefit-risk analysis document", "Residual risk acceptability"]),
    _r("qms-iso13485", "ISO 13485 QMS", "Quality Management",
       "Quality management system conforming to ISO 13485:2016", "Critical",
       ["QMS manual", "Process documentation", "Internal audit records"]),
    _r("qms-pms", "Post-Market Surveillance", "Quality Management",
       "PMS system per Articles 83-86", "High",
       ["PMS plan", "PSUR (if required)", "Vigilance procedures"]),
    _r("udi-system", "UDI System", "UDI/EUDAMED",
       "Unique Device Identification per Article 27", "High",
       ["UDI-DI assignment", "Label with UDI carrier", "EUDAMED UDI/device registration"]),
    _r("udi-eudamed", "EUDAMED Registration", "UDI/EUDAMED",
       "Actor, device, and certificate registration in EUDAMED", "Medium",
       ["Actor registration", "Device registration", "Certificate upload"]),
    _r("nb-selection", "Notified Body Selection", "Notified Body",
       "Selection and engagement of MDR-designated Notified Body", "Critical",
       ["NB selection criteria", "NB engagement letter", "Audit schedule"]),
    _r("nb-conformity", "Conformity Assessment", "Notified Body",
       "Completion of appropriate conformity assessment procedure", "Critical",
       ["Application dossier", "Technical documentation submission", "Certificate"]),
]

CLASS_EXTRA = {
    "III": [
        _r("c3-additions", "Annex III - Class III Additions", "Technical Documentation",
           "Additional documentation for Class III devices", "Critical",
           ["Implant card", "Patient information", "Device tracking"]),
        _r("c3-clinical-investigation", "Clinical Investigation", "Clinical Evaluation",
           "Clinical investigation per Article 61(4) (unless an Article 61(4)-(6) exemption applies)", "Critical",
           ["Clinical investigation plan", "Ethics approval", "Clinical study report"]),
    ],
    "IIb": [
        _r("c2b-implantable", "Implantable Device Documentation", "Technical Documentation",
           "Additional requirements if the Class IIb device is implantable", "High",
           ["Implant card (if implantable)", "Long-term safety data"]),
    ],
}

NB_NOT_NEEDED = {"I"}  # plain Class I: self-declaration; Is/Im/Ir need an NB for those aspects


def requirements_for(cls: str) -> List[Req]:
    reqs = list(BASE) + CLASS_EXTRA.get(cls, [])
    return reqs


def applicable(r: Req, cls: str) -> bool:
    return not (cls in NB_NOT_NEEDED and r.category == "Notified Body")


class InputError(Exception):
    pass


def load(path: str) -> dict:
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    return data


def analyze(data: dict, device_override=None, class_override=None) -> dict:
    device = device_override or data.get("device") or ""
    device = device.strip() if isinstance(device, str) else ""
    cls = class_override or data.get("class")
    if not device:
        raise InputError('missing "device" (name of the device)')
    if cls not in CLASSES:
        raise InputError(f'"class" must be one of {", ".join(CLASSES)}; got {cls!r}')
    given = data.get("requirements")
    if not isinstance(given, dict) or not given:
        raise InputError('"requirements" must be a non-empty object: {id: {"status": ..., "evidence": [...]}}')

    reqs = [r for r in requirements_for(cls)]
    known = {r.rid: r for r in reqs}
    findings = []
    parsed = 0
    complete = 0
    not_assessed = []
    na = 0

    for rid, entry in given.items():
        if rid not in known:
            findings.append({
                "id": rid, "priority": "Medium", "rule": "unknown requirement id",
                "quote": f'"{rid}"',
                "problem": f"'{rid}' is not a requirement id for class {cls}; it was ignored.",
                "fix": "Use an id from `--list-ids --class %s`, or remove the entry." % cls})
    for r in reqs:
        if not applicable(r, cls):
            na += 1
            continue
        entry = given.get(r.rid)
        if entry is None:
            not_assessed.append(r.rid)
            findings.append({
                "id": r.rid, "priority": r.priority, "rule": "not assessed",
                "quote": "(no entry in input)",
                "problem": f"{r.requirement}: no status supplied, so it is not scored.",
                "fix": f'Add "{r.rid}": {{"status": "...", "evidence": [...]}}; evidence expected: '
                       + "; ".join(r.evidence_needed)})
            continue
        if isinstance(entry, str):
            entry = {"status": entry}
        if not isinstance(entry, dict) or not isinstance(entry.get("status"), str):
            raise InputError(f'requirement "{r.rid}" needs a "status" string')
        status = entry["status"].strip().lower()
        if status not in STATUSES:
            raise InputError(f'requirement "{r.rid}": status {entry["status"]!r} not one of {", ".join(STATUSES)}')
        ev = entry.get("evidence", [])
        if not isinstance(ev, list) or not all(isinstance(x, str) for x in ev):
            raise InputError(f'requirement "{r.rid}": "evidence" must be a list of strings')
        parsed += 1
        if status == "n/a":
            na += 1
            if not str(entry.get("notes", "")).strip():
                findings.append({
                    "id": r.rid, "priority": r.priority, "rule": "N/A without justification",
                    "quote": f'status: "{entry["status"]}"',
                    "problem": f"{r.requirement} marked N/A with no rationale; a reviewer will challenge it.",
                    "fix": f'Add "notes": "<why {r.requirement} does not apply to this device>".'})
            continue
        have = {x.strip().lower() for x in ev}
        missing = [e for e in r.evidence_needed if e.lower() not in have]
        if status == "complete":
            if missing:
                findings.append({
                    "id": r.rid, "priority": r.priority, "rule": "complete without evidence",
                    "quote": f'status: "complete", evidence: {ev}',
                    "problem": f"{r.requirement} is marked complete but evidence is missing for: {', '.join(missing)}.",
                    "fix": "File and list: " + "; ".join(missing)})
            else:
                complete += 1
        else:
            findings.append({
                "id": r.rid, "priority": r.priority, "rule": f"status {status}",
                "quote": f'status: "{entry["status"]}"',
                "problem": f"{r.requirement} is {status}. {r.description}.",
                "fix": "Produce: " + "; ".join(missing or r.evidence_needed)})

    findings.sort(key=lambda f: (PRIORITY_RANK.get(f["priority"], 3), f["id"]))
    actions = []
    for f in findings[:3]:
        actions.append(f'{f["id"]} ({f["priority"]}): {f["fix"]}')
    return {
        "device": device, "class": cls,
        "read": {"requirements_in_input": len(given), "assessed": parsed,
                 "not_assessed": len(not_assessed), "not_applicable": na},
        "complete_with_evidence": complete,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issues",
        "findings": findings,
        "next_actions": actions,
    }


def to_text(res: dict) -> str:
    r = res["read"]
    L = [f"MDR 2017/745 gap analysis: {res['device']} (class {res['class']})",
         f"Read {r['assessed']} of {r['assessed'] + r['not_assessed']} requirements "
         f"({r['not_assessed']} not assessed, {r['not_applicable']} N/A); "
         f"{res['complete_with_evidence']} complete with evidence.", ""]
    for f in res["findings"]:
        L += [f"[{f['priority']}] {f['id']} - {f['rule']}",
              f"  input: {f['quote']}", f"  problem: {f['problem']}", f"  fix: {f['fix']}"]
    if res["next_actions"]:
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", res["verdict"]]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="EU MDR 2017/745 gap analysis from a JSON status file")
    p.add_argument("input", nargs="?", help="status JSON file ('-' for stdin)")
    p.add_argument("--input", dest="input_opt", help="status JSON file (same as positional)")
    p.add_argument("--device", help="override device name from file")
    p.add_argument("--class", dest="device_class", choices=CLASSES, help="override class from file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", choices=["text", "json"], help=argparse.SUPPRESS)
    p.add_argument("--list-ids", action="store_true", help="print requirement ids and expected evidence")
    p.add_argument("--template", action="store_true", help="print a blank status file for --class")
    a = p.parse_args()
    fmt = "json" if a.json else (a.output or a.format)

    if a.list_ids or a.template:
        cls = a.device_class
        if not cls:
            print("--class is required with --list-ids/--template", file=sys.stderr)
            return 2
        reqs = [r for r in requirements_for(cls) if applicable(r, cls)]
        if a.template:
            print(json.dumps({"device": a.device or "", "class": cls,
                              "requirements": {r.rid: {"status": "not started", "evidence": []} for r in reqs}},
                             indent=2))
        else:
            for r in reqs:
                print(f"{r.rid}\t{r.priority}\t{r.requirement}\t{'; '.join(r.evidence_needed)}")
        return 0

    path = a.input_opt or a.input
    if not path:
        print("BLOCKED: no input file. Usage: mdr_gap_analyzer.py status.json (see --template)", file=sys.stderr)
        return 2
    try:
        res = analyze(load(path), a.device, a.device_class)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if fmt == "json" else to_text(res))
    return 0 if not res["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
