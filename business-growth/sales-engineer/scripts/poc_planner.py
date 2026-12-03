#!/usr/bin/env python3
"""POC Planner - turn a POC brief into a phased plan, resources, criteria and scorecard.

Reads a JSON brief. The plan is built only from what the brief states: success
criteria come from `success_criteria` / `scope_items`; nothing is invented when
they are missing (the tool exits 2 instead). Criteria without a measurable
target, and missing champion / decision maker / stakeholders / start date, are
reported as findings.

Exit codes: 0 plan complete, 1 findings, 2 unusable input.

Usage:
    python3 poc_planner.py poc_data.json
    python3 poc_planner.py poc_data.json --format json
"""

import argparse
import datetime
import json
import sys
from typing import Any

from se_common import block, load_json_object, top3

# Default phase definitions
DEFAULT_PHASES = [
    {
        "name": "Setup",
        "duration_weeks": 1,
        "description": "Environment provisioning, data migration, initial configuration",
        "activities": [
            "Provision POC environment",
            "Configure authentication and access",
            "Migrate sample data sets",
            "Set up monitoring and logging",
            "Conduct kickoff meeting with stakeholders",
        ],
    },
    {
        "name": "Core Testing",
        "duration_weeks": 2,
        "description": "Primary use case validation and integration testing",
        "activities": [
            "Execute primary use case scenarios",
            "Test core integrations",
            "Validate data flow and transformations",
            "Conduct mid-point review with stakeholders",
            "Document findings and adjust test plan",
        ],
    },
    {
        "name": "Advanced Testing",
        "duration_weeks": 1,
        "description": "Edge cases, performance testing, and security validation",
        "activities": [
            "Execute edge case scenarios",
            "Run performance and load tests",
            "Validate security controls and compliance",
            "Test disaster recovery and failover",
            "Test administrative workflows",
        ],
    },
    {
        "name": "Evaluation",
        "duration_weeks": 1,
        "description": "Scorecard completion, stakeholder review, and go/no-go decision",
        "activities": [
            "Complete evaluation scorecard",
            "Compile POC results documentation",
            "Conduct final stakeholder review",
            "Present go/no-go recommendation",
            "Gather lessons learned",
        ],
    },
]

# Evaluation categories with default weights
DEFAULT_EVAL_CATEGORIES = {
    "Functionality": {
        "weight": 0.30,
        "criteria": [
            "Core feature completeness",
            "Use case coverage",
            "Customization flexibility",
            "Workflow automation",
        ],
    },
    "Performance": {
        "weight": 0.20,
        "criteria": [
            "Response time under load",
            "Throughput capacity",
            "Scalability characteristics",
            "Resource utilization",
        ],
    },
    "Integration": {
        "weight": 0.20,
        "criteria": [
            "API completeness and documentation",
            "Data migration ease",
            "Third-party connector availability",
            "Authentication/SSO integration",
        ],
    },
    "Usability": {
        "weight": 0.15,
        "criteria": [
            "User interface intuitiveness",
            "Learning curve assessment",
            "Documentation quality",
            "Admin console functionality",
        ],
    },
    "Support": {
        "weight": 0.15,
        "criteria": [
            "Technical support responsiveness",
            "Knowledge base quality",
            "Training resources availability",
            "Community and ecosystem",
        ],
    },
}


COMPLEXITY = ("low", "medium", "high")
# Planning heuristics (internal, not an external benchmark): hours per week by complexity.
SE_HOURS = {"low": 15, "medium": 25, "high": 35}
ENG_HOURS = {"low": 5, "medium": 10, "high": 20}
CUSTOMER_HOURS = {"low": 5, "medium": 8, "high": 12}
HOURS_PER_INTEGRATION = 8
PASS_THRESHOLD = 3.5
STRONG_PASS_THRESHOLD = 4.0


def safe_divide(n: float, d: float, default: float = 0.0) -> float:
    return default if d == 0 else n / d


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load_poc_data(path: str) -> dict[str, Any]:
    d = load_json_object(path)
    if not isinstance(d.get("poc_name"), str) or not d["poc_name"].strip():
        block("'poc_name' must be a non-empty string")
    if not d.get("scope_items") and not d.get("success_criteria"):
        block("brief has no 'scope_items' or 'success_criteria'; a POC plan cannot be built without them")
    for key in ("scope_items", "success_criteria", "stakeholders", "phases"):
        if key in d and not isinstance(d[key], list):
            block(f"'{key}' must be an array")
    if "complexity" in d and str(d["complexity"]).lower() not in COMPLEXITY:
        block(f"'complexity' must be one of {'/'.join(COMPLEXITY)}, got {d['complexity']!r}")
    ni = d.get("num_integrations", 0)
    if not isinstance(ni, int) or isinstance(ni, bool) or ni < 0:
        block(f"'num_integrations' must be a non-negative integer, got {ni!r}")
    for i, ph in enumerate(d.get("phases", []), 1):
        if (not isinstance(ph, dict) or not isinstance(ph.get("name"), str)
                or not _num(ph.get("duration_weeks")) or ph["duration_weeks"] <= 0):
            block(f"phase #{i} needs a 'name' and a positive 'duration_weeks'")
    return d


def get_phases(data: dict[str, Any]) -> list[dict[str, Any]]:
    if data.get("phases"):
        return [{"name": p["name"], "duration_weeks": p["duration_weeks"],
                 "description": p.get("description", ""), "activities": list(p.get("activities", []))}
                for p in data["phases"]]
    return DEFAULT_PHASES


def estimate_resources(data: dict[str, Any], phases: list[dict[str, Any]]) -> dict[str, Any]:
    cx = str(data.get("complexity", "medium")).lower()
    ni = data.get("num_integrations", 0)
    weeks = sum(p["duration_weeks"] for p in phases)
    rows = []
    for ph in phases:
        w, n = ph["duration_weeks"], ph["name"]
        se_m = {"Setup": 1.3, "Core Testing": 1.0, "Advanced Testing": 1.0, "Evaluation": 0.7}.get(n, 1.0)
        en_m = {"Setup": 1.5, "Core Testing": 1.0, "Advanced Testing": 1.2, "Evaluation": 0.5}.get(n, 1.0)
        rows.append({"phase": n, "duration_weeks": w, "se_hours": round(SE_HOURS[cx] * w * se_m),
                     "engineering_hours": round(ENG_HOURS[cx] * w * en_m),
                     "customer_hours": round(CUSTOMER_HOURS[cx] * w)})
    integ = ni * HOURS_PER_INTEGRATION
    se = sum(r["se_hours"] for r in rows)
    eng = sum(r["engineering_hours"] for r in rows) + integ
    cust = sum(r["customer_hours"] for r in rows)
    return {"total_duration_weeks": weeks, "complexity": cx,
            "complexity_source": "brief" if "complexity" in data else "not specified, assumed medium",
            "basis": "planning heuristics (hours per week by complexity, 8h per integration), not a benchmark",
            "totals": {"se_hours": se, "engineering_hours": eng, "customer_hours": cust,
                       "total_hours": se + eng + cust},
            "phase_breakdown": rows,
            "additional_resources": {"integration_hours": integ, "num_integrations": ni}}


def build_criteria(data: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for cc in data.get("success_criteria", []):
        if not isinstance(cc, dict):
            cc = {"criterion": str(cc)}
        out.append({"criterion": str(cc.get("criterion") or "").strip(), "metric": cc.get("metric"),
                    "target": cc.get("target"), "category": cc.get("category", "Functionality"),
                    "priority": str(cc.get("priority", "must-have")).lower()})
    for it in data.get("scope_items", []):
        if isinstance(it, dict):
            out.append({"criterion": str(it.get("name") or "").strip(), "metric": it.get("metric"),
                        "target": it.get("target"), "category": it.get("category", "Functionality"),
                        "priority": str(it.get("priority", "must-have")).lower()})
        else:
            out.append({"criterion": f"Validate: {it}", "metric": None, "target": None,
                        "category": "Functionality", "priority": "must-have"})
    for c in out:
        c["measurable"] = bool(c["metric"]) and bool(c["target"])
        if not c["criterion"]:
            c["criterion"] = "(unnamed criterion)"
    return out


def build_scorecard(data: dict[str, Any]) -> dict[str, Any]:
    custom = data.get("evaluation_categories", {})
    cats = {}
    for name, d in DEFAULT_EVAL_CATEGORIES.items():
        c = custom.get(name, {}) if isinstance(custom, dict) else {}
        w = c.get("weight", d["weight"]) if isinstance(c, dict) else d["weight"]
        cats[name] = {"weight": w if _num(w) and w >= 0 else d["weight"],
                      "criteria": c.get("criteria", d["criteria"]) if isinstance(c, dict) else d["criteria"],
                      "score": None, "notes": ""}
    total = sum(c["weight"] for c in cats.values())
    if total > 0 and abs(total - 1.0) > 0.01:
        for c in cats.values():
            c["weight"] = round(c["weight"] / total, 2)
    return {"scoring_scale": {"5": "Exceeds requirements", "4": "Meets requirements",
                              "3": "Partially meets, minor gaps", "2": "Significant gaps",
                              "1": "Does not meet, critical gaps"},
            "categories": cats, "pass_threshold": PASS_THRESHOLD,
            "strong_pass_threshold": STRONG_PASS_THRESHOLD,
            "basis": "default categories, weights and thresholds are internal heuristics; override in the brief"}


def identify_risks(data: dict[str, Any], res: dict[str, Any]) -> list[dict[str, Any]]:
    risks = []
    weeks, ni = res["total_duration_weeks"], data.get("num_integrations", 0)
    st = data.get("stakeholders", [])
    if weeks > 6:
        risks.append({"risk": f"{weeks}-week plan may lose stakeholder attention (heuristic: over 6 weeks)",
                      "probability": "high", "impact": "high", "category": "Timeline",
                      "mitigation": "Schedule weekly checkpoints and deliver a visible result by the end of week 2."})
    elif weeks >= 4:
        risks.append({"risk": f"{weeks}-week plan can slip on unforeseen technical issues",
                      "probability": "medium", "impact": "medium", "category": "Timeline",
                      "mitigation": "Reserve a 20% buffer in each phase and name the critical path in week 1."})
    if ni > 3:
        risks.append({"risk": f"{ni} integrations multiply failure points", "probability": "high",
                      "impact": "high", "category": "Technical",
                      "mitigation": "Rank integrations by business value, test one at a time, keep fallback demo data."})
    elif ni > 0:
        risks.append({"risk": f"{ni} integration(s) depend on customer IT access", "probability": "medium",
                      "impact": "medium", "category": "Technical",
                      "mitigation": "Confirm API access and credentials for each in the setup phase."})
    if data.get("data_ready") is not True:
        risks.append({"risk": "Customer sample data not confirmed (brief has no data_ready: true)",
                      "probability": "medium", "impact": "high", "category": "Data",
                      "mitigation": "Get a sample extract before week 1 ends; prepare synthetic data as fallback."})
    if len(st) > 5:
        risks.append({"risk": f"{len(st)} stakeholders may slow decisions", "probability": "medium",
                      "impact": "medium", "category": "Stakeholder",
                      "mitigation": "Name the decision maker and champion; hold one review per stakeholder group."})
    if res["complexity"] == "high":
        risks.append({"risk": "High complexity needs engineering beyond the SE", "probability": "medium",
                      "impact": "high", "category": "Resource",
                      "mitigation": f"Secure {res['totals']['engineering_hours']}h of engineering time before kickoff."})
    comps = data.get("competitors")
    if isinstance(comps, list) and comps:
        risks.append({"risk": "Competing evaluation by " + ", ".join(map(str, comps)) + " may shift criteria",
                      "probability": "medium", "impact": "medium", "category": "Competitive",
                      "mitigation": "Get the success criteria signed before setup; stay close to the champion."})
    return risks


def go_no_go() -> dict[str, Any]:
    return {"basis": "internal heuristic thresholds; agree them with the buyer before the POC starts",
            "decision_criteria": [
                {"criterion": "Overall scorecard score", "go_threshold": f">={PASS_THRESHOLD} weighted average",
                 "no_go_threshold": "<3.0 weighted average", "conditional_range": f"3.0 - {PASS_THRESHOLD}"},
                {"criterion": "Must-have success criteria met", "go_threshold": "100% pass",
                 "no_go_threshold": "<80% pass", "conditional_range": "80-99% with mitigation plan"},
                {"criterion": "Stakeholder position", "go_threshold": "Champion and decision maker positive",
                 "no_go_threshold": "Decision maker negative", "conditional_range": "Mixed, needs follow-up"},
                {"criterion": "Technical blockers", "go_threshold": "None unresolved and critical",
                 "no_go_threshold": ">2 unresolved critical", "conditional_range": "1-2 with a resolution path"}]}


def _bad_date(v: Any) -> bool:
    try:
        datetime.date.fromisoformat(str(v).strip())
        return False
    except ValueError:
        return True


def plan_poc(data: dict[str, Any]) -> dict[str, Any]:
    phases = get_phases(data)
    res = estimate_resources(data, phases)
    criteria = build_criteria(data)
    risks = identify_risks(data, res)
    cur, timeline = 1, []
    for ph in phases:
        end = cur + ph["duration_weeks"] - 1
        timeline.append({"phase": ph["name"], "start_week": cur, "end_week": end,
                         "duration_weeks": ph["duration_weeks"], "description": ph["description"],
                         "activities": ph["activities"]})
        cur = end + 1
    stakeholders = []
    for s in data.get("stakeholders", []):
        d = s if isinstance(s, dict) else {"name": str(s)}
        stakeholders.append({"name": d.get("name", "Unknown"), "role": d.get("role", "Evaluator"),
                             "engagement": d.get("engagement", "Weekly updates, phase reviews")})
    info = {k: data.get(k) or "Not specified" for k in
            ("poc_name", "customer", "opportunity_value", "start_date", "champion", "decision_maker")}
    info["complexity"] = res["complexity"]

    findings = []
    for c in criteria:
        if not c["measurable"]:
            missing = [k for k in ("metric", "target") if not c[k]]
            findings.append({"rule": "success criterion needs a metric and a target",
                             "quote": f"{c['criterion']} (missing {' and '.join(missing)})", "severity": "high",
                             "fix": f"Rewrite as '<metric> <operator> <value> measured by <who/how>' for "
                                    f"'{c['criterion']}', e.g. 'p95 dashboard load under N s at M concurrent users', "
                                    "and get the buyer to sign it before kickoff."})
    for key, label in (("champion", "champion"), ("decision_maker", "decision maker"), ("start_date", "start date")):
        if not data.get(key):
            findings.append({"rule": f"{label} named in the brief", "quote": f"'{key}' is missing",
                             "severity": "high" if key != "start_date" else "low",
                             "fix": f"Add '{key}' to the brief"
                                    + (" (the person who will advocate internally and sign off)" if key != "start_date" else
                                       " so the timeline has calendar dates")})
    sd = data.get("start_date")
    if sd and _bad_date(sd):
        findings.append({"rule": "start_date must be a calendar date (YYYY-MM-DD)",
                         "quote": f"start_date: {sd!r}", "severity": "high",
                         "fix": "Replace it with an ISO date such as 2026-01-12 so the timeline has real dates."})
    if not stakeholders:
        findings.append({"rule": "stakeholder map present", "quote": "'stakeholders' is missing or empty",
                         "severity": "high",
                         "fix": "List each evaluator with name, role and engagement cadence before setup starts."})
    unmeasured_must = sum(1 for c in criteria if c["priority"] == "must-have" and not c["measurable"])
    actions = []
    if unmeasured_must:
        actions.append(f"Put a metric and target on the {unmeasured_must} unmeasured must-have criteria, then get sign-off.")
    if not data.get("champion") or not data.get("decision_maker"):
        actions.append("Name the champion and the decision maker in the brief.")
    if not stakeholders:
        actions.append("List the evaluators and how often each is updated.")
    rows = ["| # | Priority | Criterion | Metric | Target |", "|---|---|---|---|---|"]
    for i, c in enumerate(criteria, 1):
        rows.append(f"| {i} | {c['priority']} | {c['criterion']} | {c['metric'] or 'TBD'} | {c['target'] or 'TBD'} |")
    return {"verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
            "read": {"success_criteria": len(data.get("success_criteria", [])),
                     "scope_items": len(data.get("scope_items", [])), "stakeholders": len(stakeholders),
                     "phases": len(phases), "phases_source": "brief" if data.get("phases") else "default 5-week plan"},
            "poc_info": info, "timeline": timeline, "resource_allocation": res,
            "success_criteria": criteria, "evaluation_scorecard": build_scorecard(data),
            "risk_register": risks, "go_no_go_framework": go_no_go(), "stakeholder_plan": stakeholders,
            "findings": findings, "next_actions": top3(actions),
            "success_criteria_markdown": "\n".join(rows)}


def format_text(r: dict[str, Any]) -> str:
    i, res = r["poc_info"], r["resource_allocation"]
    rd = r["read"]
    L = [f"{r['verdict']}: {len(r['success_criteria'])} criteria, {res['total_duration_weeks']} weeks, "
         f"{res['totals']['total_hours']}h planned", "", "# POC plan"]
    for k, lab in (("poc_name", "POC"), ("customer", "Customer"), ("opportunity_value", "Opportunity value"),
                   ("complexity", "Complexity"), ("start_date", "Start date"), ("champion", "Champion"),
                   ("decision_maker", "Decision maker")):
        L.append(f"- {lab}: {i[k]}")
    L.append(f"- Read: {rd['success_criteria']} success criteria, {rd['scope_items']} scope items, "
             f"{rd['stakeholders']} stakeholders, phases from {rd['phases_source']}")
    L += ["", "## Timeline"]
    for p in r["timeline"]:
        wk = f"Week {p['start_week']}" if p["start_week"] == p["end_week"] else f"Weeks {p['start_week']}-{p['end_week']}"
        L.append(f"- {p['phase']} ({wk}): {p['description']}")
        L += [f"    - {a}" for a in p["activities"]]
    L += ["", f"## Resources ({res['complexity']}, {res['complexity_source']}; {res['basis']})",
          f"{'Phase':<20}{'Weeks':>6}{'SE':>7}{'Eng':>7}{'Cust':>7}"]
    for p in res["phase_breakdown"]:
        L.append(f"{p['phase'][:19]:<20}{p['duration_weeks']:>6}{p['se_hours']:>6}h{p['engineering_hours']:>6}h{p['customer_hours']:>6}h")
    t = res["totals"]
    L.append(f"Totals: SE {t['se_hours']}h, Eng {t['engineering_hours']}h (incl. "
             f"{res['additional_resources']['integration_hours']}h integrations), Customer {t['customer_hours']}h")
    if r["findings"]:
        L += ["", "## Findings"]
        for n, f in enumerate(r["findings"], 1):
            L += [f"{n}. [{f['severity']}] {f['quote']}", f"   Rule: {f['rule']}", f"   Fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    L += ["", "## Risk register"]
    for k in r["risk_register"]:
        L.append(f"- [{k['impact']}] {k['risk']} -> {k['mitigation']}")
    sc = r["evaluation_scorecard"]
    L += ["", f"## Scorecard (pass >= {sc['pass_threshold']}/5, strong >= {sc['strong_pass_threshold']}/5; {sc['basis']})"]
    for n, c in sc["categories"].items():
        L.append(f"- {n} ({c['weight']:.0%}): " + "; ".join(c["criteria"]))
    g = r["go_no_go_framework"]
    L += ["", f"## Go / no-go ({g['basis']})"]
    for d in g["decision_criteria"]:
        L.append(f"- {d['criterion']}: GO {d['go_threshold']} | CONDITIONAL {d['conditional_range']} | NO-GO {d['no_go_threshold']}")
    if r["stakeholder_plan"]:
        L += ["", "## Stakeholders"] + [f"- {s['name']} ({s['role']}): {s['engagement']}" for s in r["stakeholder_plan"]]
    L += ["", "## Success criteria (paste into the POC agreement)", r["success_criteria_markdown"]]
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(
        description="Plan a proof of concept from a JSON brief: timeline, resources, criteria, scorecard, risks.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=("The brief needs poc_name and at least one of scope_items / success_criteria.\n"
                "Criteria with no metric and target are reported as findings.\n"
                "Exit codes: 0 plan complete, 1 findings, 2 unusable input.\n"
                "Example: python3 poc_planner.py assets/sample_poc_brief.json"))
    p.add_argument("input", nargs="?", help="JSON POC brief")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text", dest="fmt")
    p.add_argument("--json", action="store_const", const="json", dest="fmt", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        block("no input file given (see --help)")
    res = plan_poc(load_poc_data(path))
    print(json.dumps(res, indent=2) if a.fmt == "json" else format_text(res))
    sys.exit(0 if res["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
