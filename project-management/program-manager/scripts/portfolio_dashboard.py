#!/usr/bin/env python3
"""Portfolio Dashboard - RAG per program from schedule variance, budget burn and high risks.

Reads a portfolio JSON file and reports each program's RAG, budget consumed, milestones
complete and benefits realized against target. Every non-green program is a finding that
quotes its numbers and names the action.

Usage:
    python3 portfolio_dashboard.py --portfolio portfolio.json [--format text|json]
    python3 portfolio_dashboard.py --example

Schedule variance is days late (positive = behind, negative = ahead).
RAG thresholds are internal heuristics, not an industry standard:
  RED   schedule > 15 days late, budget > 110% spent, or >= 3 high risks
  AMBER schedule > 5 days late, budget > 100% spent, or >= 1 high risk

Exit codes: 0 every program GREEN, 1 at least one AMBER or RED program, 2 unusable input.
"""

import argparse
import json
import sys

RED_DAYS, RED_BUDGET, RED_RISKS = 15, 110, 3
AMBER_DAYS, AMBER_BUDGET, AMBER_RISKS = 5, 100, 1


def fail(msg: str) -> None:
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_data(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (run --example for the format)")
    return data


def num(prog: dict, key: str, where: str, required: bool = True, minimum: float = 0):
    v = prog.get(key)
    if v is None:
        if required:
            fail(f"{where}: missing '{key}'")
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < minimum:
        fail(f"{where}: '{key}' must be a number >= {minimum:g}, got {v!r}")
    return v


def classify_rag(days_late: float, budget_pct: float, risks_high: int):
    """Return (RAG, [reasons])."""
    red, amber = [], []
    if days_late > RED_DAYS:
        red.append(f"schedule {days_late:g}d late (> {RED_DAYS})")
    elif days_late > AMBER_DAYS:
        amber.append(f"schedule {days_late:g}d late (> {AMBER_DAYS})")
    if budget_pct > RED_BUDGET:
        red.append(f"budget {budget_pct:.0f}% spent (> {RED_BUDGET}%)")
    elif budget_pct > AMBER_BUDGET:
        amber.append(f"budget {budget_pct:.0f}% spent (> {AMBER_BUDGET}%)")
    if risks_high >= RED_RISKS:
        red.append(f"{risks_high:g} high risks (>= {RED_RISKS})")
    elif risks_high >= AMBER_RISKS:
        amber.append(f"{risks_high:g} high risk(s) (>= {AMBER_RISKS})")
    return ("RED", red + amber) if red else ("AMBER", amber) if amber else ("GREEN", [])


def analyze_portfolio(data: dict) -> dict:
    programs = data.get("programs")
    if not isinstance(programs, list) or not programs:
        fail("'programs' must be a non-empty list (run --example for the format)")
    results, findings = [], []
    tb = ts = tm = cm = 0
    counts = {"GREEN": 0, "AMBER": 0, "RED": 0}
    for i, prog in enumerate(programs):
        if not isinstance(prog, dict) or not prog.get("name"):
            fail(f"programs[{i}]: must be an object with a 'name'")
        name = prog["name"]
        where = f"programs[{i}] ({name})"
        budget = num(prog, "budget", where)
        if budget <= 0:
            fail(f"{where}: 'budget' must be above 0")
        spent = num(prog, "spent", where)
        days_late = num(prog, "schedule_variance_days", where, minimum=-10**6)
        risks = num(prog, "high_risks", where)
        target = num(prog, "benefits_target", where, required=False)
        realized = num(prog, "benefits_realized", where, required=False)
        budget_pct = round(spent / budget * 100, 1)
        rag, reasons = classify_rag(days_late, budget_pct, risks)
        counts[rag] += 1
        tb += budget
        ts += spent
        pdet = []
        for j, pj in enumerate(prog.get("projects") or []):
            if not isinstance(pj, dict) or not pj.get("name"):
                fail(f"{where}.projects[{j}]: must be an object with a 'name'")
            m_t, m_c = pj.get("milestones_total"), pj.get("milestones_completed")
            if m_t is not None or m_c is not None:
                if not (isinstance(m_t, int) and isinstance(m_c, int) and 0 <= m_c <= m_t):
                    fail(f"{where}.projects[{j}] ({pj['name']}): milestones_completed {m_c!r} must be an integer between 0 and milestones_total {m_t!r}")
                tm += m_t
                cm += m_c
            pdet.append({"name": pj["name"], "status": pj.get("status") or "(not given)",
                         "completion_pct": round(m_c / m_t * 100) if m_t else None,
                         "next_milestone": pj.get("next_milestone"), "next_milestone_date": pj.get("next_milestone_date")})
        results.append({
            "name": name, "rag_status": rag, "reasons": reasons, "phase": prog.get("phase") or "(not given)",
            "schedule_variance_days": days_late, "budget": budget, "spent": spent, "budget_pct": budget_pct,
            "high_risks": risks, "benefits_target": target, "benefits_realized": realized,
            "benefits_pct": round(realized / target * 100, 1) if target and realized is not None else None,
            "projects": pdet})
        if rag != "GREEN":
            quote = f"{name}: schedule_variance_days={days_late:g}, spent/budget={spent:,.0f}/{budget:,.0f} ({budget_pct}%), high_risks={risks:g}"
            fixes = []
            if any("schedule" in r for r in reasons):
                fixes.append("re-baseline the end date with the owner and list which milestone absorbs the slip")
            if any("budget" in r for r in reasons):
                fixes.append(f"request a cost-to-complete forecast (budget left: {budget - spent:,.0f}" + (", already overspent" if spent > budget else "") + ")")
            if any("risk" in r for r in reasons):
                fixes.append(f"put each of the {risks:g} high risk(s) on the steering agenda with an owner and a mitigation date")
            findings.append({
                "severity": 0 if rag == "RED" else 1, "rule": f"{rag.lower()}-program", "quote": quote,
                "message": f"'{name}' is {rag}: " + "; ".join(reasons) + " (internal heuristic thresholds).",
                "fix": f"For '{name}': " + "; ".join(fixes) + ("; escalate to the steering committee." if rag == "RED" else ".")})
    findings.sort(key=lambda f: f["severity"])
    for f in findings:
        del f["severity"]
    return {
        "portfolio": data.get("name") or "(not named)",
        "as_of": data.get("as_of") or "not given",
        "read": {"programs": len(programs), "projects": sum(len(p["projects"]) for p in results), "milestones_counted": tm},
        "rag_distribution": counts,
        "budget": {"total": tb, "spent": ts, "pct": round(ts / tb * 100, 1)},
        "milestones": {"total": tm, "completed": cm, "pct": round(cm / tm * 100, 1) if tm else None},
        "programs": results, "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
        "verdict": "PASS" if not findings else f"FIX {len(findings)} program(s) not GREEN",
    }


def print_report(r: dict) -> None:
    rd, b, m = r["read"], r["budget"], r["milestones"]
    print(f"Portfolio Dashboard: {r['portfolio']} (as of {r['as_of']})")
    print(f"Read {rd['programs']} programs, {rd['projects']} projects, {rd['milestones_counted']} milestones.")
    g = r["rag_distribution"]
    print(f"RAG: GREEN {g['GREEN']} | AMBER {g['AMBER']} | RED {g['RED']}")
    print(f"Budget: {b['spent']:,.0f} / {b['total']:,.0f} ({b['pct']:.1f}%)")
    print("Milestones: " + (f"{m['completed']}/{m['total']} ({m['pct']:.1f}%)" if m["total"] else "none reported"))
    for p in r["programs"]:
        print(f"\n  [{p['rag_status']}] {p['name']}  (phase: {p['phase']})")
        print(f"       Schedule {p['schedule_variance_days']:+g}d | Budget {p['budget_pct']:.0f}% | High risks {p['high_risks']:g}")
        if p["benefits_pct"] is not None:
            print(f"       Benefits {p['benefits_realized']:,.0f} / {p['benefits_target']:,.0f} ({p['benefits_pct']:.0f}%)")
        else:
            print("       Benefits: target or realized not given")
        for pj in p["projects"]:
            pct = f"{pj['completion_pct']}%" if pj["completion_pct"] is not None else "n/a"
            print(f"         - {pj['name']}: {pj['status']} ({pct}) next: {pj['next_milestone'] or 'not given'}")
    if r["findings"]:
        print("\nFindings:")
        for i, f in enumerate(r["findings"], 1):
            print(f"  {i}. [{f['rule']}] {f['message']}\n     Input: {f['quote']}\n     Fix: {f['fix']}")
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


EXAMPLE = {
    "name": "Digital Transformation Portfolio", "as_of": "2026-03-25",
    "programs": [{
        "name": "Customer Platform Modernization", "phase": "Execution", "budget": 2000000, "spent": 1000000,
        "schedule_variance_days": -3, "high_risks": 0, "benefits_target": 5000000, "benefits_realized": 1200000,
        "projects": [
            {"name": "API Migration", "status": "Complete", "milestones_total": 4, "milestones_completed": 4},
            {"name": "Frontend Rebuild", "status": "In Progress", "milestones_total": 5, "milestones_completed": 3,
             "next_milestone": "Beta Release", "next_milestone_date": "2026-04-15"}]}],
}


def main():
    p = argparse.ArgumentParser(description="RAG per program, budget burn and benefits. Exit 0 all green, 1 findings, 2 bad input.")
    p.add_argument("--portfolio", help="Path to portfolio JSON file")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    p.add_argument("--example", action="store_true", help="Print an input template and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return
    if not a.portfolio:
        p.error("--portfolio is required (use --example to see the expected format)")
    result = analyze_portfolio(load_data(a.portfolio))
    if a.json or a.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
