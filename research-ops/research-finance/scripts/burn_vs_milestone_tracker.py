#!/usr/bin/env python3
"""
burn_vs_milestone_tracker.py — Track research spend against milestone
completion and forecast the cost at completion.

Applies earned-value mechanics to a research programme: milestone completion
weights give earned value, actual spend gives cost performance, and the planned
spend curve gives schedule performance. Forecasts the estimate at completion and
the overrun, and flags the specific pattern where spend is tracking to plan but
delivery is not.

Stdlib only. Deterministic. Text (default) or JSON output.
Exit codes: 0 clean, 1 findings (fail or warn), 2 unusable input.

Usage:
    python3 burn_vs_milestone_tracker.py burn.json
    python3 burn_vs_milestone_tracker.py --input burn.json
    python3 burn_vs_milestone_tracker.py --input burn.json --format json

Input schema:
{
  "programme": "...", "currency": "EUR", "budget_at_completion": 1250000,
  "as_of_period": 8,
  "milestones": [
      {"name": "Protocol approved", "weight": 0.10, "complete": 1.0,
       "planned_period": 2},
      {"name": "First site activated", "weight": 0.15, "complete": 1.0,
       "planned_period": 4}
  ],
  "periods": [
      {"period": 1, "planned_spend": 60000, "actual_spend": 72000},
      {"period": 2, "planned_spend": 80000, "actual_spend": 91000}
  ]
}

Milestone weights should sum to 1.0. `complete` is the fraction delivered, 0-1.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

# Performance indices below this are treated as materially off-plan.
INDEX_WARN = 0.90
INDEX_FAIL = 0.80
# A programme past this much of its budget with far less delivered is in trouble.
LATE_STAGE_BURN = 0.60


def _index(numerator: float, denominator: float) -> float | None:
    """Return a performance index, or None when the denominator is zero."""
    if denominator <= 0:
        return None
    return numerator / denominator


def compute(payload: dict[str, Any]) -> dict[str, Any]:
    """Compute earned value, performance indices, and the completion forecast."""
    bac = _num(payload.get("budget_at_completion", 0), "budget_at_completion")
    if bac <= 0:
        raise ValueError("budget_at_completion must be a positive number")

    milestones = payload.get("milestones")
    if not isinstance(milestones, list) or not milestones:
        raise ValueError("payload must contain a non-empty 'milestones' list")
    periods = payload.get("periods")
    if not isinstance(periods, list) or not periods:
        raise ValueError("payload must contain a non-empty 'periods' list")
    for i, m in enumerate(milestones, 1):
        if not isinstance(m, dict):
            raise ValueError(f"milestone {i} must be an object")
        for key in ("weight", "complete"):
            if key not in m:
                raise ValueError(
                    f"milestone {i} ('{m.get('name', '?')}') is missing '{key}'")
    for i, p in enumerate(periods, 1):
        if not isinstance(p, dict):
            raise ValueError(f"period entry {i} must be an object")
        for key in ("period", "actual_spend"):
            if key not in p:
                raise ValueError(f"period entry {i} is missing '{key}'")

    weights = [_num(m["weight"], f"milestone '{m.get('name', '?')}' weight")
               for m in milestones]
    if any(w < 0 for w in weights):
        raise ValueError("milestone weights cannot be negative")
    weight_total = sum(weights)
    if weight_total <= 0:
        raise ValueError("milestone weights must sum to a positive number")

    period_nums = [int(_num(p["period"], "period")) for p in periods]
    as_of_raw = payload.get("as_of_period")
    as_of = int(_num(as_of_raw, "as_of_period")) if as_of_raw else max(period_nums)

    completed_fraction = 0.0
    milestone_rows: list[dict[str, Any]] = []
    for m, raw_weight in zip(milestones, weights):
        weight = raw_weight / weight_total
        complete = _num(m["complete"], f"milestone '{m.get('name', '?')}' complete")
        if not 0 <= complete <= 1:
            raise ValueError(f"milestone '{m.get('name', '?')}' complete must be in [0, 1]")
        completed_fraction += weight * complete
        planned_period = m.get("planned_period")
        # A milestone due this period and not delivered is already overdue.
        overdue = (planned_period is not None
                   and int(_num(planned_period, "planned_period")) <= as_of
                   and complete < 1.0)
        milestone_rows.append({
            "name": m.get("name", ""),
            "weight": round(weight, 4),
            "complete": complete,
            "planned_period": planned_period,
            "overdue": overdue,
        })

    elapsed = [(p, n) for p, n in zip(periods, period_nums) if n <= as_of]
    if not elapsed:
        raise ValueError(f"no period entries at or before as_of_period {as_of}")
    actual_cost = sum(_num(p["actual_spend"], "actual_spend") for p, _ in elapsed)
    missing_planned = [n for p, n in elapsed if "planned_spend" not in p]
    planned_value = sum(_num(p.get("planned_spend", 0), "planned_spend") for p, _ in elapsed)
    earned_value = completed_fraction * bac

    cpi = _index(earned_value, actual_cost)
    spi = _index(earned_value, planned_value)

    # Cost-performance-based forecast: the cheapest honest projection.
    eac = bac / cpi if cpi else None
    overrun = (eac - bac) if eac is not None else None
    remaining_budget = bac - actual_cost
    remaining_work = bac - earned_value
    tcpi = _index(remaining_work, remaining_budget) if remaining_budget > 0 else None

    return {
        "programme": payload.get("programme", ""),
        "currency": payload.get("currency", ""),
        "as_of_period": as_of,
        "periods_read": len(elapsed),
        "milestones_read": len(milestones),
        "weight_total_as_given": round(weight_total, 4),
        "periods_missing_planned_spend": missing_planned,
        "budget_at_completion": round(bac, 2),
        "actual_cost": round(actual_cost, 2),
        "planned_value": round(planned_value, 2),
        "earned_value": round(earned_value, 2),
        "percent_spent": round(actual_cost / bac, 4),
        "percent_delivered": round(completed_fraction, 4),
        "cost_performance_index": round(cpi, 3) if cpi else None,
        "schedule_performance_index": round(spi, 3) if spi else None,
        "estimate_at_completion": round(eac, 2) if eac else None,
        "forecast_overrun": round(overrun, 2) if overrun is not None else None,
        "to_complete_performance_index": round(tcpi, 3) if tcpi else None,
        "milestones": milestone_rows,
    }


def review(r: dict[str, Any]) -> list[dict[str, str]]:
    """Flag the spend/delivery patterns that predict a programme in trouble.

    Index and gap thresholds are internal heuristics (common earned-value rules
    of thumb), not published benchmarks.
    """
    findings: list[dict[str, str]] = []
    cpi = r["cost_performance_index"]
    spi = r["schedule_performance_index"]
    spent, delivered = r["percent_spent"], r["percent_delivered"]
    cur = r["currency"]

    if r["periods_missing_planned_spend"]:
        findings.append({"severity": "warn", "message":
                         f"periods {r['periods_missing_planned_spend']} have no "
                         "planned_spend; schedule performance is understated or "
                         "unavailable", "fix": "add planned_spend to every period "
                         "up to as_of_period"})
    if abs(r["weight_total_as_given"] - 1.0) > 0.01:
        findings.append({"severity": "warn", "message":
                         f"milestone weights sum to {r['weight_total_as_given']:.2f}, "
                         "not 1.00; they were normalised",
                         "fix": "rescale the weights so they sum to 1.0"})

    if cpi is None:
        findings.append({"severity": "warn", "message":
                         "no earned value or no spend recorded; cost performance "
                         "cannot be assessed",
                         "fix": "record actual_spend and at least one milestone "
                         "with complete > 0"})
    elif cpi < INDEX_FAIL:
        findings.append({"severity": "fail", "message":
                         f"cost performance index {cpi:.2f} (below {INDEX_FAIL}): "
                         f"every unit of delivery costs {1 / cpi:.2f}x its budget; "
                         f"forecast overrun {r['forecast_overrun']:,.0f} {cur}",
                         "fix": f"descope or request funding now; the estimate at "
                         f"completion is {r['estimate_at_completion']:,.0f} {cur} "
                         f"against {r['budget_at_completion']:,.0f}"})
    elif cpi < INDEX_WARN:
        findings.append({"severity": "warn", "message":
                         f"cost performance index {cpi:.2f} (below {INDEX_WARN}): "
                         "drifting over budget",
                         "fix": "find the over-running cost line before the next "
                         "period closes"})

    if spi is not None and spi < INDEX_FAIL:
        findings.append({"severity": "fail", "message":
                         f"schedule performance index {spi:.2f} (below {INDEX_FAIL}): "
                         "delivery is well behind the planned curve",
                         "fix": "re-baseline the overdue milestones or add capacity "
                         "to the critical one"})
    elif spi is not None and spi < INDEX_WARN:
        findings.append({"severity": "warn", "message":
                         f"schedule performance index {spi:.2f} (below {INDEX_WARN}): "
                         "slipping",
                         "fix": "review the next two milestones' dates with their owners"})

    gap = spent - delivered
    if gap > 0.20:
        findings.append({"severity": "fail", "message":
                         f"{spent:.0%} of budget spent against {delivered:.0%} "
                         f"delivered, a {gap:.0%} gap (limit 20%, internal heuristic)",
                         "fix": "freeze discretionary spend and agree a descope or a "
                         "supplementary funding request"})
    elif gap > 0.10:
        findings.append({"severity": "warn", "message":
                         f"{spent:.0%} spent against {delivered:.0%} delivered, a "
                         f"{gap:.0%} gap (limit 10%, internal heuristic)",
                         "fix": "review spend by cost line against milestone progress"})

    if spent > LATE_STAGE_BURN and delivered < spent - 0.15:
        findings.append({"severity": "fail", "message":
                         f"past {LATE_STAGE_BURN:.0%} of budget ({spent:.0%} spent) with "
                         f"only {delivered:.0%} delivered",
                         "fix": "descope now; the remaining budget cannot absorb the gap"})

    tcpi = r["to_complete_performance_index"]
    if tcpi is not None and tcpi > 1.2:
        findings.append({"severity": "fail", "message":
                         f"finishing inside budget now requires efficiency of "
                         f"{tcpi:.2f} (limit 1.2) against {cpi if cpi else 0:.2f} "
                         "achieved so far",
                         "fix": "agree a scope change; the plan is not recoverable "
                         "at current efficiency"})

    overdue = [m["name"] for m in r["milestones"] if m["overdue"]]
    if overdue:
        findings.append({"severity": "warn", "message":
                         f"overdue milestones at period {r['as_of_period']}: {overdue}",
                         "fix": "set a recovery date for each, or re-baseline with "
                         "sponsor sign-off"})

    if not findings:
        findings.append({"severity": "info", "message":
                         "spend and delivery are tracking together within tolerance"})
    return findings


def render_text(r: dict[str, Any], findings: list[dict[str, str]]) -> str:
    """Render the burn analysis as human-readable text."""
    cur = r["currency"]
    lines = [f"Burn vs milestones — {r['programme']} (period {r['as_of_period']})",
             f"Read {r['milestones_read']} milestones and {r['periods_read']} period rows.", "",
             f"  budget at completion   {r['budget_at_completion']:>14,.0f} {cur}",
             f"  actual cost            {r['actual_cost']:>14,.0f} {cur}",
             f"  planned value          {r['planned_value']:>14,.0f} {cur}",
             f"  earned value           {r['earned_value']:>14,.0f} {cur}", "",
             f"  spent                  {r['percent_spent']:>14.1%}",
             f"  delivered              {r['percent_delivered']:>14.1%}"]
    if r["cost_performance_index"]:
        lines.append(f"  cost performance (CPI) {r['cost_performance_index']:>14.2f}")
    if r["schedule_performance_index"]:
        lines.append(f"  sched performance (SPI){r['schedule_performance_index']:>14.2f}")
    if r["estimate_at_completion"]:
        lines.append(f"  estimate at completion {r['estimate_at_completion']:>14,.0f} {cur}")
        lines.append(f"  forecast overrun       {r['forecast_overrun']:>14,.0f} {cur}")
    if r["to_complete_performance_index"]:
        lines.append(f"  required TCPI          {r['to_complete_performance_index']:>14.2f}")
    lines.append("")
    lines.append("Milestones:")
    for m in r["milestones"]:
        flag = " OVERDUE" if m["overdue"] else ""
        lines.append(f"  {m['complete']:5.0%} (w {m['weight']:.2f})  {m['name']}{flag}")
    lines.append("")
    lines.extend(render_findings(findings))
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        description="Track research burn against milestone delivery and forecast overrun.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT",
                        help="Path to the JSON burn payload (or use --input)")
    parser.add_argument("--input", dest="input_opt", help="Path to the JSON burn payload")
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
        report = compute(payload)
        findings = review(report)
    except (ValueError, KeyError, TypeError, AttributeError, ZeroDivisionError) as exc:
        print(f"error: invalid burn payload: {exc}", file=sys.stderr)
        return 2
    verdict, code = _verdict(findings)
    if args.format == "json":
        out = json.dumps({**report, "findings": findings, "verdict": verdict}, indent=2)
    else:
        out = render_text(report, findings)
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
