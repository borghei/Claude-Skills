#!/usr/bin/env python3
"""Delivery Metrics Tracker - Track DORA metrics and delivery health over time.

Reads deployment and incident data, calculates the four classic DORA metrics
(deployment frequency, change lead time, change fail rate, failed deployment
recovery time) and classifies the team against the 2024 DORA report
performance levels (Elite/High/Medium/Low).

Optionally computes DORA's fifth metric, deployment rework rate, when the
input marks deployments with "rework": true (unplanned deploys made to fix a
user-facing bug / production incident). Rework rate is reported only, never
classified, because DORA publishes no per-level benchmark for it.

Notes:
- "Failed deployment recovery time" is DORA's current name for the metric
  previously called MTTR / time to restore service. The JSON output keeps the
  legacy "mttr" key as an alias so existing consumers do not break.
- The 2025 DORA report ("State of AI-assisted Software Development") presents
  seven team profiles rather than leading with these four levels. The levels below remain
  the most recent published cut-offs (2024 report, v. 2024.3).

Usage:
    python delivery_metrics_tracker.py --data delivery.json
    python delivery_metrics_tracker.py --data delivery.json --period 30 --json
    python delivery_metrics_tracker.py --example
"""

import argparse
import json
import sys
from datetime import datetime, timedelta


# Source: 2024 Accelerate State of DevOps Report (DORA), "Performance levels".
# The report gives cluster descriptions, not hard cut-offs; the numeric
# thresholds here are the band edges those descriptions imply.
# Change fail rate cluster values in 2024 were Elite 5%, High 20%, Medium 10%,
# Low 40% (not monotonic). The tool uses monotonic bands at 5/10/20% so a
# lower fail rate never scores worse.
DORA_BENCHMARKS = {
    "deployment_frequency": {
        # On demand = multiple deploys per day; ~10/week = 2 per working day
        "elite": {"label": "On demand (multiple deploys per day)", "threshold_per_week": 10},
        "high": {"label": "Between once per day and once per week", "threshold_per_week": 1},
        "medium": {"label": "Between once per week and once per month", "threshold_per_week": 0.25},
        "low": {"label": "Between once per month and once every six months", "threshold_per_week": 0},
    },
    "lead_time_hours": {
        "elite": {"label": "Less than one day", "threshold": 24},
        "high": {"label": "Between one day and one week", "threshold": 168},
        "medium": {"label": "Between one week and one month", "threshold": 720},
        "low": {"label": "Between one month and six months", "threshold": float("inf")},
    },
    "change_failure_rate_pct": {
        "elite": {"label": "5% or less", "threshold": 5},
        "high": {"label": "5-10% (tool band)", "threshold": 10},
        "medium": {"label": "10-20% (tool band)", "threshold": 20},
        "low": {"label": "Over 20% (2024 Low cluster: 40%)", "threshold": 100},
    },
    "failed_deployment_recovery_hours": {
        "elite": {"label": "Less than one hour", "threshold": 1},
        "high": {"label": "Less than one day", "threshold": 24},
        # 2024 Medium cluster was also "less than one day"; the tool treats
        # one day to one week as Medium to avoid a gap before Low.
        "medium": {"label": "One day to one week (tool band)", "threshold": 168},
        "low": {"label": "Between one week and one month or longer", "threshold": float("inf")},
    },
}
# Legacy alias kept for any code importing DORA_BENCHMARKS["mttr_hours"].
DORA_BENCHMARKS["mttr_hours"] = DORA_BENCHMARKS["failed_deployment_recovery_hours"]


NO_DATA = "Insufficient data"
# Minimum samples before a tier is given. Below 5 deploys one failure moves change fail rate
# by 20+ points and one slow deploy sets the lead time, so a tier would be noise. A single
# incident is an anecdote, so recovery time needs 2. Deployment frequency can still be rated
# from a window of 28+ days, where "few or no deploys" is itself the finding.
MIN_DEPLOYS, MIN_INCIDENTS, MIN_FREQ_WINDOW_DAYS = 5, 2, 28


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_data(path: str) -> dict:
    """Load delivery data from a JSON file ('-' reads stdin)."""
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with 'deployments' and 'incidents'")
    for key in ("deployments", "incidents"):
        if key in data and not (isinstance(data[key], list) and all(isinstance(r, dict) for r in data[key])):
            raise InputError(f"'{key}' must be a list of objects")
    if not data.get("deployments"):
        raise InputError("no deployments in the file; nothing to measure (run with --example to see the shape)")
    return data


def parse_dt(s: str) -> datetime:
    """Parse datetime string."""
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"Cannot parse: {s}")


def classify(metric_name: str, value: float) -> str:
    """Classify a metric value against DORA benchmarks."""
    benchmarks = DORA_BENCHMARKS[metric_name]
    if metric_name == "deployment_frequency":
        if value >= benchmarks["elite"]["threshold_per_week"]:
            return "Elite"
        elif value >= benchmarks["high"]["threshold_per_week"]:
            return "High"
        elif value >= benchmarks["medium"]["threshold_per_week"]:
            return "Medium"
        return "Low"
    else:
        if value <= benchmarks["elite"]["threshold"]:
            return "Elite"
        elif value <= benchmarks["high"]["threshold"]:
            return "High"
        elif value <= benchmarks["medium"]["threshold"]:
            return "Medium"
        return "Low"


def analyze_delivery(data: dict, period_days: int = 30) -> dict:
    """Calculate DORA metrics from delivery data."""
    service = data.get("service") or "(unnamed service)"
    deployments = data.get("deployments", [])
    incidents = data.get("incidents", [])

    # Window end: the file's "as_of", else its latest deploy/incident date, so a fixed
    # sample gives the same answer on any day. Falls back to now only for empty files.
    stamps = []
    for rec, key in [(d, "date") for d in deployments] + [(i, "detected") for i in incidents]:
        try:
            stamps.append(parse_dt(rec[key]))
        except (ValueError, KeyError, TypeError):
            pass
    now = parse_dt(data["as_of"]) if data.get("as_of") else (max(stamps) if stamps else datetime.now())
    now = now.replace(hour=23, minute=59, second=59) if now.time() == datetime.min.time() else now
    cutoff = now - timedelta(days=period_days)

    # Filter to period
    period_deployments = []
    for d in deployments:
        try:
            dt = parse_dt(d["date"])
            if dt >= cutoff:
                period_deployments.append(d)
        except (ValueError, KeyError):
            pass

    period_incidents = []
    for inc in incidents:
        try:
            dt = parse_dt(inc["detected"])
            if dt >= cutoff:
                period_incidents.append(inc)
        except (ValueError, KeyError):
            pass

    # 1. Deployment Frequency
    deploy_count = len(period_deployments)
    weeks = period_days / 7
    deploys_per_week = round(deploy_count / weeks, 2) if weeks > 0 else 0

    # 2. Lead Time for Changes
    lead_times = []
    lead_detail = []  # (hours, date)
    skipped_lead = 0
    for d in period_deployments:
        if "commit_time" in d and "deploy_time" in d:
            try:
                commit_dt = parse_dt(d["commit_time"])
                deploy_dt = parse_dt(d["deploy_time"])
                lt_hours = (deploy_dt - commit_dt).total_seconds() / 3600
                if lt_hours >= 0:
                    lead_times.append(round(lt_hours, 1))
                    lead_detail.append((round(lt_hours, 1), d["date"]))
                else:
                    skipped_lead += 1
            except ValueError:
                skipped_lead += 1
        else:
            skipped_lead += 1
    avg_lead_time = round(sum(lead_times) / len(lead_times), 1) if lead_times else None
    median_lead_time = sorted(lead_times)[len(lead_times) // 2] if lead_times else None

    # 3. Change Failure Rate
    failed = sum(1 for d in period_deployments if d.get("failed", False) or d.get("rolled_back", False))
    cfr = round(failed / deploy_count * 100, 1) if deploy_count > 0 else 0

    # 4. Failed Deployment Recovery Time (formerly MTTR)
    recovery_times = []
    recovery_detail = []  # (hours, id)
    unresolved = []
    for inc in period_incidents:
        if "detected" in inc and "resolved" in inc:
            try:
                detected = parse_dt(inc["detected"])
                resolved = parse_dt(inc["resolved"])
                rt_hours = (resolved - detected).total_seconds() / 3600
                if rt_hours >= 0:
                    recovery_times.append(round(rt_hours, 1))
                    recovery_detail.append((round(rt_hours, 1), inc.get("id", inc["detected"])))
            except ValueError:
                pass
        elif "detected" in inc:
            unresolved.append(inc.get("id", inc["detected"]))
    avg_mttr = round(sum(recovery_times) / len(recovery_times), 1) if recovery_times else None

    # 5. Deployment Rework Rate (optional) - only when the data marks rework
    rework_rate = None
    if any("rework" in d for d in period_deployments):
        rework_count = sum(1 for d in period_deployments if d.get("rework", False))
        rework_rate = {
            "value": round(rework_count / deploy_count * 100, 1) if deploy_count > 0 else 0,
            "unit": "%",
            "rework_deploys": rework_count,
            "total_deploys": deploy_count,
            "classification": "Not classified (no published DORA benchmark)",
        }

    # Classifications
    metrics = {
        "deployment_frequency": {
            "value": deploys_per_week,
            "unit": "deploys/week",
            "total_in_period": deploy_count,
            "classification": classify("deployment_frequency", deploys_per_week)
                              if stamps and (deploy_count >= MIN_DEPLOYS or period_days >= MIN_FREQ_WINDOW_DAYS) else NO_DATA,
        },
        "lead_time": {
            "value": avg_lead_time,
            "median": median_lead_time,
            "unit": "hours",
            "sample_size": len(lead_times),
            "classification": classify("lead_time_hours", avg_lead_time) if avg_lead_time is not None and len(lead_times) >= MIN_DEPLOYS else NO_DATA,
        },
        "change_failure_rate": {
            "value": cfr,
            "unit": "%",
            "failed_deploys": failed,
            "total_deploys": deploy_count,
            "classification": classify("change_failure_rate_pct", cfr) if deploy_count >= MIN_DEPLOYS else NO_DATA,
        },
        "failed_deployment_recovery_time": {
            "value": avg_mttr,
            "unit": "hours",
            "incidents_in_period": len(period_incidents),
            "sample_size": len(recovery_times),
            "classification": classify("failed_deployment_recovery_hours", avg_mttr) if avg_mttr is not None and len(recovery_times) >= MIN_INCIDENTS else NO_DATA,
        },
    }
    # Legacy alias: same object under the old key for existing consumers.
    metrics["mttr"] = metrics["failed_deployment_recovery_time"]
    if rework_rate is not None:
        metrics["deployment_rework_rate"] = rework_rate

    # Overall classification (the four classified metrics only)
    classified = ["deployment_frequency", "lead_time", "change_failure_rate",
                  "failed_deployment_recovery_time"]
    # Metrics with no data in the window are left out rather than scored as Elite.
    classifications = [metrics[k]["classification"] for k in classified if metrics[k]["classification"] != NO_DATA]
    class_scores = {"Elite": 4, "High": 3, "Medium": 2, "Low": 1}
    avg_class = sum(class_scores[c] for c in classifications) / len(classifications) if classifications else 0
    if not classifications:
        overall = NO_DATA
    elif avg_class >= 3.5:
        overall = "Elite"
    elif avg_class >= 2.5:
        overall = "High"
    elif avg_class >= 1.5:
        overall = "Medium"
    else:
        overall = "Low"

    # Deploys with no failed/rolled_back key are counted as succeeded; say so.
    no_outcome = sum(1 for d in period_deployments if "failed" not in d and "rolled_back" not in d)
    parsed = {
        "deployments_in_window": deploy_count,
        "deployments_outside_window_or_unparseable": len(deployments) - deploy_count,
        "deployments_without_failed_flag_counted_as_ok": no_outcome,
        "lead_time_samples": len(lead_times),
        "lead_time_skipped_missing_or_negative": skipped_lead,
        "incidents_in_window": len(period_incidents),
        "incidents_unresolved": len(unresolved),
    }

    # Findings: every one quotes the input, names the rule and gives a concrete fix.
    findings = []
    weeks_in_window = period_days / 7

    def tier_edge(name, cls):
        order = ["Low", "Medium", "High", "Elite"]
        nxt = order[order.index(cls) + 1]
        b = DORA_BENCHMARKS[name][nxt.lower()]
        return nxt, b

    m = metrics["deployment_frequency"]
    if m["classification"] in ("Low", "Medium"):
        nxt, b = tier_edge("deployment_frequency", m["classification"])
        need = int(-(-b["threshold_per_week"] * weeks_in_window // 1))
        findings.append({
            "metric": "deployment_frequency",
            "input": f"{deploy_count} deploys in {period_days} days = {deploys_per_week}/week",
            "rule": f"{m['classification']} in the 2024 DORA performance levels; {nxt} starts at {b['threshold_per_week']}/week (tool band edge)",
            "fix": f"Ship at least {need} deploys in a {period_days}-day window ({max(0, need - deploy_count)} more than now): split the largest change set into releases that go out on their own.",
        })
    m = metrics["lead_time"]
    if m["classification"] in ("Low", "Medium"):
        nxt, b = tier_edge("lead_time_hours", m["classification"])
        slow = sorted(lead_detail, reverse=True)[:2]
        findings.append({
            "metric": "lead_time",
            "input": f"average {m['value']}h commit to deploy over {len(lead_times)} deploys; slowest: " + ", ".join(f"{d} ({h}h)" for h, d in slow),
            "rule": f"{m['classification']} in the 2024 DORA performance levels; {nxt} needs <= {b['threshold']}h",
            "fix": f"Take the deploy of {slow[0][1]} ({slow[0][0]}h) and time each stage (review wait, CI, approval, release window); remove the longest wait first. Target average <= {b['threshold']}h.",
        })
    m = metrics["change_failure_rate"]
    if m["classification"] in ("Low", "Medium"):
        nxt, b = tier_edge("change_failure_rate_pct", m["classification"])
        fdates = [d["date"] for d in period_deployments if d.get("failed") or d.get("rolled_back")]
        allowed = int(deploy_count * b["threshold"] // 100)
        findings.append({
            "metric": "change_failure_rate",
            "input": f"{failed} of {deploy_count} deploys failed or rolled back ({m['value']}%): " + ", ".join(fdates),
            "rule": f"{m['classification']} (tool bands 5/10/20%, derived from the 2024 DORA performance levels); {nxt} needs <= {b['threshold']}%",
            "fix": f"At this volume {nxt} allows {allowed} failed deploys, you had {failed}. For each failed deploy above, add the check that would have caught it (test, canary stage or feature flag) before the next release.",
        })
    m = metrics["failed_deployment_recovery_time"]
    if m["classification"] in ("Low", "Medium"):
        nxt, b = tier_edge("failed_deployment_recovery_hours", m["classification"])
        worst = sorted(recovery_detail, reverse=True)[:2]
        findings.append({
            "metric": "failed_deployment_recovery_time",
            "input": f"average {m['value']}h detected to resolved over {len(recovery_times)} incidents; slowest: " + ", ".join(f"{i} ({h}h)" for h, i in worst),
            "rule": f"{m['classification']} in the 2024 DORA performance levels; {nxt} needs < {b['threshold']}h",
            "fix": f"Write the post-mortem for {worst[0][1]} and split its {worst[0][0]}h into detect, decide and fix; automate the rollback step if 'decide' dominates.",
        })
    if unresolved:
        findings.append({
            "metric": "incidents",
            "input": "incidents without a 'resolved' time: " + ", ".join(str(u) for u in unresolved),
            "rule": "recovery time cannot be computed for an open incident",
            "fix": "Add 'resolved' to each (or confirm it is still open); until then recovery time ignores it.",
        })

    warnings = [f"{k}: below the minimum sample ({MIN_DEPLOYS} deploys, {MIN_INCIDENTS} incidents), not classified" for k in classified
                if metrics[k]["classification"] == NO_DATA]
    if no_outcome:
        warnings.append(f"{no_outcome} deploy(s) have no 'failed' or 'rolled_back' key and were counted as succeeded")
    if deploy_count == 0:
        warnings.append(f"no deployments between {cutoff:%Y-%m-%d} and {now:%Y-%m-%d}; widen --period or set as_of")
    next_actions = [f["fix"] for f in findings[:3]]
    if overall == NO_DATA:
        verdict = f"BLOCKED: too few records to classify any metric ({deploy_count} deploys, {len(recovery_times)} resolved incidents in the window)"
    elif findings:
        verdict = f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}: overall {overall}"
    else:
        verdict = f"PASS: overall {overall}, no Medium or Low metric"
    return {
        "verdict": verdict,
        "service": service,
        "period_days": period_days,
        "window": [cutoff.strftime("%Y-%m-%d"), now.strftime("%Y-%m-%d")],
        "read": parsed,
        "warnings": warnings,
        "overall_classification": overall,
        "metrics": metrics,
        "findings": findings,
        "next_actions": next_actions,
    }


def exit_code(result: dict) -> int:
    if result["overall_classification"] == NO_DATA:
        return 2
    return 1 if result["findings"] else 0


def print_report(result: dict) -> None:
    """Print human-readable DORA metrics report."""
    print(f"DORA Metrics Report: {result['service']}")
    print(f"Period: {result['period_days']} days ({result['window'][0]} to {result['window'][1]})")
    r = result["read"]
    print(f"Read: {r['deployments_in_window']} deploys in window ({r['deployments_outside_window_or_unparseable']} outside or unparseable), "
          f"{r['lead_time_samples']} lead-time samples ({r['lead_time_skipped_missing_or_negative']} skipped), "
          f"{r['incidents_in_window']} incidents ({r['incidents_unresolved']} unresolved)")
    print("=" * 60)
    print(f"Overall: {result['overall_classification']}\n")

    m = result["metrics"]
    df = m["deployment_frequency"]
    print(f"Deployment Frequency:   {df['value']} {df['unit']} ({df['total_in_period']} total)  -> {df['classification']}")
    lt = m["lead_time"]
    lt_txt = f"{lt['value']}h avg, {lt['median']}h median (n={lt['sample_size']})" if lt["value"] is not None else "no commit_time/deploy_time pairs"
    print(f"Lead Time for Changes:  {lt_txt}  -> {lt['classification']}")
    cfr = m["change_failure_rate"]
    print(f"Change Failure Rate:    {cfr['value']}% ({cfr['failed_deploys']}/{cfr['total_deploys']} failed)  -> {cfr['classification']}")
    mt = m["failed_deployment_recovery_time"]
    mt_txt = f"{mt['value']}h avg (n={mt['sample_size']})" if mt["value"] is not None else "no resolved incidents"
    print(f"Failed Deploy Recovery: {mt_txt}  -> {mt['classification']}")
    rw = m.get("deployment_rework_rate")
    if rw is not None:
        print(f"Deployment Rework Rate: {rw['value']}% ({rw['rework_deploys']}/{rw['total_deploys']} unplanned fix deploys), not classified (no published DORA benchmark)")

    for w in result["warnings"]:
        print(f"WARNING: {w}")
    if result["findings"]:
        print("\nFindings:")
        for i, f in enumerate(result["findings"], 1):
            print(f"  {i}. [{f['metric']}] {f['input']}")
            print(f"     Rule: {f['rule']}")
            print(f"     Fix:  {f['fix']}")
        print("\nNext actions (ranked):")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    """Print example delivery data JSON."""
    example = {
        "service": "payment-api",
        "deployments": [
            {"date": "2026-03-18", "commit_time": "2026-03-18T09:00:00", "deploy_time": "2026-03-18T11:30:00", "failed": False},
            {"date": "2026-03-15", "commit_time": "2026-03-14T14:00:00", "deploy_time": "2026-03-15T10:00:00", "failed": False},
            {"date": "2026-03-12", "commit_time": "2026-03-11T16:00:00", "deploy_time": "2026-03-12T09:30:00", "rolled_back": True},
            {"date": "2026-03-12", "commit_time": "2026-03-12T10:15:00", "deploy_time": "2026-03-12T12:00:00", "failed": False, "rework": True},
            {"date": "2026-03-08", "commit_time": "2026-03-07T10:00:00", "deploy_time": "2026-03-08T14:00:00", "failed": False},
        ],
        "incidents": [
            {"id": "INC-001", "severity": "SEV-2", "detected": "2026-03-12T10:00:00", "resolved": "2026-03-12T12:30:00"},
            {"id": "INC-002", "severity": "SEV-3", "detected": "2026-03-05T15:00:00", "resolved": "2026-03-05T16:00:00"},
        ],
    }
    print(json.dumps(example, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Track DORA metrics and delivery health from a deploy/incident export. "
                    "Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="Delivery data JSON file ('-' for stdin); same as --data")
    parser.add_argument("--data", "--input", dest="data", help="Delivery data JSON file")
    parser.add_argument("--period", type=int, default=30, help="Analysis period in days ending at as_of (default: 30)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--example", action="store_true", help="Print the input shape (not analysed) and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    path = args.data or args.input
    if not path:
        print("error: give a delivery JSON file (use --example to see the shape)", file=sys.stderr)
        return 2
    if args.period < 1:
        print("error: --period must be at least 1 day", file=sys.stderr)
        return 2

    result = analyze_delivery(load_data(path), args.period)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    elif exit_code(result) != 2:
        print_report(result)
    code = exit_code(result)
    if code == 2:
        print(f"error: {result['verdict']}", file=sys.stderr)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
