#!/usr/bin/env python3
"""Campaign Budget Allocator - split a total budget across campaigns, respecting min/max.

Reads a JSON list of campaigns (or {"campaigns": [...], "budget": N}). Scoring weights are
internal heuristics. Projections assume linear scaling of the campaign's own historical ROAS
and CPL, which real channels do not keep (diminishing returns).

Usage:
    python campaign_budget_allocator.py campaigns.json --budget 100000
    python campaign_budget_allocator.py campaigns.json --strategy performance --format json
    python campaign_budget_allocator.py --demo            # labelled DEMO DATA

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

PRIORITY_WEIGHTS = {"critical": 4, "high": 3, "medium": 2, "low": 1}
OBJECTIVE_WEIGHTS = {"revenue": 3, "pipeline": 2.5, "leads": 2, "awareness": 1.5, "retention": 1.5}
ROAS_OBJECTIVES = {"revenue", "pipeline", "leads"}  # objectives where ROAS < 1 is a loss
CONCENTRATION_LIMIT = 0.5  # heuristic, applied only with 3+ campaigns


class Unusable(Exception):
    pass


def num(c, field, label, minimum=0):
    v = c.get(field)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < minimum:
        raise Unusable(f"campaign '{label}': '{field}' must be a number >= {minimum}, got {json.dumps(v)}")
    return v


def parse(data, budget_arg, strategy):
    camps = data if isinstance(data, list) else (data.get("campaigns") if isinstance(data, dict) else None)
    if not isinstance(camps, list) or not camps:
        raise Unusable('expected a non-empty JSON list of campaigns (or {"campaigns": [...], "budget": N})')
    budget = budget_arg if budget_arg is not None else (data.get("budget") if isinstance(data, dict) else None)
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or budget <= 0:
        raise Unusable("a total budget > 0 is required: pass --budget N or set \"budget\" in the file")
    for i, c in enumerate(camps, 1):
        if not isinstance(c, dict) or not str(c.get("name", "")).strip():
            raise Unusable(f"campaign #{i} needs a non-empty 'name'")
        n = c["name"]
        if c.get("priority") not in PRIORITY_WEIGHTS:
            raise Unusable(f"campaign '{n}': 'priority' must be one of {sorted(PRIORITY_WEIGHTS)}, got {json.dumps(c.get('priority'))}")
        if c.get("objective") not in OBJECTIVE_WEIGHTS:
            raise Unusable(f"campaign '{n}': 'objective' must be one of {sorted(OBJECTIVE_WEIGHTS)}, got {json.dumps(c.get('objective'))}")
        num(c, "historical_roas", n)
        if strategy != "performance":
            num(c, "strategic_importance", n)
        if c.get("historical_cpl") is not None:
            num(c, "historical_cpl", n, 0.01)
        for f in ("min_budget", "max_budget"):
            if c.get(f) is not None:
                num(c, f, n)
        if c.get("max_budget") is not None and c.get("min_budget", 0) > c["max_budget"]:
            raise Unusable(f"campaign '{n}': min_budget exceeds max_budget")
    if sum(c.get("min_budget", 0) for c in camps) > budget:
        raise Unusable(f"sum of min_budget ({sum(c.get('min_budget', 0) for c in camps):,.0f}) exceeds the total budget ({budget:,.0f})")
    return camps, float(budget)


def score(c, strategy):
    pr, ob = PRIORITY_WEIGHTS[c["priority"]], OBJECTIVE_WEIGHTS[c["objective"]]
    perf = min(5, c["historical_roas"])
    imp = c.get("strategic_importance", 0)
    if strategy == "performance":
        return perf * 3 + pr + ob
    if strategy == "strategic":
        return imp * 2 + pr * 2 + ob
    return pr * 2 + perf * 1.5 + ob + imp * 0.5


def allocate(camps, budget, strategy):
    scores = [max(score(c, strategy), 0.0001) for c in camps]
    alloc = [None] * len(camps)
    free = set(range(len(camps)))
    remaining = budget
    while free:
        tot = sum(scores[i] for i in free)
        share = {i: remaining * scores[i] / tot for i in free}
        clamped = False
        for i in list(free):
            lo, hi = camps[i].get("min_budget", 0), camps[i].get("max_budget")
            if share[i] < lo:
                alloc[i], clamped = lo, True
            elif hi is not None and share[i] > hi:
                alloc[i], clamped = hi, True
            if alloc[i] is not None:
                free.discard(i)
                remaining -= alloc[i]
        if not clamped:
            for i in free:
                alloc[i] = share[i]
            break
    alloc = [round(a, 2) for a in alloc]
    unalloc = round(budget - sum(alloc), 2)
    if unalloc and abs(unalloc) < 1:  # rounding residue goes to the largest campaign
        j = alloc.index(max(alloc))
        alloc[j] = round(alloc[j] + unalloc, 2)
        unalloc = 0.0
    rows = []
    for c, s, a in zip(camps, scores, alloc):
        row = {"campaign": c["name"], "objective": c["objective"], "priority": c["priority"],
               "historical_roas": c["historical_roas"], "score": round(s, 2), "allocated_budget": a,
               "budget_share_pct": round(a / budget * 100, 1),
               "projected_revenue": round(a * c["historical_roas"], 2),
               "projected_leads": int(a / c["historical_cpl"]) if c.get("historical_cpl") else None}
        rows.append(row)
    rows.sort(key=lambda r: r["allocated_budget"], reverse=True)
    findings = []
    byname = {c["name"]: c for c in camps}
    best = max(camps, key=lambda c: c["historical_roas"])
    for r in rows:
        c = byname[r["campaign"]]
        quote = f"{c['name']}: objective={c['objective']}, historical_roas={c['historical_roas']}, allocated ${r['allocated_budget']:,.0f}"
        if c["objective"] in ROAS_OBJECTIVES and c["historical_roas"] < 1 and r["allocated_budget"] > c.get("min_budget", 0):
            floor = c.get("min_budget", 0)
            findings.append({"severity": "high", "rule": "loss-making-spend", "campaign": c["name"], "quote": quote,
                             "fix": f"Returns ${c['historical_roas']:.2f} per $1. Set max_budget to {floor:,.0f} and move "
                                    f"${r['allocated_budget'] - floor:,.0f} to {best['name']} (ROAS {best['historical_roas']}), "
                                    f"or fix the campaign before funding it."})
        if len(camps) >= 3 and r["allocated_budget"] > CONCENTRATION_LIMIT * budget:
            findings.append({"severity": "medium", "rule": "concentration", "campaign": c["name"], "quote": quote,
                             "fix": f"{r['budget_share_pct']}% of budget in one campaign (heuristic limit {int(CONCENTRATION_LIMIT*100)}%). "
                                    f"Set max_budget to {CONCENTRATION_LIMIT*budget:,.0f}."})
    if unalloc > 0:
        findings.append({"severity": "medium", "rule": "unallocated", "campaign": "(all)",
                         "quote": f"total budget {budget:,.0f}, allocated {budget-unalloc:,.0f}",
                         "fix": f"${unalloc:,.0f} is unspendable because every campaign hit its max_budget. Raise a max_budget or add a campaign."})
    tot_rev = sum(r["projected_revenue"] for r in rows)
    lead_rows = [r for r in rows if r["projected_leads"] is not None]
    return {
        "strategy": strategy, "total_budget": budget, "allocated": round(budget - unalloc, 2), "unallocated": unalloc,
        "projected_revenue": round(tot_rev, 2), "projected_roas": round(tot_rev / budget, 2),
        "projected_leads": sum(r["projected_leads"] for r in lead_rows) if lead_rows else None,
        "leads_projected_for": f"{len(lead_rows)} of {len(rows)} campaigns (those with historical_cpl)",
        "projection_note": "linear extrapolation of each campaign's own history; assumes no diminishing returns",
        "weights_note": "priority/objective/importance weights are internal heuristics, not benchmarks",
        "allocations": rows, "findings": findings,
    }


def table(res):
    L = ["| Campaign | Budget | Share | ROAS | Proj. revenue | Proj. leads |", "|---|---:|---:|---:|---:|---:|"]
    for a in res["allocations"]:
        leads = "n/a" if a["projected_leads"] is None else f"{a['projected_leads']:,}"
        L.append(f"| {a['campaign']} | ${a['allocated_budget']:,.0f} | {a['budget_share_pct']}% | {a['historical_roas']}x | ${a['projected_revenue']:,.0f} | {leads} |")
    return "\n".join(L)


def render(res, demo):
    n = len(res["findings"])
    L = []
    if demo:
        L.append("DEMO DATA - not your campaigns")
    L.append(f"Read {len(res['allocations'])} campaigns; strategy={res['strategy']}; budget ${res['total_budget']:,.0f}, allocated ${res['allocated']:,.0f}.")
    L.append(f"Projected revenue ${res['projected_revenue']:,.0f} (ROAS {res['projected_roas']}x); "
             f"leads {res['projected_leads'] if res['projected_leads'] is not None else 'n/a'} from {res['leads_projected_for']}.")
    L.append("")
    L.append(table(res))
    L.append("")
    for f in res["findings"]:
        L.append(f"[{f['severity'].upper()}] {f['rule']}: {f['campaign']}")
        L.append(f"  input: {f['quote']}")
        L.append(f"  fix:   {f['fix']}")
    if res["findings"]:
        L.append("")
        L.append("Next actions:")
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"  {i}. {a}")
    L.append("")
    L.append(f"({res['projection_note']}; {res['weights_note']})")
    L.append("PASS: no findings" if not n else f"FIX {n} issue{'s' if n != 1 else ''}")
    return "\n".join(L)


def demo_data():
    return {"budget": 100000, "campaigns": [
        {"name": "Paid Search - Brand", "priority": "critical", "objective": "revenue", "historical_roas": 4.2, "historical_cpl": 45, "strategic_importance": 8},
        {"name": "LinkedIn ABM", "priority": "high", "objective": "pipeline", "historical_roas": 2.8, "historical_cpl": 120, "strategic_importance": 9},
        {"name": "Email Nurture", "priority": "medium", "objective": "revenue", "historical_roas": 8.5, "historical_cpl": 12, "strategic_importance": 6},
        {"name": "Display Retargeting", "priority": "medium", "objective": "leads", "historical_roas": 0.7, "historical_cpl": 85, "strategic_importance": 4},
    ]}


def main():
    p = argparse.ArgumentParser(description="Allocate a marketing budget across campaigns (JSON input)")
    p.add_argument("input", nargs="?", help="JSON file with campaigns")
    p.add_argument("--budget", type=float, help="total budget (overrides the file's \"budget\")")
    p.add_argument("--strategy", choices=["balanced", "performance", "strategic"], default="balanced")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    a = p.parse_args()
    fmt = "json" if a.json_alias else a.format
    try:
        if a.demo:
            camps, budget = parse(demo_data(), a.budget, a.strategy)
        elif a.input:
            try:
                with open(a.input, encoding="utf-8") as f:
                    data = json.load(f)
            except (OSError, UnicodeDecodeError) as e:
                raise Unusable(f"cannot read {a.input}: {e.__class__.__name__}")
            except json.JSONDecodeError as e:
                raise Unusable(f"{a.input} is not valid JSON ({e.msg} at line {e.lineno})")
            camps, budget = parse(data, a.budget, a.strategy)
        else:
            raise Unusable("no input: pass a JSON file (or --demo)")
    except Unusable as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    res = allocate(camps, budget, a.strategy)
    acts = []
    loss = [f for f in res["findings"] if f["rule"] == "loss-making-spend"]
    if loss:
        acts.append("Cap or fix loss-making campaigns: " + ", ".join(f["campaign"] for f in loss))
    if any(f["rule"] == "concentration" for f in res["findings"]):
        acts.append("Add a max_budget to the dominant campaign and re-run.")
    if res["unallocated"] > 0:
        acts.append("Raise a max_budget so the full budget can be spent.")
    res["next_actions"] = acts[:3]
    res["artifact_markdown"] = table(res)
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    if a.demo:
        res["demo"] = True
    print(json.dumps(res, indent=2) if fmt == "json" else render(res, a.demo))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
