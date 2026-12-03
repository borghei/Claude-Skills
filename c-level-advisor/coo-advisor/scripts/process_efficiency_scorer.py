#!/usr/bin/env python3
"""
Process Efficiency Scorer - find where a process misses its targets and where it stalls.

Reads processes with metrics, your own targets, and optional step-level timing.
Reports target misses, bottleneck steps and automation candidates (Automation
Priority Matrix). There are no built-in targets: a missing target is reported
as missing.

Usage:
    python3 process_efficiency_scorer.py assets/sample_processes.json
    python3 process_efficiency_scorer.py --input processes.json --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import sys

from ops_common import BadInput, build_parser, is_num, run

# (metric key, label, lower_is_better)
DIMENSIONS = [
    ("cycle_time_hours", "cycle time (h)", True),
    ("first_time_completion_pct", "first-time completion (%)", False),
    ("cost_per_transaction", "cost per transaction", True),
    ("automation_rate_pct", "automation rate (%)", False),
    ("error_rate_pct", "error rate (%)", True),
    ("rework_pct", "rework (%)", True),
]
# Internal heuristics (not external benchmarks).
MISS_TOLERANCE = 0.10
SLOW_STEP_FACTOR = 1.5
WAIT_SHARE = 0.5
STEP_ERROR_PCT = 5
MANUAL_HOURS = 2
HIGH_VALUE_HOURS_PER_MONTH = 40   # manual hours/month at or above = high value
LOW_EFFORT = 40                   # automation_effort 0-100, user supplied


def fmt(v):
    return f"{v:g}"


def step_issues(step, avg):
    d = step.get("duration_hours")
    if not is_num(d):
        return []
    out = []
    w = step.get("wait_time_hours")
    e = step.get("error_rate_pct")
    if avg > 0 and d > avg * SLOW_STEP_FACTOR:
        out.append((f"duration {fmt(d)}h vs process average {avg:.1f}h (limit {SLOW_STEP_FACTOR}x)",
                    f"split or parallelise '{step.get('name')}', target <= {avg * SLOW_STEP_FACTOR:.1f}h"))
    if is_num(w) and d > 0 and w > d * WAIT_SHARE:
        out.append((f"wait {fmt(w)}h is {w / d * 100:.0f}% of the {fmt(d)}h step (limit {WAIT_SHARE:.0%})",
                    f"remove the hand-off queue before '{step.get('name')}'; aim for wait <= {d * WAIT_SHARE:.1f}h"))
    if is_num(e) and e > STEP_ERROR_PCT:
        out.append((f"error rate {fmt(e)}% (limit {STEP_ERROR_PCT}%)",
                    f"add a check at '{step.get('name')}' to bring errors to <= {STEP_ERROR_PCT}%"))
    if step.get("is_manual") is True and d > MANUAL_HOURS:
        out.append((f"manual step of {fmt(d)}h (limit {MANUAL_HOURS}h)",
                    f"automate or template '{step.get('name')}'"))
    return out


def classify(value_hours, effort):
    high = value_hours >= HIGH_VALUE_HOURS_PER_MONTH
    low = effort <= LOW_EFFORT
    if high and low:
        return "Quick Win (Do First)"
    if high:
        return "Strategic Project (Plan Carefully)"
    if low:
        return "Fill-in (Do When Available)"
    return "Reconsider (May Not Be Worth It)"


def analyze(data):
    procs = data.get("processes")
    if not isinstance(procs, list) or not procs:
        raise BadInput('no "processes" list found; expected {"processes": [{"name": .., "metrics": {..}, "targets": {..}, "steps": [..]}]}')
    findings, missing, procs_out, opps = [], [], [], []
    scored = 0
    for i, proc in enumerate(procs):
        if not isinstance(proc, dict):
            missing.append(f"processes[{i}]: not an object")
            continue
        name = proc.get("name") or f"processes[{i}]"
        metrics = proc.get("metrics") if isinstance(proc.get("metrics"), dict) else {}
        targets = proc.get("targets") if isinstance(proc.get("targets"), dict) else (
            proc.get("benchmarks") if isinstance(proc.get("benchmarks"), dict) else {})
        dims = []
        for key, label, lower in DIMENSIONS:
            a, t = metrics.get(key), targets.get(key)
            if not is_num(a) or not is_num(t):
                missing.append(f"{name}.{key}: needs numeric metric and target (got {a!r} / {t!r})")
                continue
            scored += 1
            off = (a > t * (1 + MISS_TOLERANCE)) if lower and t > 0 else (a > 0 if lower else a < t * (1 - MISS_TOLERANCE))
            dims.append({"metric": key, "actual": a, "target": t, "on_target": not off})
            if off:
                findings.append({
                    "process": name, "where": key,
                    "rule": f"more than {MISS_TOLERANCE:.0%} on the wrong side of your target (internal heuristic)",
                    "quote": f"{key}: actual {fmt(a)}, target {fmt(t)}",
                    "fix": f"{'reduce' if lower else 'raise'} {label} from {fmt(a)} to {'<=' if lower else '>='} {fmt(t)}",
                    "impact": abs(a - t) / abs(t) if t else 1.0,
                })
        steps = [s for s in proc.get("steps", []) if isinstance(s, dict)] if isinstance(proc.get("steps"), list) else []
        durs = [s["duration_hours"] for s in steps if is_num(s.get("duration_hours"))]
        avg = sum(durs) / len(durs) if durs else 0
        for s in steps:
            for quote, fix in step_issues(s, avg):
                findings.append({"process": name, "where": f"step '{s.get('name')}'", "rule": "bottleneck threshold (internal heuristic)",
                                 "quote": quote, "fix": fix, "impact": 0.5})
            if s.get("is_manual") is True and is_num(s.get("duration_hours")):
                vol, eff = s.get("volume_per_month"), s.get("automation_effort")
                if not is_num(vol) or not is_num(eff):
                    missing.append(f"{name}/{s.get('name')}: needs volume_per_month and automation_effort (0-100) to place on the matrix")
                    continue
                hours = vol * s["duration_hours"]
                opps.append({"process": name, "step": s.get("name"), "manual_hours_per_month": round(hours, 1),
                             "effort": eff, "class": classify(hours, eff)})
        procs_out.append({"name": name, "dimensions": dims, "steps": len(steps), "owner": proc.get("owner")})
    if scored == 0 and not any(f["where"].startswith("step") for f in findings) and not opps:
        raise BadInput("nothing to evaluate: no process had a numeric metric with a target, or timed steps")

    findings.sort(key=lambda f: -f["impact"])
    for f in findings:
        f.pop("impact")
    opps.sort(key=lambda o: -o["manual_hours_per_month"])
    actions = [f"{f['process']}: {f['fix']}" for f in findings[:3]]
    verdict = "PASS: no target misses or bottlenecks" if not findings else f"FIX {len(findings)} issues"
    return {"verdict": verdict, "organization": data.get("organization"),
            "read": {"processes": len(procs_out), "dimensions_scored": scored, "not_scored": len(missing)},
            "not_scored": missing, "processes": procs_out, "findings": findings,
            "automation_candidates": opps[:10],
            "automation_note": f"high value = at least {HIGH_VALUE_HOURS_PER_MONTH} manual hours/month, low effort = automation_effort <= {LOW_EFFORT} (internal heuristics)",
            "next_actions": actions}


def render(r):
    lines = [f"PROCESS EFFICIENCY CHECK  {r['organization'] or ''}".rstrip(),
             f"Read: {r['read']['processes']} processes, {r['read']['dimensions_scored']} metrics scored, {r['read']['not_scored']} not scored", ""]
    for p in r["processes"]:
        lines.append(f"  {p['name']} (owner: {p['owner'] or 'unassigned'})")
        for d in p["dimensions"]:
            lines.append(f"    [{'ok  ' if d['on_target'] else 'MISS'}] {d['metric']}: {fmt(d['actual'])} vs target {fmt(d['target'])}")
    if r["not_scored"]:
        lines += ["", "NOT SCORED (missing data, not counted as zero)"] + [f"  - {x}" for x in r["not_scored"]]
    if r["findings"]:
        lines += ["", "FINDINGS"]
        for i, f in enumerate(r["findings"], 1):
            lines += [f"  {i}. {f['process']} / {f['where']}: {f['quote']}", f"     rule: {f['rule']}", f"     fix: {f['fix']}"]
    if r["automation_candidates"]:
        lines += ["", "AUTOMATION CANDIDATES (" + r["automation_note"] + ")"]
        for o in r["automation_candidates"]:
            lines.append(f"  {o['step']} ({o['process']}): {o['manual_hours_per_month']}h/month manual, effort {fmt(o['effort'])} -> {o['class']}")
    if r["next_actions"]:
        lines += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    lines += ["", r["verdict"]]
    return "\n".join(lines)


def main():
    p: argparse.ArgumentParser = build_parser("Find target misses and bottlenecks in processes", "JSON file with processes, targets and steps")
    sys.exit(run(p.parse_args(), analyze, render))


if __name__ == "__main__":
    main()
