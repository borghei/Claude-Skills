#!/usr/bin/env python3
"""Report SLA compliance for a vendor period and compute service credits owed.

Evaluates each committed metric against its target in the correct direction,
selects the applicable credit tier, totals credits against period contract
value, and reads the trend from prior periods so a one-off is not confused with
a decline.

Usage:
    python3 sla_report.py assets/sample_sla.json
    python3 sla_report.py --input assets/sample_sla.json --format json

Exit codes: 0 every metric met, 1 breaches or SLA design findings, 2 unusable input.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

VALID_DIRECTIONS = {"higher_is_better", "lower_is_better"}

# Breach magnitude relative to target, for severity banding.
SEVERITY_MINOR = 0.02
SEVERITY_MAJOR = 0.10


def is_breach(actual: float, target: float, direction: str) -> bool:
    """Return True if the actual value misses the target in the stated direction."""
    if direction == "higher_is_better":
        return actual < target
    return actual > target


def breach_magnitude(actual: float, target: float, direction: str, unit: str) -> float:
    """Return the relative size of a breach against target, or 0.0 if compliant.

    High-target percentage metrics (availability, success rate) are measured on
    the complement: missing 99.9% uptime by 0.48 points is not a 0.5% miss, it is
    nearly six times the permitted downtime.
    """
    if not is_breach(actual, target, direction) or target == 0:
        return 0.0
    if direction == "higher_is_better" and unit.strip() == "%" and target >= 90:
        allowed_miss = 100.0 - target
        actual_miss = 100.0 - actual
        if allowed_miss <= 0:
            return float(actual_miss)
        return actual_miss / allowed_miss - 1.0
    return abs(actual - target) / abs(target)


def applicable_credit(sla: Dict[str, Any], actual: float, direction: str) -> float:
    """Return the highest credit percentage triggered by this result."""
    credit = 0.0
    for tier in sla.get("credit_tiers", []):
        threshold = float(tier.get("threshold", 0))
        pct = float(tier.get("credit_pct", 0))
        if is_breach(actual, threshold, direction):
            credit = max(credit, pct)
    return credit


def trend(history: List[Dict[str, Any]], actual: float, direction: str,
          target: float = 0.0, unit: str = "") -> Optional[str]:
    """Describe the direction of travel across prior periods, if history exists.

    High-target percentage metrics are trended on the miss (100 - value), so a slide
    from 99.95 to 99.42 reads as a large move instead of a 0.5% wobble.
    """
    values = [float(h.get("actual")) for h in history if h.get("actual") is not None]
    if len(values) < 2:
        return None
    series = values + [actual]
    if direction == "higher_is_better" and unit.strip() == "%" and target >= 90:
        series = [100.0 - v for v in series]
        direction = "lower_is_better"
    if len(series) < 3:
        return None
    first_half = sum(series[: len(series) // 2]) / (len(series) // 2)
    second_half = sum(series[len(series) // 2 :]) / (len(series) - len(series) // 2)
    delta = second_half - first_half
    if abs(delta) <= abs(first_half) * 0.005:
        return "flat"
    improving = delta > 0 if direction == "higher_is_better" else delta < 0
    return "improving" if improving else "DEGRADING"


def analyse(data: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate every SLA for the period and total the credits owed."""
    slas = data.get("slas", [])
    if not slas:
        raise ValueError("input JSON needs a non-empty 'slas' array")
    for key in ("annual_contract_value", "periods_per_year"):
        if key not in data:
            raise ValueError(f"input JSON needs '{key}' (credit amounts cannot be computed without it)")
    acv = float(data["annual_contract_value"])
    if acv <= 0:
        raise ValueError("'annual_contract_value' must be greater than zero")
    periods_per_year = int(data["periods_per_year"])
    if periods_per_year <= 0:
        raise ValueError("'periods_per_year' must be greater than zero")
    period_fees = acv / periods_per_year
    cap_given = data.get("credit_cap_pct") is not None
    cap_pct = float(data["credit_cap_pct"]) if cap_given else None

    results: List[Dict[str, Any]] = []
    for sla in slas:
        name = sla.get("metric", "unnamed metric")
        if not isinstance(sla, dict):
            raise ValueError("every entry in 'slas' must be an object")
        direction = str(sla.get("direction", "")).lower()
        if direction not in VALID_DIRECTIONS:
            raise ValueError(
                f"SLA '{name}' has direction '{direction}' (required); expected one of {sorted(VALID_DIRECTIONS)}"
            )
        if "target" not in sla or "actual" not in sla:
            raise ValueError(f"SLA '{name}' needs both 'target' and 'actual'")
        target = float(sla["target"])
        actual = float(sla["actual"])

        unit = str(sla.get("unit", ""))
        breached = is_breach(actual, target, direction)
        magnitude = breach_magnitude(actual, target, direction, unit)
        if not breached:
            severity = "compliant"
        elif magnitude < SEVERITY_MINOR:
            severity = "MINOR"
        elif magnitude < SEVERITY_MAJOR:
            severity = "MAJOR"
        else:
            severity = "SEVERE"

        credit_pct = applicable_credit(sla, actual, direction) if breached else 0.0
        uses_error_budget = (
            direction == "higher_is_better" and unit.strip() == "%" and target >= 90
        )
        results.append(
            {
                "error_budget_multiple": round(magnitude + 1.0, 2) if uses_error_budget and breached else None,
                "metric": name,
                "unit": unit,
                "has_credit_tiers": bool(sla.get("credit_tiers")),
                "direction": direction,
                "target": target,
                "actual": actual,
                "breached": breached,
                "breach_magnitude": round(magnitude, 4),
                "severity": severity,
                "credit_pct": credit_pct,
                "credit_amount": round(period_fees * credit_pct / 100.0, 2),
                "trend": trend(sla.get("history", []), actual, direction, target, unit),
                "business_impact": sla.get("business_impact", ""),
            }
        )

    raw_credit_pct = sum(r["credit_pct"] for r in results)
    capped_pct = min(raw_credit_pct, cap_pct) if cap_given else raw_credit_pct
    credit_amount = round(period_fees * capped_pct / 100.0, 2)

    breaches = [r for r in results if r["breached"]]
    severe = [r for r in results if r["severity"] == "SEVERE"]
    degrading = [r for r in results if r["trend"] == "DEGRADING"]

    findings: List[Dict[str, str]] = []
    notes: List[str] = []
    for r in breaches:
        if r["error_budget_multiple"] is not None:
            size = f"{r['error_budget_multiple']:.1f}x the permitted error budget"
        else:
            size = f"{r['breach_magnitude']:.1%} past target"
        credit = (f"Claim the {r['credit_pct']:.0f}% credit ({r['credit_amount']:,.2f}) in writing; most contracts require you to ask."
                  if r["credit_pct"] else "No credit tier applies; raise it at the business review.")
        esc = " Escalate to the contract owner, not the account manager." if r["severity"] == "SEVERE" else ""
        findings.append(finding(
            r["metric"],
            f"{r['severity']} breach on {r['metric']}: {r['actual']}{r['unit']} against a {r['target']}{r['unit']} target ({size}).",
            "actual misses target in the stated direction; severity bands: under 2% minor, under 10% major, else severe "
            "(error-budget basis for % metrics with target of 90 or more; internal heuristic)",
            credit + esc))
    for r in degrading:
        findings.append(finding(
            r["metric"],
            f"{r['metric']} is DEGRADING across periods (latest {r['actual']}{r['unit']}, target {r['target']}{r['unit']}).",
            "second half of the series is worse than the first half by more than 0.5% (internal heuristic)",
            "Bring the full series to the next business review and ask for a written remediation plan."))
    if cap_given and raw_credit_pct > cap_pct:
        findings.append(finding(
            "credit cap",
            f"Credits earned ({raw_credit_pct:.0f}% of period fees) exceed the contractual cap ({cap_pct:.0f}%); "
            f"only {capped_pct:.0f}% ({credit_amount:,.2f}) is payable.",
            "earned credits above the cap mean the remedy structure is too weak to change behaviour",
            "At renewal, ask for a cap above 20% of period fees and a termination right after repeated breach."))
    if not cap_given and breaches:
        notes.append("No 'credit_cap_pct' given: credits are shown uncapped. Check the contract for the real cap.")
    toothless = [r for r in breaches if not r["has_credit_tiers"]]
    if toothless:
        findings.append(finding(
            ", ".join(r["metric"] for r in toothless),
            "Breached with no credit tier defined: " + ", ".join(f"{r['metric']} ({r['actual']}{r['unit']} vs {r['target']}{r['unit']})" for r in toothless) + ".",
            "an SLA with no remedy is a statement of intent",
            "Add credit tiers for these metrics at renewal (for example 5/10/25% of period fees)."))
    if not breaches:
        notes.append("All committed metrics met. Confirm the targets still reflect what the business needs.")

    return {
        "vendor": data.get("vendor", "unnamed vendor"),
        "period": data.get("period", "unspecified"),
        "annual_contract_value": acv,
        "period_fees": round(period_fees, 2),
        "slas": results,
        "summary": {
            "metrics_tracked": len(results),
            "breaches": len(breaches),
            "severe_breaches": len(severe),
            "compliance_rate": round((len(results) - len(breaches)) / len(results), 3),
            "credit_pct_earned": round(raw_credit_pct, 2),
            "credit_pct_applied": round(capped_pct, 2),
            "credit_amount": credit_amount,
            "credit_cap_pct": cap_pct,
        },
        "findings": findings,
        "notes": notes,
        "verdict": f"FIX {len(findings)} issue(s)" if findings else "PASS",
    }


def output(result: Dict[str, Any], fmt: str) -> None:
    """Print the SLA report as JSON or a human-readable report."""
    if fmt == "json":
        print(json.dumps(result, indent=2))
        return

    s = result["summary"]
    print(f"SLA REPORT — {result['vendor']} — {result['period']}")
    print("=" * 80)
    print(
        f"Period fees {result['period_fees']:,.0f} | {s['metrics_tracked']} metrics | "
        f"compliance {s['compliance_rate']:.0%}"
    )
    print()
    print(f"{'Metric':<26}{'Target':>10}{'Actual':>10}{'Severity':>11}{'Credit':>9}  Trend")
    print("-" * 80)
    for r in result["slas"]:
        trend_str = r["trend"] or "-"
        print(
            f"{r['metric'][:25]:<26}{r['target']:>10}{r['actual']:>10}"
            f"{r['severity']:>11}{r['credit_pct']:>8.0f}%  {trend_str}"
        )
    print("-" * 80)
    print()
    print("CREDITS")
    print(f"  Earned          {s['credit_pct_earned']:>8.1f}% of period fees")
    print("  Cap             " + (f"{s['credit_cap_pct']:>8.1f}%" if s["credit_cap_pct"] is not None else "     not given"))
    print(f"  Applied         {s['credit_pct_applied']:>8.1f}%  =  {s['credit_amount']:,.2f}")
    print_findings(result)


def run(parser_desc: str, sample: str, analyse_fn, output_fn) -> None:
    """Shared command line: positional or --input, --format/--json, exit 0/1/2."""
    parser = argparse.ArgumentParser(
        description=parser_desc,
        epilog="Exit codes: 0 clean, 1 findings to act on, 2 unusable input.",
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help=f"JSON file (see assets/{sample})")
    parser.add_argument("--input", dest="input_opt", help="JSON file (same as the positional argument)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    path = args.input_opt or args.input_pos
    if not path:
        print("Error: no input file given (pass a JSON file path)", file=sys.stderr)
        sys.exit(2)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level of the JSON must be an object")
        result = analyse_fn(data)
    except FileNotFoundError:
        print(f"Error: input file not found: {path}", file=sys.stderr)
        sys.exit(2)
    except json.JSONDecodeError as exc:
        print(f"Error: {path} is not valid JSON ({exc})", file=sys.stderr)
        sys.exit(2)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        print(f"Error: unusable input in {path}: {exc}", file=sys.stderr)
        sys.exit(2)
    fmt = "json" if args.json else args.format
    output_fn(result, fmt)
    sys.exit(1 if result["findings"] else 0)


def finding(subject: str, issue: str, rule: str, fix: str) -> Dict[str, str]:
    """One grounded finding: what was read, which rule it broke, and the fix."""
    return {"subject": subject, "issue": issue, "rule": rule, "fix": fix}


def print_findings(result: Dict[str, Any]) -> None:
    """Print findings with their fixes and one verdict line."""
    findings = result["findings"]
    if findings:
        print()
        print("FINDINGS")
        for i, f in enumerate(findings, 1):
            print(f"  {i}. {f['issue']}")
            print(f"     Rule: {f['rule']}")
            print(f"     Fix:  {f['fix']}")
    for n in result.get("notes", []):
        print(f"  note: {n}")
    print()
    print(f"FIX {len(findings)} issue(s)" if findings else "PASS: no findings")


def main() -> None:
    run("Report SLA compliance and compute service credits owed for a period.",
        "sample_sla.json", analyse, output)


if __name__ == "__main__":
    main()
