#!/usr/bin/env python3
"""
Process Mapper - analyze a business process from a CSV of steps.

Computes cycle time, flow efficiency, handoffs and bottlenecks from the user's
steps, and gives a concrete fix for every finding.

Usage:
    python3 process_mapper.py process_steps.csv
    python3 process_mapper.py --file process_steps.csv --target-cycle 480 --format json

Input CSV columns (header names are case-insensitive):
    step_id, step_name, duration_min     required
    owner, wait_time_min, type, value_add (yes/no), error_rate_pct, automation   optional

Optional columns that are absent, or blank on a row, are reported as missing and
the metrics that need them are not computed (never scored as zero).

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse  # noqa: F401 (parser class lives in opscommon)
import math
import sys
from collections import defaultdict

from opscommon import (OneLineParser, add_format_args, fail, num, print_json, read_csv, top_actions,
                       verdict_line, want_json)

YES = {"yes", "true", "1", "y"}
NO = {"no", "false", "0", "n"}

# Internal heuristics (not external benchmarks); tune with the flags below.
FLOW_EFF_MIN = 25.0      # % - lean rule of thumb used in this skill
ERROR_MAX = 5.0          # % - matches the 95% first-pass-yield target in SKILL.md
DOMINANT_STEP_PCT = 25.0  # % of cycle time one step may take
OUTLIER_X = 2.0          # x the mean duration / wait
HANDOFF_SHARE = 0.30
MANUAL_SHARE = 0.60
NVA_SHARE = 0.30


def parse_steps(rows, header):
    steps, skipped = [], []
    has = lambda c: c in header
    missing_vals = defaultdict(int)
    for r in rows:
        try:
            dur = num(r["duration_min"])
        except ValueError:
            skipped.append(f"line {r['_line']}: duration_min '{r['duration_min']}' is not a non-negative number")
            continue
        if dur is None:
            skipped.append(f"line {r['_line']}: duration_min is blank")
            continue
        s = {"line": r["_line"], "step_id": r["step_id"], "step_name": r["step_name"] or f"step {r['step_id']}",
             "duration_min": dur, "owner": r.get("owner", "") if has("owner") else "",
             "type": (r.get("type", "").lower() if has("type") else ""),
             "automation": (r.get("automation", "").lower() if has("automation") else "")}
        for col in ("wait_time_min", "error_rate_pct"):
            val = None
            if has(col):
                try:
                    val = num(r[col])
                except ValueError:
                    val = None
                if val is None:
                    missing_vals[col] += 1
            s[col] = val
        va = None
        if has("value_add"):
            t = r["value_add"].lower()
            va = True if t in YES else False if t in NO else None
            if va is None:
                missing_vals["value_add"] += 1
        s["value_add"] = va
        if not s["owner"]:
            missing_vals["owner"] += 1 if has("owner") else 0
        steps.append(s)
    return steps, skipped, dict(missing_vals)


def analyze(steps, header, target):
    n = len(steps)
    dur_total = sum(s["duration_min"] for s in steps)
    wait_known = "wait_time_min" in header and all(s["wait_time_min"] is not None for s in steps)
    wait_total = sum(s["wait_time_min"] for s in steps) if wait_known else None
    cycle = dur_total + (wait_total or 0)
    va_known = "value_add" in header and all(s["value_add"] is not None for s in steps)
    va_time = sum(s["duration_min"] for s in steps if s["value_add"]) if va_known else None
    for s in steps:
        s["cycle_pct"] = round((s["duration_min"] + (s["wait_time_min"] or 0)) / cycle * 100, 1) if cycle else 0.0
    handoffs = []
    for a, b in zip(steps, steps[1:]):
        if (a["owner"] and b["owner"] and a["owner"] != b["owner"]) or b["type"] == "handoff":
            handoffs.append((a, b))
    manual = [s for s in steps if s["automation"] == "manual"] if "automation" in header else None
    return {
        "steps": n, "duration_min": round(dur_total, 1),
        "wait_min": round(wait_total, 1) if wait_known else None,
        "cycle_min": round(cycle, 1), "cycle_hours": round(cycle / 60, 2),
        "target_cycle_min": target,
        "cycle_gap_min": round(cycle - target, 1) if target is not None else None,
        "value_add_min": round(va_time, 1) if va_known else None,
        "process_efficiency_pct": round(va_time / dur_total * 100, 1) if va_known and dur_total else None,
        "flow_efficiency_pct": round(va_time / cycle * 100, 1) if va_known and wait_known and cycle else None,
        "handoffs": len(handoffs), "handoff_pairs": handoffs,
        "manual_steps": len(manual) if manual is not None else None,
        "unique_owners": len({s["owner"] for s in steps if s["owner"]}),
    }, wait_known, va_known


def q(s):
    """Quote a step as it appears in the input."""
    bits = [f"duration_min={s['duration_min']:g}"]
    if s["wait_time_min"] is not None:
        bits.append(f"wait_time_min={s['wait_time_min']:g}")
    if s["error_rate_pct"] is not None:
        bits.append(f"error_rate_pct={s['error_rate_pct']:g}")
    return f"line {s['line']}, step {s['step_id']} '{s['step_name']}' ({', '.join(bits)})"


def find_issues(steps, m, wait_known, va_known):
    f = []
    n = len(steps)
    avg_d = m["duration_min"] / n
    avg_w = (m["wait_min"] / n) if wait_known else None
    for s in steps:
        if n > 1 and s["duration_min"] > avg_d * OUTLIER_X:
            cap = avg_d * OUTLIER_X
            f.append({"rule": f"duration > {OUTLIER_X:g}x mean ({avg_d:.0f} min) [heuristic]", "quote": q(s),
                      "fix": f"Cut '{s['step_name']}' from {s['duration_min']:.0f} to <= {cap:.0f} min "
                             f"(split it, time-box it or automate part of it); saves {s['duration_min'] - cap:.0f} min/case. "
                             "Run a 5 Whys on this step first.",
                      "impact": s["duration_min"] - cap})
        if wait_known and n > 1 and s["wait_time_min"] > avg_w * OUTLIER_X and s["wait_time_min"] > 30:
            cap = avg_w * OUTLIER_X
            f.append({"rule": f"wait > {OUTLIER_X:g}x mean ({avg_w:.0f} min) and > 30 min [heuristic]", "quote": q(s),
                      "fix": f"Cap the queue before '{s['step_name']}' at {cap:.0f} min (WIP limit, pull trigger or "
                             f"named on-call); saves {s['wait_time_min'] - cap:.0f} min/case.",
                      "impact": s["wait_time_min"] - cap})
        e = s["error_rate_pct"]
        if e is not None and e > ERROR_MAX:
            rework = s["duration_min"] * (e - ERROR_MAX) / 100
            f.append({"rule": f"error rate > {ERROR_MAX:g}% (95% first-pass-yield target, SKILL.md)", "quote": q(s),
                      "fix": f"Add a check at the input of '{s['step_name']}' and bring errors from {e:g}% to <= {ERROR_MAX:g}%; "
                             f"removes about {rework:.1f} min of rework per case.",
                      "impact": rework})
        if s["cycle_pct"] > DOMINANT_STEP_PCT and n > 1:
            tot = s["duration_min"] + (s["wait_time_min"] or 0)
            new = (m["cycle_min"] - tot) / 3
            f.append({"rule": f"one step > {DOMINANT_STEP_PCT:g}% of cycle time [heuristic]", "quote": q(s) + f" = {s['cycle_pct']}% of cycle",
                      "fix": f"Bring '{s['step_name']}' from {tot:.0f} to <= {new:.0f} min total time "
                             f"so it falls to {DOMINANT_STEP_PCT:g}% of the cycle; saves {tot - new:.0f} min/case.",
                      "impact": tot - new})
    if m["flow_efficiency_pct"] is not None and m["flow_efficiency_pct"] < FLOW_EFF_MIN:
        top = sorted((s for s in steps if s["wait_time_min"]), key=lambda s: -s["wait_time_min"])[:3]
        names = ", ".join(f"'{s['step_name']}' ({s['wait_time_min']:.0f} min)" for s in top)
        f.append({"rule": f"flow efficiency < {FLOW_EFF_MIN:g}% [heuristic]",
                  "quote": f"value-add {m['value_add_min']:.0f} min of {m['cycle_min']:.0f} min cycle = {m['flow_efficiency_pct']}%",
                  "fix": f"Attack the longest waits first: {names}. Halving them lifts flow efficiency to about "
                         f"{m['value_add_min'] / (m['cycle_min'] - sum(s['wait_time_min'] for s in top) / 2) * 100:.1f}%.",
                  "impact": sum(s["wait_time_min"] for s in top) / 2})
    if n > 1 and m["handoffs"] > n * HANDOFF_SHARE:
        pairs = "; ".join(f"{a['owner'] or a['step_name']} -> {b['owner'] or b['step_name']}" for a, b in m["handoff_pairs"][:3])
        f.append({"rule": f"handoffs > {HANDOFF_SHARE:.0%} of steps [heuristic]",
                  "quote": f"{m['handoffs']} handoffs across {n} steps ({pairs})",
                  "fix": f"Merge adjacent steps across the first handoffs ({pairs}) under one owner; "
                         f"target <= {int(n * HANDOFF_SHARE)} handoffs.",
                  "impact": 0})
    if m["manual_steps"] is not None and m["manual_steps"] > n * MANUAL_SHARE:
        top = sorted((s for s in steps if s["automation"] == "manual"), key=lambda s: -s["duration_min"])[:2]
        names = ", ".join(f"'{s['step_name']}' ({s['duration_min']:.0f} min)" for s in top)
        f.append({"rule": f"manual steps > {MANUAL_SHARE:.0%} [heuristic]",
                  "quote": f"{m['manual_steps']}/{n} steps have automation=manual",
                  "fix": f"Automate the longest rule-based manual steps first: {names}.", "impact": 0})
    if va_known and m["duration_min"]:
        nva = m["duration_min"] - m["value_add_min"]
        if nva / m["duration_min"] > NVA_SHARE:
            lst = sorted((s for s in steps if s["value_add"] is False), key=lambda s: -s["duration_min"])[:3]
            names = ", ".join(f"'{s['step_name']}' ({s['duration_min']:.0f} min)" for s in lst)
            f.append({"rule": f"non-value-add > {NVA_SHARE:.0%} of processing time [heuristic]",
                      "quote": f"{nva:.0f} of {m['duration_min']:.0f} min processing time is value_add=no",
                      "fix": f"Eliminate or combine: {names}. Removing them saves up to {nva:.0f} min/case.", "impact": nva})
    if m["cycle_gap_min"] is not None and m["cycle_gap_min"] > 0:
        f.append({"rule": f"cycle time above --target-cycle {m['target_cycle_min']:g} min",
                  "quote": f"cycle {m['cycle_min']:.0f} min vs target {m['target_cycle_min']:g} min (+{m['cycle_gap_min']:.0f} min)",
                  "fix": f"Remove {m['cycle_gap_min']:.0f} min/case: the duration, wait and error findings above total "
                         f"{sum(x['impact'] for x in f):.0f} min/case.",
                  "impact": m["cycle_gap_min"]})
    return f


def artifact(steps):
    out = ["| # | Action | Owner | Duration (min) | Wait (min) | Value-add |", "|---|---|---|---|---|---|"]
    for s in steps:
        va = "" if s["value_add"] is None else ("yes" if s["value_add"] else "no")
        w = "" if s["wait_time_min"] is None else f"{s['wait_time_min']:g}"
        out.append(f"| {s['step_id']} | {s['step_name']} | {s['owner']} | {s['duration_min']:g} | {w} | {va} |")
    return "\n".join(out)


def render_text(path, m, steps, skipped, missing, findings, actions, art, verdict):
    L = [verdict, ""]
    L.append(f"Read {m['steps']} steps from {path}" + (f"; skipped {len(skipped)}" if skipped else ""))
    for s in skipped:
        L.append(f"  skipped {s}")
    for c, k in missing.items():
        L.append(f"  missing: {c} blank/invalid on {k} rows; metrics that need it were not computed")
    L.append("")
    L.append(f"Processing time {m['duration_min']:.0f} min | wait " + (f"{m['wait_min']:.0f} min" if m['wait_min'] is not None else "n/a (not provided)")
             + f" | cycle {m['cycle_min']:.0f} min ({m['cycle_hours']} h)")
    if m["target_cycle_min"] is not None:
        L.append(f"Target {m['target_cycle_min']:g} min, gap {m['cycle_gap_min']:+.0f} min")
    fe, pe = m["flow_efficiency_pct"], m["process_efficiency_pct"]
    L.append(f"Flow efficiency {f'{fe}%' if fe is not None else 'n/a'} | process efficiency {f'{pe}%' if pe is not None else 'n/a'} | "
             f"handoffs {m['handoffs']} | owners {m['unique_owners']}")
    L.append("")
    L.append("Findings:")
    if not findings:
        L.append("  none")
    for i, x in enumerate(findings, 1):
        L += [f"  {i}. {x['rule']}", f"     input: {x['quote']}", f"     fix:   {x['fix']}"]
    L.append("")
    L.append("Next actions (ranked by minutes saved):")
    for i, a in enumerate(actions, 1):
        L.append(f"  {i}. {a}")
    if not actions:
        L.append("  none")
    L += ["", "Process table (paste-ready):", art, ""]
    return "\n".join(L)


def main():
    p = OneLineParser(description="Analyze a business process from a CSV of steps.")
    p.add_argument("input", nargs="?", help="process steps CSV")
    p.add_argument("--file", "--input", dest="file", help="process steps CSV (same as positional)")
    p.add_argument("--target-cycle", type=float, default=None, help="target cycle time in minutes")
    add_format_args(p)
    a = p.parse_args()
    path = a.file or a.input
    if a.target_cycle is not None and (not math.isfinite(a.target_cycle) or a.target_cycle <= 0):
        fail("--target-cycle must be a finite number > 0")
    rows, header = read_csv(path, ["step_id", "step_name", "duration_min"], "process steps")
    steps, skipped, missing = parse_steps(rows, header)
    if not steps:
        fail(f"no usable step rows in {path} (duration_min must be a non-negative number)")
    m, wait_known, va_known = analyze(steps, header, a.target_cycle)
    if m["cycle_min"] <= 0:
        fail("total time is 0 minutes; duration_min has no positive values")
    findings = find_issues(steps, m, wait_known, va_known)
    actions = top_actions(findings)
    art = artifact(steps)
    verdict = verdict_line(findings)
    if want_json(a):
        summ = {k: v for k, v in m.items() if k != "handoff_pairs"}
        print_json({"verdict": verdict, "read": {"file": path, "steps": len(steps), "skipped": skipped, "missing": missing},
                    "summary": summ, "findings": [{k: v for k, v in x.items()} for x in findings],
                    "next_actions": actions, "artifact": {"process_table_markdown": art},
                    "steps": [{k: v for k, v in s.items()} for s in steps]})
    else:
        print(render_text(path, m, steps, skipped, missing, findings, actions, art, verdict))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
