#!/usr/bin/env python3
"""
C-Suite Ecosystem Mapper - Visualize advisor relationships and coverage.

Maps the C-suite advisory ecosystem, identifies coverage gaps,
tracks cross-functional dependencies, and generates ecosystem health reports.

Input: --active NAME... or a JSON file {"active_skills": [...], "recent_queries":
[{"routed_to": "CFO"}], "decisions_logged": 12}. Names match the role name or the
skill path, case-insensitively. Use --demo for a labelled sample.

Exit codes: 0 core coverage complete, 1 findings (core gap, unknown name, no
decisions logged), 2 unusable input.
"""

import argparse
import json
import sys


ECOSYSTEM = {
    "c_suite": {
        "CEO": {"domain": "Vision, strategy, investor relations", "path": "ceo-advisor"},
        "CTO": {"domain": "Technology, architecture, engineering", "path": "cto-advisor"},
        "CFO": {"domain": "Finance, fundraising, budgets", "path": "cfo-advisor"},
        "CMO": {"domain": "Marketing, positioning, brand", "path": "cmo-advisor"},
        "COO": {"domain": "Operations, process, execution", "path": "coo-advisor"},
        "CHRO": {"domain": "People, hiring, org design", "path": "chro-advisor"},
        "CPO": {"domain": "Product, PMF, portfolio", "path": "cpo-advisor"},
        "CRO": {"domain": "Revenue, sales, pricing", "path": "cro-advisor"},
        "CISO": {"domain": "Security, compliance, risk", "path": "ciso-advisor"},
    },
    "orchestration": {
        "Chief of Staff": {"domain": "Routing, synthesis, decision log", "path": "chief-of-staff"},
        "Board Meeting": {"domain": "Multi-agent deliberation protocol", "path": "board-meeting"},
        "Board Deck Builder": {"domain": "Board presentation assembly", "path": "board-deck-builder"},
        "Decision Logger": {"domain": "Two-layer decision memory", "path": "decision-logger"},
    },
    "strategic": {
        "Competitive Intel": {"domain": "Market and competitor tracking", "path": "competitive-intel"},
        "M&A Playbook": {"domain": "Acquisition and merger strategy", "path": "ma-playbook"},
        "Company OS": {"domain": "Operating system design", "path": "company-os"},
        "Change Management": {"domain": "Organizational change rollout", "path": "change-management"},
        "Culture Architect": {"domain": "Culture as operational system", "path": "culture-architect"},
        "Strategic Alignment": {"domain": "Goal cascade and alignment", "path": "strategic-alignment"},
    },
}

CROSS_DEPENDENCIES = [
    {"from": "CEO", "to": "CFO", "on": "Fundraising, board prep"},
    {"from": "CEO", "to": "CHRO", "on": "Org design, culture"},
    {"from": "CFO", "to": "CHRO", "on": "Headcount budget, equity"},
    {"from": "CTO", "to": "CISO", "on": "Security architecture"},
    {"from": "CTO", "to": "CPO", "on": "Technical feasibility"},
    {"from": "CMO", "to": "CRO", "on": "Pipeline, demand gen"},
    {"from": "CRO", "to": "CFO", "on": "Revenue forecasting"},
    {"from": "CISO", "to": "CRO", "on": "Security questionnaires for deals"},
    {"from": "COO", "to": "CHRO", "on": "Process + people alignment"},
    {"from": "Change Management", "to": "COO", "on": "Process change rollout"},
    {"from": "Change Management", "to": "CHRO", "on": "People impact"},
]


REQUIRED = ("c_suite", "orchestration")  # gaps here are findings; "strategic" gaps are informational


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def map_ecosystem(data: dict) -> dict:
    active_raw = data.get("active_skills")
    if not isinstance(active_raw, list) or not all(isinstance(x, str) for x in active_raw):
        die("'active_skills' must be a list of strings")
    if not active_raw:
        die("no active skills given: pass --active NAME... or a JSON file with 'active_skills'")
    queries = data.get("recent_queries")
    if queries is not None and not isinstance(queries, list):
        die("'recent_queries' must be a list")
    decisions = data.get("decisions_logged")
    if decisions is not None and (not isinstance(decisions, int) or decisions < 0):
        die("'decisions_logged' must be a non-negative integer")

    active = {a.strip().lower() for a in active_raw}
    known = set()
    for skills in ECOSYSTEM.values():
        for name, cfg in skills.items():
            known |= {name.lower(), cfg["path"].lower()}
    unknown = [a for a in active_raw if a.strip().lower() not in known]

    findings, gaps, cats, details = [], [], {}, {}
    for cat, skills in ECOSYSTEM.items():
        details[cat] = {}
        n_active = 0
        for name, cfg in skills.items():
            on = name.lower() in active or cfg["path"].lower() in active
            n_active += on
            details[cat][name] = {"domain": cfg["domain"], "path": cfg["path"], "active": on}
            if not on:
                gaps.append({"skill": name, "category": cat, "domain": cfg["domain"], "path": cfg["path"]})
        cats[cat] = {"total": len(skills), "active": n_active, "coverage_pct": round(n_active / len(skills) * 100)}

    for g in gaps:
        if g["category"] in REQUIRED:
            findings.append({"rule": "core-role-inactive", "quote": g["skill"],
                             "fix": f"Activate {g['skill']} ({g['domain']}): add '{g['skill']}' or '{g['path']}' to active_skills once its skill folder is installed."})
    for u in unknown:
        findings.append({"rule": "unknown-skill-name", "quote": u,
                         "fix": "Not a known role or skill path; use one of: " + ", ".join(sorted({n for s in ECOSYSTEM.values() for n in s})) + "."})

    usage = {}
    for q in queries or []:
        role = q.get("routed_to") if isinstance(q, dict) else None
        if role:
            usage[role] = usage.get(role, 0) + 1
    if queries is None:
        util = {"queries_analyzed": None, "note": "recent_queries not provided; utilization not assessed"}
    else:
        util = {"queries_analyzed": len(queries), "by_role": usage,
                "most_consulted": max(usage, key=usage.get) if usage else None,
                "least_consulted": min(usage, key=usage.get) if usage else None}
        for r in usage:
            if r.lower() not in active:
                findings.append({"rule": "queries-routed-to-inactive-role", "quote": f"{r} ({usage[r]} queries)",
                                 "fix": f"Add {r} to active_skills or stop routing to it."})
    if decisions is None:
        dec = "decisions_logged not provided; decision logging not assessed"
    elif decisions == 0:
        dec = "0 logged"
        findings.append({"rule": "no-decisions-logged", "quote": "decisions_logged: 0",
                         "fix": "Log each routed decision (decision-logger skill) so rejected proposals do not resurface."})
    else:
        dec = f"{decisions} logged"

    return {
        "summary": {"total_skills": sum(len(v) for v in ECOSYSTEM.values()),
                    "active_recognized": sum(c["active"] for c in cats.values()),
                    "unrecognized_names": unknown, "categories": cats},
        "category_details": details, "coverage_gaps": gaps,
        "dependency_map": CROSS_DEPENDENCIES, "utilization": util, "decisions": dec,
        "findings": findings,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "next_actions": [f["fix"] for f in findings[:3]] or ["Keep the decision log current; no coverage gaps in core roles."],
    }


def format_text(r: dict, demo: bool = False) -> str:
    s = r["summary"]
    L = []
    if demo:
        L.append("DEMO DATA (built-in sample, not your ecosystem)")
    L.append(f"Read: {s['active_recognized']} recognized active of {s['total_skills']} known; unrecognized: {', '.join(s['unrecognized_names']) or 'none'}")
    L.append("")
    for cat, det in r["category_details"].items():
        c = s["categories"][cat]
        L.append(f"{cat.upper().replace('_', ' ')} ({c['active']}/{c['total']}, {c['coverage_pct']}%)")
        for name, cfg in det.items():
            L.append(f"  {'[x]' if cfg['active'] else '[ ]'} {name:<20} {cfg['domain']}")
        L.append("")
    u = r["utilization"]
    if u.get("by_role"):
        L.append("Utilization:")
        for role, n in sorted(u["by_role"].items(), key=lambda x: -x[1]):
            L.append(f"  {role:<8} {'#' * min(20, n)} ({n})")
    else:
        L.append(f"Utilization: {u.get('note', 'no routed queries in input')}")
    L.append(f"Decisions: {r['decisions']}")
    if r["findings"]:
        L += ["", "Findings:"] + [f'  - {f["rule"]}: "{f["quote"]}" -> {f["fix"]}' for f in r["findings"]]
        L += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"][:3], 1)]
    L.append(r["verdict"])
    return "\n".join(L)


DEMO = {
    "active_skills": ["CEO", "CFO", "CTO", "CMO", "CHRO", "CISO", "CPO", "CRO", "COO", "Chief of Staff", "Board Meeting"],
    "recent_queries": [{"routed_to": x} for x in ["CFO", "CFO", "CEO", "CTO", "CHRO", "CFO", "CMO", "CISO"]],
    "decisions_logged": 12,
}


def main():
    ap = argparse.ArgumentParser(description="Map C-suite advisory ecosystem")
    ap.add_argument("input", nargs="?", help="JSON file with ecosystem data")
    ap.add_argument("--input", "-i", dest="input_opt", help="Same as the positional argument")
    ap.add_argument("--active", nargs="*", default=None, help="Active skills (role names or paths)")
    ap.add_argument("--demo", action="store_true", help="Use built-in sample data (labelled DEMO DATA)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    a = ap.parse_args()
    path = a.input_opt or a.input
    if a.demo:
        data = dict(DEMO)
    elif path:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, UnicodeDecodeError) as e:
            die(f"cannot read {path}: {e}")
        except json.JSONDecodeError as e:
            die(f"{path} is not valid JSON: {e}")
        if not isinstance(data, dict):
            die("input must be a JSON object")
    elif a.active:
        data = {"active_skills": a.active}
    else:
        die("no input: pass a JSON file, --active NAME..., or --demo")
    r = map_ecosystem(data)
    if a.json or a.format == "json":
        if a.demo:
            r["demo"] = True
        print(json.dumps(r, indent=2))
    else:
        print(format_text(r, a.demo))
    sys.exit(0 if not r["findings"] else 1)


if __name__ == "__main__":
    main()
