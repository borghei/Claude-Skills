#!/usr/bin/env python3
"""Check a declared EU AI Act high-risk readiness file, article by article.

Reads an AI-system YAML file you fill in. Each control is true (evidence exists),
false (known gap) or absent (not answered). Absent is reported as unanswered, never
scored as a gap or as done. The tool checks declarations; it does not inspect the system.

Exit codes: 0 every applicable control confirmed; 1 gaps or unanswered controls;
2 unusable input (missing, unreadable, empty, no recognisable fields).

Usage:
    python3 ai_act_readiness_score.py ai-system.yaml
    python3 ai_act_readiness_score.py --config ai-system.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from _yaml_lite import parse_yaml

# article -> control -> concrete fix (the evidence to produce)
CHECKLIST: dict[str, dict[str, str]] = {
    "Art9_Risk_Management": {
        "risk_management_system_documented": "Write the Art. 9 risk management procedure: scope, owners, review cadence, risk register template.",
        "continuous_risk_identification": "Add a scheduled risk review (e.g. per release) with dated entries in the risk register.",
        "mitigation_measures_implemented": "For each register entry record the mitigation, owner and the test that shows it works.",
        "post_market_risk_integration": "Feed post-market monitoring findings back into the risk register; document the loop.",
    },
    "Art10_Data_Governance": {
        "training_data_documented": "Document each training/validation/test dataset: source, collection method, size, labelling.",
        "data_quality_metrics": "Define and record data quality metrics (completeness, label error rate) with thresholds.",
        "representativeness_analysis": "Compare dataset distribution to the intended deployment population; record gaps.",
        "bias_examination": "Run and file a bias examination for the groups the system affects, with results and actions.",
        "data_preparation_documented": "Document cleaning, labelling, enrichment and aggregation steps in the data pipeline record.",
    },
    "Art11_Technical_Documentation": {
        "annex_iv_documentation": "Build the technical file against each Annex IV heading; track a section-by-section status table.",
        "documentation_current": "Tie technical file updates to the release process; record the version covered.",
        "system_architecture_documented": "Add an architecture description (components, data flows, third-party models) to the file.",
    },
    "Art12_Record_Keeping": {
        "automatic_logging_enabled": "Enable automatic event logging over the system lifetime; show a sample log extract.",
        "log_retention_period_defined": "State the log retention period (at least six months unless other law says otherwise, Art. 19/26) in the policy.",
        "authority_access_procedure": "Write the procedure for giving a market surveillance authority access to logs.",
    },
    "Art13_Transparency_Deployers": {
        "instructions_for_use": "Publish instructions for use covering provider identity, purpose, performance and oversight.",
        "performance_characteristics_documented": "State accuracy levels and test conditions in the instructions for use.",
        "limitations_documented": "List known limitations and foreseeable misuse in the instructions for use.",
        "input_output_specified": "Specify input data requirements and output formats for deployers.",
    },
    "Art14_Human_Oversight": {
        "oversight_measures_designed": "Document the oversight design: who oversees, what they see, what they can override.",
        "oversight_personnel_trained": "Train named oversight staff; keep dated attendance and competence records.",
        "intervention_tested": "Run and record a test where an overseer overrides or reverses an output.",
        "stop_mechanism_tested": "Test the stop/halt control and file the result.",
    },
    "Art15_Accuracy_Robustness_Cyber": {
        "accuracy_metrics_declared": "Declare accuracy metrics and measured values in the technical file.",
        "adversarial_testing_performed": "Run adversarial/robustness tests and file the report.",
        "cybersecurity_documented": "Document the security measures protecting the system and its data.",
        "data_poisoning_resilience": "Document and test controls against training-data poisoning and model manipulation.",
    },
    "Art17_QMS": {
        "qms_documented": "Document the quality management system covering the Art. 17(1) aspects.",
        "compliance_strategy": "Write the regulatory compliance strategy, including conformity assessment route.",
        "techniques_documented": "Document design, development and verification techniques and procedures.",
        "testing_strategy": "Document test and validation procedures with frequency and pass criteria.",
    },
    "Art72_Post_Market_Monitoring": {
        "monitoring_plan_documented": "Write the post-market monitoring plan (Art. 72) and include it in the technical file.",
        "active_monitoring": "Start collecting real-world performance data against the plan and keep the records.",
        "drift_detection": "Implement drift detection on inputs/outputs with alert thresholds.",
        "periodic_reviews": "Schedule periodic monitoring reviews with minutes and actions.",
    },
    "Art73_Serious_Incident_Reporting": {
        "incident_identification_process": "Define what counts as a serious incident and how staff escalate it.",
        "15_day_reporting_capability": "Prepare the reporting template and on-call owner able to notify the authority within the Art. 73 deadline (15 days general rule; shorter for some cases).",
        "incident_log_maintained": "Keep an incident log with date, description, root cause and report status.",
    },
    "Art4_AI_Literacy": {
        "training_provided": "Deliver AI literacy training to staff operating the system; keep records.",
        "role_based_content": "Tailor the content by role (operator, overseer, developer).",
        "periodic_refresh": "Schedule a refresh cycle and record the next date.",
    },
}
ALWAYS_APPLICABLE = {"Art4_AI_Literacy"}
HIGH_RISK_CLASSES = {"high-risk", "high_risk", "high"}
VALID_CLASSES = HIGH_RISK_CLASSES | {"limited-risk", "limited_risk", "limited", "minimal-risk", "minimal_risk", "minimal"}
TOP_LEVEL_KEYS = {"system_name", "risk_class", "annex_iii_areas", "articles"}


def evaluate(doc: dict) -> dict:
    system = doc.get("system_name") or "<unnamed>"
    declared = doc.get("risk_class")
    areas = doc.get("annex_iii_areas") or []
    if not isinstance(areas, list):
        areas = [areas]
    articles = doc.get("articles") or {}
    if not isinstance(articles, dict):
        articles = {}
    high_risk = str(declared).lower() in HIGH_RISK_CLASSES or bool(areas)

    findings: list[dict] = []
    per_article = []
    for art, controls in CHECKLIST.items():
        applicable = high_risk or art in ALWAYS_APPLICABLE
        given = articles.get(art) or {}
        if not isinstance(given, dict):
            given = {}
        row = {"article": art, "applicable": applicable, "confirmed": 0, "gaps": 0,
               "unanswered": 0, "total": len(controls)}
        if applicable:
            for ctl, fix in controls.items():
                val = given.get(ctl, "__absent__")
                if val is True:
                    row["confirmed"] += 1
                    continue
                if val == "__absent__" or val is None:
                    row["unanswered"] += 1
                    quote, issue = f"{art}.{ctl}: (not declared)", "unanswered"
                elif val is False:
                    row["gaps"] += 1
                    quote, issue = f"{art}.{ctl}: false", "gap"
                else:
                    row["unanswered"] += 1
                    quote, issue = f"{art}.{ctl}: {val!r} (expected true or false)", "unanswered"
                findings.append({"article": art, "control": ctl, "issue": issue,
                                 "input": quote, "fix": fix})
        for ctl in given:
            if ctl not in controls:
                findings.append({"article": art, "control": ctl, "issue": "unknown-control",
                                 "input": f"{art}.{ctl}: {given[ctl]!r}",
                                 "fix": f"Rename or remove; known controls: {', '.join(controls)}."})
        per_article.append(row)
    for art in articles:
        if art not in CHECKLIST:
            findings.append({"article": art, "control": "", "issue": "unknown-article",
                             "input": f"articles.{art}",
                             "fix": f"Use one of: {', '.join(CHECKLIST)}."})

    if declared is None:
        findings.append({"article": "classification", "control": "risk_class", "issue": "unanswered",
                         "input": "risk_class: (not declared)",
                         "fix": "Set risk_class to high-risk, limited-risk or minimal-risk after classifying under Art. 6 / Annex III."})
    elif areas and str(declared).lower() not in HIGH_RISK_CLASSES:
        findings.append({"article": "classification", "control": "risk_class", "issue": "classification-conflict",
                         "input": f"risk_class: {declared}; annex_iii_areas: {areas}",
                         "fix": "Either set risk_class to high-risk, or file the Art. 6(3) exemption assessment and remove annex_iii_areas."})

    gaps = [f for f in findings if f["issue"] in ("gap", "classification-conflict")]
    order = {"classification-conflict": 0, "gap": 1, "unanswered": 2}
    next_actions = []
    for f in sorted(findings, key=lambda f: order.get(f["issue"], 3))[:3]:
        next_actions.append(f"{f['input']} -> {f['fix']}")
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {"system_name": system, "declared_risk_class": declared, "annex_iii_areas": areas,
            "high_risk_checklist_applies": high_risk, "verdict": verdict,
            "read": {"articles_in_file": len(articles),
                     "controls_checked": sum(r["total"] for r in per_article if r["applicable"]),
                     "confirmed": sum(r["confirmed"] for r in per_article)},
            "articles": per_article, "findings": findings, "next_actions": next_actions,
            "gap_count": len(gaps)}


def render_text(r: dict) -> str:
    o = [f"# EU AI Act readiness: {r['system_name']}", "",
         f"Declared risk class: {r['declared_risk_class'] or 'not declared'}",
         f"Read: {r['read']['articles_in_file']} article block(s); "
         f"{r['read']['confirmed']}/{r['read']['controls_checked']} applicable controls confirmed.", ""]
    if not r["high_risk_checklist_applies"]:
        o += ["Note: declared class is not high-risk and no Annex III area is listed, so only "
              "Art. 4 (AI literacy) is checked. This is a declaration, not a classification.", ""]
    o += ["| Article | Confirmed | Gaps | Unanswered |", "|---|---|---|---|"]
    for a in r["articles"]:
        if a["applicable"]:
            o.append(f"| {a['article']} | {a['confirmed']}/{a['total']} | {a['gaps']} | {a['unanswered']} |")
    if r["findings"]:
        o += ["", "## Findings", ""]
        for f in r["findings"]:
            o.append(f"- [{f['issue']}] `{f['input']}`")
            o.append(f"  Fix: {f['fix']}")
        o += ["", "## Gap checklist (paste-ready)", ""]
        for f in r["findings"]:
            if f["issue"] in ("gap", "unanswered"):
                o.append(f"- [ ] {f['article']}: {f['control']}")
        o += ["", "## Next actions", ""]
        for i, a in enumerate(r["next_actions"], 1):
            o.append(f"{i}. {a}")
    o += ["", r["verdict"] if r["verdict"] == "PASS" else
          f"{r['verdict']} (declared answers only; not a conformity assessment)"]
    return "\n".join(o)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Check declared EU AI Act high-risk readiness (per article).",
                                epilog="Exit: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="AI system YAML file")
    p.add_argument("--config", help="AI system YAML file (same as positional)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    return p.parse_args(argv)


def main() -> int:
    args = parse_args()
    path = args.config or args.input
    if not path:
        print("error: provide the AI system YAML file (positional or --config)", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    doc = parse_yaml(text)
    if not doc:
        print(f"error: {path} is empty or not a YAML mapping", file=sys.stderr)
        return 2
    if not (set(doc) & TOP_LEVEL_KEYS):
        print(f"error: {path} has none of the expected keys ({', '.join(sorted(TOP_LEVEL_KEYS))})",
              file=sys.stderr)
        return 2
    rc = doc.get("risk_class")
    if rc is not None and str(rc).lower() not in VALID_CLASSES:
        print(f"error: {path}: risk_class {rc!r} must be one of high-risk, limited-risk, minimal-risk",
              file=sys.stderr)
        return 2
    if "articles" in doc and doc["articles"] is not None and not isinstance(doc["articles"], dict):
        print(f"error: {path}: articles must be a mapping of article name to controls, got {doc['articles']!r}",
              file=sys.stderr)
        return 2
    r = evaluate(doc)
    out = json.dumps(r, indent=2) if (args.json or args.format == "json") else render_text(r)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(out)
    return 0 if r["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
