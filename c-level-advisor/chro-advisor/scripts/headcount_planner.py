#!/usr/bin/env python3
"""Headcount planner: fully-loaded cost per hire, quarterly spend, budget and ARR/employee check.

Fully loaded = base + base*benefits_pct + equity_annual + overhead_annual. Every cost input must
come from the file; a hire missing one is reported and costed WITHOUT it (stated in the finding).
Hires are assumed to start on the first day of target_quarter (full 3 months that quarter).
Exit codes: 0 plan clean, 1 findings, 2 unusable input.
"""
import sys

from chro_io import Unusable, build_parser, emit, load_json, num, run

COST_FIELDS = ("equity_annual", "benefits_pct", "overhead_annual")
ARR_DROP = 0.10  # internal heuristic


def analyse(data):
    hires = data["planned_hires"]
    if not isinstance(hires, list):
        raise Unusable("'planned_hires' must be a list")
    hc, arr, budget = num(data.get("current_headcount")), num(data.get("current_arr")), num(data.get("hiring_budget_quarterly"))
    findings, rows = [], []
    qcost = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
    skipped = 0
    for i, h in enumerate(hires, 1):
        if not isinstance(h, dict):
            skipped += 1
            findings.append({"rule": "unreadable hire", "subject": f"#{i}", "quote": repr(h), "fix": "make it an object"})
            continue
        title, base, q = h.get("title") or f"#{i}", num(h.get("base_salary")), h.get("target_quarter")
        if base is None or base <= 0 or isinstance(q, bool) or q not in (1, 2, 3, 4):
            skipped += 1
            findings.append({"rule": "hire not costed", "subject": title,
                             "quote": f"base_salary={h.get('base_salary')!r}, target_quarter={q!r}",
                             "fix": "give base_salary > 0 and target_quarter 1-4"})
            continue
        missing = [f for f in COST_FIELDS if num(h.get(f)) is None]
        if missing:
            findings.append({"rule": "cost input missing; cost understated", "subject": title,
                             "quote": "missing " + ", ".join(missing),
                             "fix": f"add {', '.join(missing)} to this hire (0 is accepted if truly none)"})
        eq, ben, ov = (num(h.get(f)) or 0.0 for f in COST_FIELDS)
        loaded = base * (1 + ben / 100) + eq + ov
        for qq in range(q, 5):
            qcost[qq] += loaded / 4
        rev = num(h.get("expected_revenue_impact"))
        rows.append({"title": title, "department": h.get("department", ""), "quarter": f"Q{q}", "base_salary": base,
                     "fully_loaded_annual": round(loaded), "expected_revenue_impact": rev,
                     "roi": round((rev - loaded) / loaded, 2) if rev else None})
        if not str(h.get("business_case", "")).strip():
            findings.append({"rule": "no business case (SKILL.md hiring justification)", "subject": title,
                             "quote": "business_case is empty",
                             "fix": f"write what revenue or risk {title} addresses and the impact of not filling in 90 days"})
    if not rows:
        raise Unusable("no hire could be costed (each needs base_salary and target_quarter)")
    total = sum(r["fully_loaded_annual"] for r in rows)
    over = []
    if budget:
        for q, c in qcost.items():
            if c > budget:
                over.append(f"Q{q}")
                cand = [r for r in rows if int(r["quarter"][1]) <= q]
                low = min(cand, key=lambda r: r["roi"] if r["roi"] is not None else -1, default=None)
                tip = f"raise the quarterly budget to {c:,.0f}" + (
                    f", or defer {low['title']} ({low['fully_loaded_annual']:,.0f}/yr) to next year" if low else "")
                findings.append({"rule": "quarter over budget", "subject": f"Q{q}",
                                 "quote": f"planned {c:,.0f} vs budget {budget:,.0f} (over by {c - budget:,.0f})", "fix": tip})
    else:
        findings.append({"rule": "no budget to check against", "subject": "plan", "quote": "hiring_budget_quarterly missing",
                         "fix": "add hiring_budget_quarterly so over-budget quarters can be found"})
    fin = {"hires_costed": len(rows), "total_annual_cost": total,
           "quarterly_cost": {f"Q{q}": round(c) for q, c in qcost.items()}, "over_budget_quarters": over}
    if hc and hc > 0 and arr is not None:
        now, after = arr / hc, arr / (hc + len(rows))
        fin.update(arr_per_employee_now=round(now), arr_per_employee_after=round(after))
        if now and (now - after) / now > ARR_DROP:
            findings.append({"rule": f"ARR per employee falls > {int(ARR_DROP * 100)}% (internal heuristic)", "subject": "plan",
                             "quote": f"{now:,.0f} -> {after:,.0f} with +{len(rows)} hires",
                             "fix": "tie each non-revenue hire to a measurable outcome or phase part of the plan into later quarters"})
    else:
        fin["arr_per_employee"] = "not computed: current_headcount and current_arr not both given"
    actions = []
    if over:
        actions.append("resolve over-budget quarters: " + ", ".join(over))
    if any(f["rule"].startswith("cost input") for f in findings):
        actions.append("fill the missing cost inputs so the total is not understated")
    if any(f["rule"].startswith("no business case") for f in findings):
        actions.append("write a business case for every hire")
    verdict = "PASS: plan costed, within budget, every hire justified" if not findings else f"FIX {len(findings)} issues; plan cost {total:,.0f}/yr"
    return {"verdict": verdict, "read": {"hires": len(hires), "costed": len(rows), "not_costed": skipped},
            "hires": rows, "financial_impact": fin, "findings": findings, "next_actions": actions[:3]}


def text(r):
    out = [r["verdict"], f"Read {r['read']['hires']} hires, costed {r['read']['costed']}.", ""]
    for h in r["hires"]:
        out.append(f"  {h['title']:<24} {h['quarter']}  loaded {h['fully_loaded_annual']:>9,.0f}/yr")
    out.append("  Quarterly: " + ", ".join(f"{k} {v:,.0f}" for k, v in r["financial_impact"]["quarterly_cost"].items()))
    for f in r["findings"]:
        out += ["", f"- {f['subject']}: {f['rule']}", f"    input: {f['quote']}", f"    fix:   {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = build_parser("Model a hiring plan from a JSON file.", "JSON file with 'planned_hires'")
    args = p.parse_args(sys.argv[1:])
    return emit(args, (res := analyse(load_json(args, "planned_hires"))), text(res))


if __name__ == "__main__":
    run(main)
