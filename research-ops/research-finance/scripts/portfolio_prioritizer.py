#!/usr/bin/env python3
"""
portfolio_prioritizer.py — Rank a research portfolio by expected decision value
per unit of spend.

Applies value-of-information logic: a study is worth funding to the extent that
it changes a decision, and a decision is worth informing to the extent that
getting it wrong is expensive. Studies that inform decisions already made, or
that cost more than the decision is worth, are surfaced explicitly rather than
being ranked low and quietly funded anyway.

Stdlib only. Deterministic. Text (default) or JSON output.
Exit codes: 0 clean, 1 findings (fail or warn), 2 unusable input.
The reversibility multipliers are internal heuristics, not published figures.

Usage:
    python3 portfolio_prioritizer.py portfolio.json
    python3 portfolio_prioritizer.py --input portfolio.json
    python3 portfolio_prioritizer.py --input portfolio.json --format json
    python3 portfolio_prioritizer.py --input portfolio.json --budget 400000

Input schema (see assets/sample_portfolio.json for a complete example):
{
  "portfolio": str, "currency": str, "available_budget": float,
  "studies": [{"id", "name", "cost",
               "decision_value",                 # cost of deciding wrong
               "probability_changes_decision",   # 0.0-1.0
               "decision_reversibility": "sprint"|"quarter"|"costly"
                                         |"one_way_door",
               "months_to_answer", "decision_deadline_months",
               "decision_already_made": bool}]
}
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

# A reversible decision can be corrected cheaply, so information about it is
# worth less regardless of the headline decision value.
REVERSIBILITY_MULTIPLIER = {
    "sprint": 0.15,
    "quarter": 0.45,
    "costly": 0.85,
    "one_way_door": 1.0,
}

# Concentration above this share of the portfolio in one study is a risk.
CONCENTRATION_WARN = 0.40


def score_study(study: Any) -> dict[str, Any]:
    """Compute expected decision value and value per unit cost for one study."""
    if not isinstance(study, dict):
        raise ValueError("every study must be an object")
    study_id = str(study.get("id", "?"))
    for key in ("cost", "decision_value", "probability_changes_decision",
                "decision_reversibility", "months_to_answer"):
        if key not in study:
            raise ValueError(f"study {study_id}: missing '{key}'")
    cost = _num(study["cost"], f"study {study_id} cost")
    if cost <= 0:
        raise ValueError(f"study {study_id}: cost must be a positive number")

    decision_value = _num(study["decision_value"], f"study {study_id} decision_value")
    if decision_value < 0:
        raise ValueError(f"study {study_id}: decision_value cannot be negative")

    p_change = _num(study["probability_changes_decision"],
                    f"study {study_id} probability_changes_decision")
    if not 0 <= p_change <= 1:
        raise ValueError(
            f"study {study_id}: probability_changes_decision must be in [0, 1]")

    reversibility = str(study["decision_reversibility"]).lower()
    if reversibility not in REVERSIBILITY_MULTIPLIER:
        raise ValueError(
            f"study {study_id}: decision_reversibility '{reversibility}'; expected "
            f"one of {sorted(REVERSIBILITY_MULTIPLIER)}")

    # Expected value of the information: the decision value at stake, weighted
    # by the chance the study actually changes the choice, discounted by how
    # cheaply a wrong choice could be undone anyway (multipliers are heuristics).
    expected_value = (decision_value * p_change
                      * REVERSIBILITY_MULTIPLIER[reversibility])

    # A study that lands after the decision has to be made buys nothing.
    months = _num(study["months_to_answer"], f"study {study_id} months_to_answer")
    deadline = study.get("decision_deadline_months")
    deadline_n = (_num(deadline, f"study {study_id} decision_deadline_months")
                  if deadline is not None else None)
    too_late = deadline_n is not None and months > deadline_n
    if too_late:
        expected_value = 0.0

    already_made = bool(study.get("decision_already_made"))
    if already_made:
        expected_value = 0.0

    return {
        "id": study_id,
        "name": study.get("name", ""),
        "cost": round(cost, 2),
        "decision_value": round(decision_value, 2),
        "probability_changes_decision": p_change,
        "reversibility": reversibility,
        "months_to_answer": months,
        "decision_deadline_months": deadline_n,
        "expected_decision_value": round(expected_value, 2),
        "value_per_unit_cost": round(expected_value / cost, 2),
        "net_value": round(expected_value - cost, 2),
        "arrives_too_late": too_late,
        "decision_already_made": already_made,
        "fundable": expected_value > cost and not too_late and not already_made,
    }


def allocate(scored: list[dict[str, Any]], budget: float) -> dict[str, Any]:
    """Greedily fund studies by value per unit cost within the available budget."""
    ranked = sorted(scored, key=lambda s: -s["value_per_unit_cost"])
    funded: list[str] = []
    deferred: list[str] = []
    spent = 0.0
    captured = 0.0
    for study in ranked:
        if not study["fundable"]:
            deferred.append(study["id"])
            continue
        if spent + study["cost"] <= budget:
            funded.append(study["id"])
            spent += study["cost"]
            captured += study["expected_decision_value"]
        else:
            deferred.append(study["id"])
    return {
        "funded": funded,
        "deferred": deferred,
        "budget_used": round(spent, 2),
        "budget_remaining": round(budget - spent, 2),
        "expected_value_captured": round(captured, 2),
    }


def review(scored: list[dict[str, Any]], allocation: dict[str, Any],
           budget: float) -> list[dict[str, str]]:
    """Flag portfolio-level problems that ranking alone does not surface.

    Reversibility multipliers and the concentration limit are internal
    heuristics, not published benchmarks.
    """
    findings: list[dict[str, str]] = []
    by_id = {s["id"]: s for s in scored}

    for s in scored:
        if s["decision_already_made"]:
            findings.append({"severity": "fail", "message":
                             f"{s['id']} '{s['name']}' (cost {s['cost']:,.0f}) informs "
                             "a decision already made",
                             "fix": f"cut {s['id']} from the portfolio or re-label it "
                             "as documentation"})
    for s in scored:
        if s["arrives_too_late"]:
            findings.append({"severity": "fail", "message":
                             f"{s['id']} answers in {s['months_to_answer']:g} months, "
                             f"after the {s['decision_deadline_months']:g}-month "
                             "decision deadline",
                             "fix": f"compress {s['id']} to under "
                             f"{s['decision_deadline_months']:g} months (cheaper "
                             "method) or accept the decision goes unevidenced"})
    for s in scored:
        if (s["expected_decision_value"] < s["cost"] and not s["decision_already_made"]
                and not s["arrives_too_late"]):
            findings.append({"severity": "fail", "message":
                             f"{s['id']} costs {s['cost']:,.0f} but its expected "
                             f"decision value is {s['expected_decision_value']:,.0f}",
                             "fix": f"cut {s['id']}, or find a method costing under "
                             f"{s['expected_decision_value']:,.0f}"})
    for s in scored:
        if s["reversibility"] == "sprint":
            findings.append({"severity": "warn", "message":
                             f"{s['id']} informs a sprint-reversible decision "
                             f"(cost {s['cost']:,.0f})",
                             "fix": f"ship {s['id']} as an experiment instead; it is "
                             "faster and yields better evidence"})
    for s in scored:
        if s["decision_deadline_months"] is None and not s["decision_already_made"]:
            findings.append({"severity": "warn", "message":
                             f"{s['id']} has no decision_deadline_months; lateness "
                             "was not checked",
                             "fix": f"add decision_deadline_months to {s['id']}"})

    total_cost = sum(s["cost"] for s in scored)
    if total_cost > budget:
        findings.append({"severity": "warn", "message":
                         f"portfolio asks {total_cost:,.0f} against a budget of "
                         f"{budget:,.0f}; {allocation['budget_used'] / budget:.0%} of "
                         "budget is allocated to the highest-value subset",
                         "fix": "drop the deferred studies or raise the budget by "
                         f"{total_cost - budget:,.0f}"})

    funded_studies = [by_id[i] for i in allocation["funded"]]
    if len(funded_studies) > 1 and allocation["budget_used"] > 0:
        top = max(funded_studies, key=lambda s: s["cost"])
        share = top["cost"] / allocation["budget_used"]
        if share > CONCENTRATION_WARN:
            findings.append({"severity": "warn", "message":
                             f"{top['id']} consumes {share:.0%} of allocated spend "
                             f"(limit {CONCENTRATION_WARN:.0%}, internal heuristic)",
                             "fix": f"stage {top['id']} with a go/no-go gate so one "
                             "delay does not stall all evidence delivery"})

    for sid in allocation["deferred"]:
        s = by_id[sid]
        if s["fundable"]:
            findings.append({"severity": "warn", "message":
                             f"{sid} is value-positive (expected value "
                             f"{s['expected_decision_value']:,.0f} vs cost "
                             f"{s['cost']:,.0f}) but left unfunded",
                             "fix": f"use {sid} as the case for a budget increase of "
                             f"at least {s['cost']:,.0f}"})

    return findings


def analyse(payload: dict[str, Any], budget_override: float | None = None) -> dict[str, Any]:
    """Score every study, allocate the budget, and review the portfolio."""
    studies = payload.get("studies")
    if not isinstance(studies, list) or not studies:
        raise ValueError("payload must contain a non-empty 'studies' list")
    budget = _num(budget_override if budget_override is not None
                  else payload.get("available_budget", 0), "available_budget")
    if budget <= 0:
        raise ValueError("available_budget must be positive (or pass --budget)")

    scored = [score_study(s) for s in studies]
    ids = [s["id"] for s in scored]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise ValueError(f"duplicate study ids: {dupes}")
    allocation = allocate(scored, budget)
    findings = review(scored, allocation, budget)

    return {
        "portfolio": payload.get("portfolio", ""),
        "currency": payload.get("currency", ""),
        "available_budget": round(budget, 2),
        "study_count": len(scored),
        "studies": sorted(scored, key=lambda s: -s["value_per_unit_cost"]),
        "allocation": allocation,
        "findings": findings,
    }


def render_text(r: dict[str, Any]) -> str:
    """Render the portfolio ranking as human-readable text."""
    cur = r["currency"]
    a = r["allocation"]
    lines = [f"Research portfolio — {r['portfolio']}",
             f"Budget: {r['available_budget']:,.0f} {cur} | "
             f"Read {r['study_count']} studies.", "",
             f"  {'ID':5} {'COST':>10} {'EDV':>12} {'EDV/COST':>9} "
             f"{'NET':>12} {'FUND':>5}  NAME"]
    for s in r["studies"]:
        fund = "yes" if s["id"] in a["funded"] else "no"
        lines.append(f"  {s['id']:5} {s['cost']:10,.0f} "
                     f"{s['expected_decision_value']:12,.0f} "
                     f"{s['value_per_unit_cost']:9.2f} {s['net_value']:12,.0f} "
                     f"{fund:>5}  {s['name']}")
    lines.append("")
    lines.append(f"Funded: {', '.join(a['funded']) or 'none'}")
    lines.append(f"Deferred: {', '.join(a['deferred']) or 'none'}")
    lines.append(f"Budget used {a['budget_used']:,.0f} of {r['available_budget']:,.0f} "
                 f"{cur} | expected value captured {a['expected_value_captured']:,.0f} {cur}")
    lines.append("")
    lines.extend(render_findings(r["findings"]))
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Rank a research portfolio by expected decision value per unit cost.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT",
                        help="Path to the JSON portfolio (or use --input)")
    parser.add_argument("--input", dest="input_opt", help="Path to the JSON portfolio")
    parser.add_argument("--budget", type=float,
                        help="Override the available_budget in the payload")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format; text is the default")
    parser.add_argument("--json", action="store_true",
                        help="Alias for --format json")
    parser.add_argument("--output", help="Write output to this file instead of stdout")
    args = parser.parse_args()
    args.input = args.input_opt or args.input_pos
    if not args.input:
        parser.error("an input file is required (positional or --input)")
    if args.json:
        args.format = "json"
    return args


def _load(path: str) -> Any:
    """Read the JSON input; exit 2 with a one-line message when unusable."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"error: cannot read input '{path}': {exc}", file=sys.stderr)
        raise SystemExit(2)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        print(f"error: input is not valid JSON: {exc}", file=sys.stderr)
        raise SystemExit(2)
    if not isinstance(data, dict):
        print("error: input must be a JSON object", file=sys.stderr)
        raise SystemExit(2)
    return data


def _verdict(findings: list[dict[str, str]]) -> tuple[str, int]:
    """One verdict line and the matching exit code (1 when any fail/warn)."""
    act = [f for f in findings if f["severity"] in ("fail", "warn")]
    if not act:
        return "PASS", 0
    return f"FIX {len(act)} issue{'s' if len(act) != 1 else ''}", 1

def render_findings(findings: list[dict[str, str]]) -> list[str]:
    """Render findings with their fixes, a verdict and at most three next actions."""
    order = {"fail": 0, "warn": 1, "info": 2}
    ranked = sorted(findings, key=lambda x: order.get(x["severity"], 9))
    verdict, _ = _verdict(findings)
    out = [f"Findings: {sum(1 for f in findings if f['severity'] == 'fail')} fail, "
           f"{sum(1 for f in findings if f['severity'] == 'warn')} warn"]
    for f in ranked:
        out.append(f"  [{f['severity'].upper():4}] {f['message']}")
        if f.get("fix"):
            out.append(f"         fix: {f['fix']}")
    actions = [f["fix"] for f in ranked if f["severity"] in ("fail", "warn") and f.get("fix")][:3]
    if actions:
        out.append("")
        out.append("Next actions:")
        out.extend(f"  {i}. {a}" for i, a in enumerate(actions, 1))
    out.append("")
    out.append(verdict)
    return out

def _num(value: Any, label: str) -> float:
    """Parse a finite number or raise ValueError naming the field and value."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{label} must be a number, got {value!r}")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number, got {value!r}") from None
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a finite number, got {value!r}")
    return number


def main() -> int:
    """CLI entry point."""
    args = parse_args()
    payload = _load(args.input)
    try:
        report = analyse(payload, args.budget)
        findings = report["findings"]
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError) as exc:
        print(f"error: invalid portfolio: {exc}", file=sys.stderr)
        return 2
    verdict, code = _verdict(findings)
    if args.format == "json":
        out = json.dumps({**report, "findings": findings, "verdict": verdict}, indent=2)
    else:
        out = render_text(report)
    try:
        if args.output:
            Path(args.output).write_text(out, encoding="utf-8")
            print(f"wrote {args.output}", file=sys.stderr)
        else:
            print(out)
    except OSError as exc:
        print(f"error: cannot write --output '{args.output}': {exc}", file=sys.stderr)
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
