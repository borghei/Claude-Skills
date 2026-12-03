#!/usr/bin/env python3
"""DPIA Generator.

Turns a JSON description of a processing activity into a Data Protection Impact
Assessment (Art. 35) in markdown, and checks the description for the gaps a
supervisory authority would look for. Nothing is invented: every section is
filled from the input, missing items are reported as findings with a fix, and
risk ratings are only what the user supplied.

Threshold rule: Art. 35(3)(a)-(c) cases require a DPIA on their own; otherwise
two or more of the nine criteria in the Art. 29 Working Party guidelines WP248
rev.01 (adopted by the EDPB, 2017) make a DPIA likely required. That is a
published rule of thumb, not a score.

Usage:
    python3 dpia_generator.py --template > input.json
    python3 dpia_generator.py input.json [--format text|json] [--output dpia.md]

Exit codes: 0 DPIA produced with no gaps, 1 DPIA produced but the input has gaps
(listed as findings), 2 unusable input (missing file, invalid JSON, required
fields blank, unknown trigger or legal basis).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List

# Criteria of WP248 rev.01 (Art. 29 Working Party, endorsed by the EDPB, 2017) plus the
# three Art. 35(3) cases, which require a DPIA by themselves.
DPIA_TRIGGERS = {
    "systematic_monitoring": {"description": "Systematic monitoring (e.g. of a publicly accessible area)", "article": "Art. 35(3)(c); WP248 criterion 3", "mandatory": True},
    "large_scale_special_category": {"description": "Large-scale processing of special-category or criminal-offence data", "article": "Art. 35(3)(b); WP248 criteria 4+5", "mandatory": True},
    "automated_decision_making": {"description": "Systematic and extensive evaluation based on automated processing, with legal or similarly significant effects", "article": "Art. 35(3)(a); WP248 criterion 2", "mandatory": True},
    "evaluation_scoring": {"description": "Evaluation or scoring, including profiling and predicting", "article": "WP248 criterion 1", "mandatory": False},
    "sensitive_data": {"description": "Sensitive data or data of a highly personal nature", "article": "WP248 criterion 4", "mandatory": False},
    "large_scale": {"description": "Data processed on a large scale", "article": "WP248 criterion 5", "mandatory": False},
    "data_matching": {"description": "Matching or combining datasets", "article": "WP248 criterion 6", "mandatory": False},
    "vulnerable_subjects": {"description": "Data concerning vulnerable data subjects (children, employees, patients)", "article": "WP248 criterion 7", "mandatory": False},
    "innovative_technology": {"description": "Innovative use or new technological or organisational solutions", "article": "WP248 criterion 8", "mandatory": False},
    "prevents_right_or_service": {"description": "Processing that prevents data subjects from exercising a right or using a service or contract", "article": "WP248 criterion 9", "mandatory": False},
}

# Risk categories and mitigation measures
RISK_CATEGORIES = {
    "unauthorized_access": {
        "description": "Risk of unauthorized access to personal data",
        "impact": "high",
        "mitigations": [
            "Implement access controls and authentication",
            "Use encryption for data at rest and in transit",
            "Maintain audit logs of access",
            "Implement least privilege principle"
        ]
    },
    "data_breach": {
        "description": "Risk of data breach or unauthorized disclosure",
        "impact": "high",
        "mitigations": [
            "Implement intrusion detection systems",
            "Establish incident response procedures",
            "Regular security assessments",
            "Employee security training"
        ]
    },
    "excessive_collection": {
        "description": "Risk of collecting more data than necessary",
        "impact": "medium",
        "mitigations": [
            "Implement data minimization principles",
            "Regular review of data collected",
            "Privacy by design approach",
            "Document purpose for each data element"
        ]
    },
    "purpose_creep": {
        "description": "Risk of using data for purposes beyond original scope",
        "impact": "medium",
        "mitigations": [
            "Clear purpose limitation policies",
            "Consent management for new purposes",
            "Technical controls on data access",
            "Regular purpose review"
        ]
    },
    "retention_violation": {
        "description": "Risk of retaining data longer than necessary",
        "impact": "medium",
        "mitigations": [
            "Implement retention schedules",
            "Automated deletion processes",
            "Regular data inventory audits",
            "Document retention justification"
        ]
    },
    "rights_violation": {
        "description": "Risk of failing to fulfill data subject rights",
        "impact": "high",
        "mitigations": [
            "Implement subject access request process",
            "Technical capability for data portability",
            "Deletion/erasure procedures",
            "Staff training on rights requests"
        ]
    },
    "inaccurate_data": {
        "description": "Risk of processing inaccurate or outdated data",
        "impact": "medium",
        "mitigations": [
            "Data quality checks at collection",
            "Regular data verification",
            "Easy update mechanisms for subjects",
            "Automated accuracy validation"
        ]
    },
    "third_party_risk": {
        "description": "Risk from third-party processors",
        "impact": "high",
        "mitigations": [
            "Due diligence on processors",
            "Data Processing Agreements",
            "Regular processor audits",
            "Clear processor instructions"
        ]
    }
}

# Legal bases under Article 6
LEGAL_BASES = {
    "consent": {
        "article": "Art. 6(1)(a)",
        "description": "Data subject has given consent",
        "requirements": [
            "Consent must be freely given",
            "Specific to the purpose",
            "Informed consent with clear information",
            "Unambiguous indication of wishes",
            "Easy to withdraw"
        ]
    },
    "contract": {
        "article": "Art. 6(1)(b)",
        "description": "Processing necessary for contract performance",
        "requirements": [
            "Contract must exist or be in negotiation",
            "Processing must be necessary for the contract",
            "Cannot process more than contractually needed"
        ]
    },
    "legal_obligation": {
        "article": "Art. 6(1)(c)",
        "description": "Processing necessary for legal obligation",
        "requirements": [
            "Legal obligation must be binding",
            "Must be EU or Member State law",
            "Processing must be necessary to comply"
        ]
    },
    "vital_interests": {
        "article": "Art. 6(1)(d)",
        "description": "Processing necessary to protect vital interests",
        "requirements": [
            "Life-threatening situation",
            "No other legal basis available",
            "Typically emergency situations"
        ]
    },
    "public_interest": {
        "article": "Art. 6(1)(e)",
        "description": "Processing necessary for public interest task",
        "requirements": [
            "Task in public interest or official authority",
            "Legal basis in EU or Member State law",
            "Processing must be necessary"
        ]
    },
    "legitimate_interests": {
        "article": "Art. 6(1)(f)",
        "description": "Processing necessary for legitimate interests",
        "requirements": [
            "Identify the legitimate interest",
            "Show processing is necessary",
            "Balance against data subject rights",
            "Not available for public authorities"
        ]
    }
}



BLANK_TEMPLATE_HINT = "fill in the template"
RATING = ("low", "medium", "high")


def get_template() -> Dict:
    """Blank input. Every field is empty on purpose; the tool refuses a blank one."""
    return {
        "project_name": "",
        "version": "1.0",
        "date": "",
        "controller": {"name": "", "contact": "", "dpo_contact": ""},
        "processing_activity": {
            "description": "", "purposes": [], "legal_basis": "",
            "legal_basis_justification": "", "necessity_justification": ""},
        "data_subjects": {"categories": [], "estimated_number": "", "vulnerable_groups": False, "vulnerable_groups_details": ""},
        "personal_data": {"categories": [], "special_categories": [], "special_category_condition": "", "source": "", "retention_period": ""},
        "processing_operations": {
            "collection_method": "", "storage_location": "", "access_controls": "",
            "automated_decisions": False, "profiling": False, "human_review": False},
        "data_recipients": {"internal": [], "external_processors": [], "processor_agreements_in_place": False,
                            "third_countries": [], "transfer_mechanism": ""},
        "dpia_triggers": [],
        "identified_risks": [
            {"description": "", "likelihood": "low|medium|high", "severity": "low|medium|high",
             "mitigation": "", "residual_risk": "low|medium|high"}],
        "mitigations_planned": [],
    }


class InputError(Exception):
    pass


def validate(d) -> None:
    if not isinstance(d, dict):
        raise InputError("input must be a JSON object")
    missing = []
    g = lambda *k: _dig(d, k)
    for path in [("project_name",), ("controller", "name"), ("processing_activity", "description"),
                 ("processing_activity", "purposes"), ("processing_activity", "legal_basis"),
                 ("personal_data", "categories"), ("data_subjects", "categories")]:
        if not g(*path):
            missing.append(".".join(path))
    if missing:
        raise InputError("required fields are blank or missing: " + ", ".join(missing)
                         + " (generate a template with --template and fill it in)")
    basis = d["processing_activity"]["legal_basis"]
    if basis not in LEGAL_BASES:
        raise InputError(f"unknown legal_basis {basis!r}; use one of: {', '.join(LEGAL_BASES)}")
    bad = [t for t in d.get("dpia_triggers", []) if t not in DPIA_TRIGGERS]
    if bad:
        raise InputError(f"unknown dpia_triggers {bad}; use: {', '.join(DPIA_TRIGGERS)}")


def _dig(d, keys):
    for k in keys:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def assess_dpia_requirement(d: Dict) -> Dict:
    triggers = list(d.get("dpia_triggers", []))
    ops, pdata, subj = d.get("processing_operations", {}), d.get("personal_data", {}), d.get("data_subjects", {})
    inferred = []
    if pdata.get("special_categories"):
        inferred.append("sensitive_data")
    if subj.get("vulnerable_groups"):
        inferred.append("vulnerable_subjects")
    if ops.get("profiling"):
        inferred.append("evaluation_scoring")
    if ops.get("automated_decisions"):
        inferred.append("evaluation_scoring")
    crit = []
    for t in triggers + [i for i in inferred if i not in triggers]:
        if t in [c["trigger"] for c in crit]:
            continue
        crit.append({"trigger": t, "description": DPIA_TRIGGERS[t]["description"],
                     "article": DPIA_TRIGGERS[t]["article"], "source": "declared" if t in triggers else "inferred from input"})
    mandatory = [c for c in crit if DPIA_TRIGGERS[c["trigger"]]["mandatory"]]
    required = bool(mandatory) or len(crit) >= 2
    if mandatory:
        rule = "Art. 35(3) case present: DPIA required"
    elif len(crit) >= 2:
        rule = "two or more WP248 rev.01 criteria met: DPIA likely required (document the reasoning if you decide not to)"
    elif len(crit) == 1:
        rule = "one WP248 criterion met: a DPIA may still be needed; document why not if you skip it"
    else:
        rule = "no criteria declared or inferred: confirm the list of dpia_triggers is complete before concluding no DPIA is needed"
    return {"dpia_required": required, "criteria_met": len(crit), "triggered_criteria": crit, "rule": rule}


def find_gaps(d: Dict, req: Dict) -> List[Dict]:
    gaps = []
    pa, pdata = d["processing_activity"], d.get("personal_data", {})
    ops, rec = d.get("processing_operations", {}), d.get("data_recipients", {})

    def gap(field, quote, rule, fix):
        gaps.append({"field": field, "found": quote, "rule": rule, "fix": fix})

    if not pdata.get("retention_period"):
        gap("personal_data.retention_period", "(empty)", "Art. 5(1)(e); Art. 35(7)(a)",
            'Set a concrete period, e.g. "customer data: 3 years after contract end (limitation period)", and the deletion mechanism')
    if not pa.get("necessity_justification"):
        gap("processing_activity.necessity_justification", "(empty)", "Art. 35(7)(b)",
            "State why the purpose cannot be met with less data or a less intrusive method")
    if pdata.get("special_categories") and not pdata.get("special_category_condition"):
        gap("personal_data.special_category_condition", "special_categories=%s" % pdata["special_categories"], "Art. 9(2)",
            'Name the Art. 9(2) condition, e.g. "9(2)(a) explicit consent" or "9(2)(h) health care provision"')
    if pa["legal_basis"] == "legitimate_interests" and not pa.get("legal_basis_justification"):
        gap("processing_activity.legal_basis_justification", "legal_basis=legitimate_interests", "Art. 6(1)(f)",
            "Write the three-part test: the interest, why processing is necessary, and why the subjects' rights do not override it")
    if rec.get("third_countries") and not rec.get("transfer_mechanism"):
        gap("data_recipients.transfer_mechanism", "third_countries=%s" % rec["third_countries"], "Chapter V (Art. 44-49)",
            'Name the mechanism per country: adequacy decision, standard contractual clauses plus transfer impact assessment, or binding corporate rules')
    if rec.get("external_processors") and not rec.get("processor_agreements_in_place"):
        gap("data_recipients.processor_agreements_in_place", "external_processors=%s" % rec["external_processors"], "Art. 28(3)",
            "Sign a data processing agreement with each processor and set processor_agreements_in_place to true")
    if ops.get("automated_decisions") and not ops.get("human_review"):
        gap("processing_operations.human_review", "automated_decisions=true", "Art. 22(3)",
            "Provide human intervention, a way to express a view and to contest the decision; then set human_review to true")
    if not ops.get("access_controls"):
        gap("processing_operations.access_controls", "(empty)", "Art. 32; Art. 35(7)(d)",
            "Describe who can access the data and how (roles, MFA, logging)")
    risks = d.get("identified_risks") or []
    risks = [r for r in risks if isinstance(r, dict) and r.get("description")]
    if not risks:
        gap("identified_risks", "(none)", "Art. 35(7)(c)",
            "List at least the risks to the subjects (not to the company) with likelihood, severity, mitigation and residual risk; see the suggested prompts in the report")
    for k, r in enumerate(risks, 1):
        for f in ("likelihood", "severity", "mitigation", "residual_risk"):
            v = r.get(f)
            if not v or (f != "mitigation" and v not in RATING):
                gap(f"identified_risks[{k}].{f}", r["description"], "Art. 35(7)(c)-(d)",
                    f"Give {f}" + (" as low, medium or high" if f != "mitigation" else " as a concrete measure"))
        if r.get("residual_risk") == "high":
            gap(f"identified_risks[{k}].residual_risk", r["description"], "Art. 36(1)",
                "Residual risk is high after mitigation: consult the supervisory authority before starting the processing")
    return gaps


def suggested_risk_prompts(d: Dict) -> List[Dict]:
    """Catalogue risks relevant to the input, offered as prompts. Not assessments."""
    ops, rec, pdata = d.get("processing_operations", {}), d.get("data_recipients", {}), d.get("personal_data", {})
    keys = ["unauthorized_access", "data_breach", "rights_violation", "excessive_collection", "purpose_creep"]
    if rec.get("external_processors") or rec.get("third_countries"):
        keys.append("third_party_risk")
    if not pdata.get("retention_period"):
        keys.append("retention_violation")
    out = [{"description": RISK_CATEGORIES[k]["description"], "typical_mitigations": RISK_CATEGORIES[k]["mitigations"]} for k in keys]
    if ops.get("automated_decisions") or ops.get("profiling"):
        out.append({"description": "Unfair or opaque automated decisions affecting individuals",
                    "typical_mitigations": ["Human review of decisions", "Explain the logic involved", "Right to contest", "Periodic bias and accuracy audit"]})
    return out


def lst(v, empty="Not provided"):
    return ", ".join(map(str, v)) if v else empty


def generate_dpia_report(d: Dict, req: Dict, gaps: List[Dict]) -> str:
    c, pa, subj = d.get("controller", {}), d["processing_activity"], d.get("data_subjects", {})
    pdata, ops, rec = d.get("personal_data", {}), d.get("processing_operations", {}), d.get("data_recipients", {})
    li = LEGAL_BASES[pa["legal_basis"]]
    r = [f"# Data Protection Impact Assessment (DPIA)\n\n## Project: {d['project_name']}\n",
         "| Field | Value |\n|---|---|",
         f"| Version | {d.get('version') or '1.0'} |", f"| Date | {d.get('date') or datetime.now().strftime('%Y-%m-%d')} |",
         f"| Controller | {c.get('name')} |", f"| DPO contact | {c.get('dpo_contact') or 'none stated'} |", "",
         "## 1. Threshold assessment\n",
         f"**{'DPIA required' if req['dpia_required'] else 'DPIA not shown to be required by the criteria'}**: {req['rule']}.\n",
         "Rule source: Art. 35(3) GDPR and WP248 rev.01 (Art. 29 Working Party, EDPB-endorsed, 2017).\n"]
    r += [f"- {x['description']} ({x['article']}; {x['source']})" for x in req["triggered_criteria"]] or ["- No criteria declared"]
    r += ["", "## 2. Description of processing\n", pa["description"], "", "**Purposes**\n"] + [f"- {p}" for p in pa["purposes"]]
    r += ["", f"**Legal basis**: {li['article']}, {li['description']}", f"**Justification**: {pa.get('legal_basis_justification') or 'not provided'}", "", "**Requirements to satisfy**\n"]
    r += [f"- {x}" for x in li["requirements"]]
    r += ["", "## 3. Necessity and proportionality (Art. 35(7)(b))\n", pa.get("necessity_justification") or "NOT PROVIDED (see findings)", "",
          "## 4. Data subjects\n", "| Aspect | Details |\n|---|---|",
          f"| Categories | {lst(subj.get('categories'))} |", f"| Estimated number | {subj.get('estimated_number') or 'not provided'} |",
          f"| Vulnerable groups | {('Yes: ' + (subj.get('vulnerable_groups_details') or 'no details')) if subj.get('vulnerable_groups') else 'No'} |", "",
          "## 5. Personal data\n", f"- Categories: {lst(pdata.get('categories'))}",
          f"- Special categories (Art. 9): {lst(pdata.get('special_categories'), 'none')}"]
    if pdata.get("special_categories"):
        r.append(f"- Art. 9(2) condition: {pdata.get('special_category_condition') or 'NOT PROVIDED (see findings)'}")
    r += [f"- Source: {pdata.get('source') or 'not provided'}", f"- Retention: {pdata.get('retention_period') or 'NOT PROVIDED (see findings)'}", "",
          "## 6. Processing operations\n", "| Operation | Details |\n|---|---|",
          f"| Collection | {ops.get('collection_method') or 'not provided'} |", f"| Storage | {ops.get('storage_location') or 'not provided'} |",
          f"| Access controls | {ops.get('access_controls') or 'not provided'} |",
          f"| Automated decisions | {'Yes' if ops.get('automated_decisions') else 'No'} |", f"| Profiling | {'Yes' if ops.get('profiling') else 'No'} |", "",
          "## 7. Recipients\n", f"- Internal: {lst(rec.get('internal'), 'none stated')}",
          f"- Processors: {lst(rec.get('external_processors'), 'none')}", f"- Third countries: {lst(rec.get('third_countries'), 'none')}"]
    if rec.get("third_countries"):
        r.append(f"- Transfer mechanism: {rec.get('transfer_mechanism') or 'NOT PROVIDED (see findings)'}")
    r += ["", "## 8. Risks to data subjects (Art. 35(7)(c)-(d))\n", "Ratings below are the assessor's input, not computed by this tool.\n"]
    risks = [x for x in d.get("identified_risks", []) if isinstance(x, dict) and x.get("description")]
    if risks:
        r += ["| # | Risk | Likelihood | Severity | Mitigation | Residual |\n|---|---|---|---|---|---|"]
        r += [f"| {i} | {x['description']} | {x.get('likelihood', '?')} | {x.get('severity', '?')} | {x.get('mitigation', '?')} | {x.get('residual_risk', '?')} |" for i, x in enumerate(risks, 1)]
    else:
        r.append("No risks recorded. Prompts to evaluate:\n")
        for p in suggested_risk_prompts(d):
            r.append(f"- {p['description']} (typical measures: {'; '.join(p['typical_mitigations'][:2])})")
    if d.get("mitigations_planned"):
        r += ["", "**Planned mitigations**\n"] + [f"- {m}" for m in d["mitigations_planned"]]
    r += ["", "## 9. Open gaps\n"]
    r += [f"- `{g['field']}`: {g['rule']}. {g['fix']}" for g in gaps] or ["- None found by the checks in this tool"]
    r += ["", "## 10. DPO advice and sign-off (Art. 35(2))\n",
          "| Role | Name | Date | Opinion / signature |\n|---|---|---|---|",
          "| DPO | | | |", "| Controller representative | | | |", "",
          "Review this DPIA when the processing changes, after an incident, and at a fixed interval you set.", ""]
    return "\n".join(r)


def build_result(d: Dict) -> Dict:
    validate(d)
    req = assess_dpia_requirement(d)
    gaps = find_gaps(d, req)
    actions = [f"{g['field']}: {g['fix']}" for g in gaps[:3]]
    verdict = (f"FIX {len(gaps)} gaps before sign-off" if gaps else "PASS: DPIA drafted, no gaps found by this tool's checks") + \
        ("; DPIA " + ("required" if req["dpia_required"] else "not shown to be required"))
    return {"verdict": verdict, "dpia_required": req["dpia_required"], "threshold": req, "findings": gaps,
            "suggested_risk_prompts": suggested_risk_prompts(d) if not d.get("identified_risks") else [],
            "next_actions": actions, "report_markdown": generate_dpia_report(d, req, gaps)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Generate a DPIA from a JSON processing-activity description")
    ap.add_argument("input", nargs="?", help="JSON input file")
    ap.add_argument("--input", "-i", dest="input_opt", help="same as the positional input")
    ap.add_argument("--output", "-o", help="write the markdown DPIA to this file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--template", action="store_true", help="print a blank JSON input template and exit")
    args = ap.parse_args(argv)
    if args.template:
        print(json.dumps(get_template(), indent=2))
        return 0
    path = args.input_opt or args.input
    if not path:
        print("error: give an input JSON file (or --template to start one)", file=sys.stderr)
        return 2
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        res = build_result(d)
    except OSError as e:
        print(f"error: cannot read {path}: {e.strerror or e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
        return 2
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    fmt = "json" if args.json else args.format
    if args.output:
        Path(args.output).write_text(res["report_markdown"], encoding="utf-8")
    if fmt == "json":
        print(json.dumps(res, indent=2))
    elif args.output:
        print(f"DPIA written to {args.output}")
        print(res["verdict"])
    else:
        print(res["report_markdown"])
        if res["next_actions"]:
            print("\nNext actions:")
            for i, a in enumerate(res["next_actions"], 1):
                print(f"  {i}. {a}")
        print("\n" + res["verdict"])
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
