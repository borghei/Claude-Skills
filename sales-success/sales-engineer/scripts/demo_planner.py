#!/usr/bin/env python3
"""Turn discovery data into a demo plan (CONNECT-CONTEXT-SHOW-SUMMARIZE-CLOSE).

Input: JSON or CSV, one prospect per record. Required: company and at least one
use case. The plan only contains what the record says; anything missing is
listed as a finding with the exact field to add, never filled with a stand-in.

JSON fields: company, industry, deal_size, account_executive, demo_date,
attendees [{name, role, priority}], use_cases [{use_case, pain_point, priority}]
(or strings), objections [{objection, response}], competitors, differentiators,
tech_stack, integrations_needed, demo_environment, success_criteria.
CSV uses semicolon lists (attendees, use_cases, pain_points, objections ...) or
numbered columns (use_case_1, pain_point_1, use_case_1_priority, attendee_1_name ...).

Exit codes: 0 plan is complete, 1 plan written but fields are missing, 2 unusable input.

Usage:
    python3 scripts/demo_planner.py prospect.json --duration 60
    python3 scripts/demo_planner.py --data prospect.json --format json
"""

import argparse
import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from se_common import InputError, load_records, pick  # noqa: E402

# Agenda minutes per duration: a planning template of this skill (heuristic), not a benchmark.
AGENDA = {
    30: (3, 3, 15, 4, 5), 45: (5, 5, 20, 5, 10), 60: (5, 10, 30, 5, 10), 90: (5, 10, 50, 10, 15),
}
STEPS = ("CONNECT", "CONTEXT", "SHOW", "SUMMARIZE", "CLOSE")
STEP_TEXT = ("Recap discovery, confirm priorities, set agenda",
             "Frame the solution in the prospect's own words and pains",
             "Demonstrate the use cases below, one pain at a time",
             "Recap value shown, address open concerns",
             "Agree next steps, owners and dates")
RANK = {"critical": 3, "high": 2, "medium": 1, "low": 0}
MIN_PER_USE_CASE = 8  # heuristic


def as_list(v):
    if v is None:
        return []
    if isinstance(v, list):
        return v
    sep = ";" if ";" in str(v) else ","
    return [x.strip() for x in str(v).split(sep) if x.strip()]


def strs(v):
    return [str(x) for x in as_list(v)]


def attendees(rec):
    out = []
    for i in range(1, 8):
        n = pick(rec, f"attendee_{i}_name", f"stakeholder_{i}")
        if n:
            out.append({"name": str(n), "role": str(pick(rec, f"attendee_{i}_role", f"role_{i}") or ""),
                        "priority": str(pick(rec, f"attendee_{i}_priority", f"priority_{i}") or "")})
    if out:
        return out
    raw = as_list(pick(rec, "attendees", "stakeholders"))
    roles = as_list(pick(rec, "roles"))
    for i, a in enumerate(raw):
        if isinstance(a, dict):
            out.append({"name": str(a.get("name", "")), "role": str(a.get("role", "")), "priority": str(a.get("priority", ""))})
        else:
            out.append({"name": str(a), "role": str(roles[i]) if i < len(roles) else "", "priority": ""})
    return [a for a in out if a["name"]]


def use_cases(rec):
    out = []
    for i in range(1, 8):
        u = pick(rec, f"use_case_{i}")
        if u:
            out.append({"use_case": str(u), "pain_point": str(pick(rec, f"pain_point_{i}", f"use_case_{i}_pain") or ""),
                        "priority": str(pick(rec, f"use_case_{i}_priority") or "")})
    if not out:
        raw = as_list(pick(rec, "use_cases", "requirements"))
        pains = as_list(pick(rec, "pain_points"))
        for i, u in enumerate(raw):
            if isinstance(u, dict):
                out.append({"use_case": str(u.get("use_case", u.get("name", ""))), "pain_point": str(u.get("pain_point", "")),
                            "priority": str(u.get("priority", ""))})
            else:
                out.append({"use_case": str(u), "pain_point": str(pains[i]) if i < len(pains) else "", "priority": ""})
    out = [u for u in out if u["use_case"]]
    for u in out:
        u["priority"] = u["priority"].lower()
    return out


def objections(rec):
    out = []
    for i in range(1, 6):
        o = pick(rec, f"objection_{i}")
        if o:
            out.append({"objection": str(o), "response": str(pick(rec, f"objection_{i}_response") or "")})
    if not out:
        for o in as_list(pick(rec, "objections", "concerns")):
            if isinstance(o, dict):
                out.append({"objection": str(o.get("objection", "")), "response": str(o.get("response", ""))})
            else:
                out.append({"objection": str(o), "response": ""})
    return [o for o in out if o["objection"]]


def plan(rec, idx, duration):
    company = pick(rec, "company", "prospect", "name")
    ucs = use_cases(rec)
    if not company or not ucs:
        raise InputError(f"record {idx} needs a company and at least one use case "
                         f"(found company={'yes' if company else 'no'}, use cases={len(ucs)})")
    company = str(company)
    base = min(AGENDA, key=lambda d: abs(d - duration))
    mins = AGENDA[base]
    cap = max(1, mins[2] // MIN_PER_USE_CASE)
    # stable sort: higher priority first, original order kept within a priority
    ordered = sorted(ucs, key=lambda u: -RANK.get(u["priority"], 1))
    shown, deferred = ordered[:cap], ordered[cap:]
    att, objs = attendees(rec), objections(rec)
    comps, diffs = strs(pick(rec, "competitors", "competition")), strs(pick(rec, "differentiators"))
    env = pick(rec, "demo_environment", "demo_url")
    success = pick(rec, "demo_success_criteria", "success_criteria")
    F = []

    def add(rule, quote, fix):
        F.append({"company": company, "rule": rule, "input": quote, "fix": fix})

    if not att:
        add("no attendees", "attendees: (none)", "Add attendees with role and top priority, e.g. attendees: [{\"name\": \"Dana Roe\", \"role\": \"CISO\", \"priority\": \"audit evidence\"}]; the plan orders use cases by who is in the room.")
    for a in att:
        if not a["role"] or not a["priority"]:
            add("attendee missing role or priority", a["name"], f"Add role and top priority for {a['name']}.")
    for u in ucs:
        if not u["pain_point"]:
            add("use case without a pain point", u["use_case"], f"Write the discovery pain this answers, e.g. pain_point: \"<what breaks today without {u['use_case']}>\"; a demo step with no pain is a feature tour.")
        if u["priority"] not in RANK:
            add("use case priority missing or unrecognised", f"{u['use_case']} (priority: '{u['priority']}')", "Set priority to critical, high, medium or low (scored as medium meanwhile).")
    for u in deferred:
        if RANK.get(u["priority"], 1) >= 3:
            add("critical use case does not fit the demo time", u["use_case"], f"Move to a {min(d for d in AGENDA if d > base) if base < 90 else 90}+ minute slot, or drop a lower-priority use case.")
    for o in objs:
        if not o["response"]:
            add("objection without a prepared response", o["objection"], f"Write the response with evidence, e.g. objections: [{{\"objection\": \"{o['objection']}\", \"response\": \"<proof point + reference>\"}}].")
    if not objs:
        add("no anticipated objections", "objections: (none)", "List at least the top objection from discovery with a response.")
    for c in comps:
        if not diffs:
            add("competitor named without differentiators", c, f"Add differentiators vs {c}: one specific capability you can show live.")
            break
    if not success:
        add("no demo success criteria", "success_criteria: (none)", "Add one observable outcome, e.g. success_criteria: \"Champion confirms SSO fit and agrees a POC kickoff date\".")
    if not env:
        add("no demo environment", "demo_environment: (none)", "Add the demo tenant URL or name and confirm it is loaded with this prospect's scenarios.")
    return {
        "company": company, "industry": str(pick(rec, "industry") or ""), "deal_size": str(pick(rec, "deal_size", "amount", "acv") or ""),
        "account_executive": str(pick(rec, "account_executive", "ae") or ""), "demo_date": str(pick(rec, "demo_date") or ""),
        "duration_minutes": duration, "agenda_template_minutes": base,
        "agenda": [{"step": s, "minutes": m, "focus": t} for s, m, t in zip(STEPS, mins, STEP_TEXT)],
        "attendees": att, "use_cases_to_show": shown, "deferred_use_cases": deferred,
        "competitors": comps, "differentiators": diffs, "objections": objs,
        "tech_stack": strs(pick(rec, "tech_stack", "technology")), "integrations_needed": strs(pick(rec, "integrations_needed", "integrations")),
        "demo_environment": str(env or ""), "success_criteria": str(success or ""), "findings": F,
    }


def md(p):
    o = [f"# Demo Plan: {p['company']}", ""]
    meta = [f"{k}: {v}" for k, v in (("Industry", p["industry"]), ("Deal size", p["deal_size"]), ("AE", p["account_executive"]), ("Date", p["demo_date"])) if v]
    o.append(" | ".join(meta + [f"Duration: {p['duration_minutes']} min (agenda template: {p['agenda_template_minutes']} min)"]))
    if p["attendees"]:
        o += ["", "## Attendees", "| Name | Role | Top priority |", "|---|---|---|"]
        o += [f"| {a['name']} | {a['role'] or 'MISSING'} | {a['priority'] or 'MISSING'} |" for a in p["attendees"]]
    o += ["", "## Agenda"] + [f"- **{s['step']}** ({s['minutes']} min): {s['focus']}" for s in p["agenda"]]
    o += ["", "## Use cases to show"]
    for i, u in enumerate(p["use_cases_to_show"], 1):
        o.append(f"{i}. **{u['use_case']}** [{u['priority'] or 'unranked'}] - pain: {u['pain_point'] or 'MISSING'}")
    if p["deferred_use_cases"]:
        o += ["", "Deferred (no time): " + "; ".join(u["use_case"] for u in p["deferred_use_cases"])]
    if p["competitors"]:
        o += ["", "## Competitive", "- Competitors: " + ", ".join(p["competitors"])]
        o += [f"- Differentiator: {d}" for d in p["differentiators"]]
    if p["objections"]:
        o += ["", "## Objections", "| Objection | Response |", "|---|---|"]
        o += [f"| {x['objection']} | {x['response'] or 'MISSING'} |" for x in p["objections"]]
    o += ["", "## Environment and success", f"- Demo environment: {p['demo_environment'] or 'MISSING'}"]
    if p["tech_stack"]:
        o.append("- Prospect stack: " + ", ".join(p["tech_stack"]))
    if p["integrations_needed"]:
        o.append("- Integrations to show: " + ", ".join(p["integrations_needed"]))
    o.append(f"- Success criteria: {p['success_criteria'] or 'MISSING'}")
    return "\n".join(o)


def main():
    ap = argparse.ArgumentParser(description="Generate a demo plan from prospect discovery data.")
    ap.add_argument("input", nargs="?", help="prospect .json or .csv")
    ap.add_argument("--data", "--input", dest="opt", help="same as the positional input")
    ap.add_argument("--duration", type=int, default=60, help="demo minutes; nearest of 30/45/60/90 template is used (default 60)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    path = a.input or a.opt
    if not path:
        print("BLOCKED: no input file given (positional path or --data)", file=sys.stderr)
        return 2
    if a.duration <= 0:
        print("BLOCKED: --duration must be a positive number of minutes", file=sys.stderr)
        return 2
    try:
        recs = load_records(path, ("prospects",))
        plans = [plan(r, i, a.duration) for i, r in enumerate(recs, 1)]
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    n = sum(len(p["findings"]) for p in plans)
    verdict = "PASS" if n == 0 else f"FIX {n} issue(s)"
    if a.json or a.format == "json":
        print(json.dumps({"verdict": verdict, "plans_read": len(recs), "plans": plans}, indent=2))
    else:
        print(f"DEMO PLAN: {verdict} ({len(plans)} plan(s) from {len(recs)} record(s))\n")
        for p in plans:
            print(md(p))
            if p["findings"]:
                print("\n## Findings")
                for f in p["findings"]:
                    print(f"- {f['rule']}: \"{f['input']}\"\n  Fix: {f['fix']}")
            print()
        print(verdict)
    return 0 if n == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
