#!/usr/bin/env python3
"""Workflow Analyzer - time in status, bottleneck and rework from transition exports.

Time between `entered` and `exited` is attributed to `from_status`. A move to
an earlier status in the flow order counts as rework. The default flow order
(To Do, In Progress, In Review, QA, Done) is an assumption; pass --flow to use
your own. Statuses outside the flow are not counted for rework (reported). The first flow status is treated as an intake queue and is excluded from the bottleneck.

Usage:
    python3 workflow_analyzer.py transitions.json
    python3 workflow_analyzer.py --issues transitions.json --flow "Open,Doing,Review,Done" --format json
    python3 workflow_analyzer.py --example

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import statistics
import sys
from datetime import datetime

DEFAULT_FLOW = ["To Do", "In Progress", "In Review", "QA", "Done"]
BOTTLENECK_H = 24      # heuristic
REWORK_HIGH = 15.0     # heuristic, percent
REWORK_MOD = 5.0       # heuristic, percent


def fail(msg):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_data(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (run --example for the format)")
    issues = data.get("issues")
    if not isinstance(issues, list) or not issues or not all(isinstance(i, dict) for i in issues):
        fail(f"{path}: 'issues' must be a non-empty list of objects (run --example for the format)")
    if not any(isinstance(i.get("transitions"), list) and i["transitions"] for i in issues):
        fail(f"{path}: no issue has a non-empty 'transitions' list")
    return data


def parse_date(v):
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, fmt)
        except (ValueError, TypeError):
            pass
    raise ValueError(v)


def pct(sorted_vals, q):
    """Nearest-rank percentile."""
    import math
    return sorted_vals[max(0, math.ceil(q * len(sorted_vals)) - 1)]


def analyze(data, flow):
    issues = data["issues"]
    times, counts = {}, {}
    back, total, unparsed, unknown = 0, 0, 0, set()
    back_examples = []
    for iss in issues:
        for t in iss.get("transitions") or []:
            if not isinstance(t, dict):
                unparsed += 1
                continue
            fs, ts = t.get("from_status"), t.get("to_status")
            if not fs or not ts:
                unparsed += 1
                continue
            total += 1
            counts[f"{fs} -> {ts}"] = counts.get(f"{fs} -> {ts}", 0) + 1
            fi = flow.index(fs) if fs in flow else -1
            ti = flow.index(ts) if ts in flow else -1
            for st, i in ((fs, fi), (ts, ti)):
                if i < 0:
                    unknown.add(st)
            if fi > ti >= 0:
                back += 1
                back_examples.append(f"{iss.get('key', '?')}: {fs} -> {ts}")
            try:
                h = (parse_date(t.get("exited")) - parse_date(t.get("entered"))).total_seconds() / 3600
            except ValueError:
                unparsed += 1
                continue
            if h >= 0:
                times.setdefault(fs, []).append(round(h, 1))
            else:
                unparsed += 1
    if not times:
        fail("no transition had a parseable entered/exited pair (use YYYY-MM-DD or YYYY-MM-DDTHH:MM:SS)")
    metrics = {}
    for st, v in times.items():
        sv = sorted(v)
        metrics[st] = {"count": len(v), "avg_hours": round(sum(v) / len(v), 1),
                       "median_hours": round(statistics.median(v), 1),
                       "p90_hours": pct(sv, 0.9), "max_hours": max(v)}
    # the first flow status is the intake queue; waiting there is not a delivery bottleneck
    active = {k: v for k, v in metrics.items() if k != flow[0]} or metrics
    bn = max(active.items(), key=lambda x: x[1]["avg_hours"])
    rework = round(back / total * 100, 1) if total else 0.0
    findings = []
    if bn[1]["avg_hours"] > BOTTLENECK_H:
        findings.append({"rule": "bottleneck", "found": f"'{bn[0]}' averages {bn[1]['avg_hours']}h over {bn[1]['count']} moves",
                         "threshold": f"at most {BOTTLENECK_H}h (heuristic)",
                         "fix": f"Set a WIP limit on '{bn[0]}' and list its oldest items at standup."})
    if rework > REWORK_MOD:
        sev = "high" if rework > REWORK_HIGH else "moderate"
        findings.append({"rule": f"rework-{sev}", "found": f"{rework}% backward moves ({back} of {total}): " + "; ".join(back_examples[:3]),
                         "threshold": f"at most {REWORK_MOD}% (heuristic)",
                         "fix": "Add acceptance criteria before work starts and a review checklist; reopen the listed issues to find the cause."})
    for st, m in metrics.items():
        if m["count"] >= 5 and m["p90_hours"] > m["avg_hours"] * 3:
            findings.append({"rule": "variance", "found": f"'{st}' avg {m['avg_hours']}h, P90 {m['p90_hours']}h",
                             "threshold": "P90 at most 3x average (heuristic, needs 5+ moves)",
                             "fix": f"Add an aging-work alert on '{st}'."})
    notes = []
    if unknown:
        notes.append("statuses not in flow order (ignored for rework): " + ", ".join(sorted(unknown)))
    if unparsed:
        notes.append(f"{unparsed} transition(s) skipped: missing statuses or unparseable/negative dates")
    notes.append("flow order used: " + " > ".join(flow) + (" (default assumption)" if flow == DEFAULT_FLOW else ""))
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "project": data.get("project") or "(not given)",
        "issues_read": len(issues), "transitions_read": total, "transitions_unparsed": unparsed,
        "rework_rate_pct": rework, "bottleneck": {"status": bn[0], "avg_hours": bn[1]["avg_hours"]},
        "status_metrics": metrics,
        "top_transitions": [{"transition": k, "count": v} for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:10]],
        "findings": findings, "notes": notes,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def print_report(r):
    print(f"Project {r['project']}: read {r['issues_read']} issues, {r['transitions_read']} transitions. Rework {r['rework_rate_pct']}%. Slowest active status: {r['bottleneck']['status']} ({r['bottleneck']['avg_hours']}h avg)")
    print(f"\n  {'Status':<20} {'N':>4} {'Avg(h)':>8} {'Med(h)':>8} {'P90(h)':>8} {'Max(h)':>8}")
    for st, m in sorted(r["status_metrics"].items(), key=lambda x: -x[1]["avg_hours"]):
        print(f"  {st:<20} {m['count']:>4} {m['avg_hours']:>8.1f} {m['median_hours']:>8.1f} {m['p90_hours']:>8.1f} {m['max_hours']:>8.1f}")
    for i, f in enumerate(r["findings"], 1):
        print(f"\n{i}. {f['rule']}: {f['found']} (want {f['threshold']})\n   Fix: {f['fix']}")
    for n in r["notes"]:
        print(f"Note: {n}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def print_example():
    print(json.dumps({"project": "PROJ", "issues": [{"key": "PROJ-101", "type": "Story", "transitions": [
        {"from_status": "To Do", "to_status": "In Progress", "entered": "2026-03-01", "exited": "2026-03-03"},
        {"from_status": "In Progress", "to_status": "In Review", "entered": "2026-03-03", "exited": "2026-03-05"},
        {"from_status": "In Review", "to_status": "Done", "entered": "2026-03-05", "exited": "2026-03-06"}]}]}, indent=2))


def main():
    p = argparse.ArgumentParser(description="Time in status, bottleneck and rework from Jira transition exports.")
    p.add_argument("issues_pos", nargs="?", metavar="ISSUES", help="transitions JSON file")
    p.add_argument("--issues", "--input", dest="issues", help="transitions JSON file")
    p.add_argument("--flow", help="comma-separated status order for rework detection (default: %s)" % ",".join(DEFAULT_FLOW))
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--example", action="store_true", help="print a valid input and exit")
    a = p.parse_args()
    if a.example:
        print_example()
        return 0
    path = a.issues or a.issues_pos
    if not path:
        fail("no input file (pass a transitions JSON file or run --example)")
    flow = [x.strip() for x in a.flow.split(",") if x.strip()] if a.flow else DEFAULT_FLOW
    if not flow:
        fail("--flow is empty")
    try:
        r = analyze(load_data(path), flow)
    except (AttributeError, TypeError) as e:
        fail(f"unexpected input shape ({type(e).__name__}: {e}); run --example for the format")
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
