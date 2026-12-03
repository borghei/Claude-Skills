#!/usr/bin/env python3
"""Company Scorecard Builder - weekly scorecard with RAG status, trends and IDS issues.

Reads a JSON file (or stdin with "-i -"). Nothing is assumed: a metric with no
numeric current value is reported as unreadable, never scored as zero.

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

# Heuristic RAG bands (internal, from the EOS-style weekly scorecard practice; not a benchmark).
HIGHER_GREEN, HIGHER_YELLOW = 0.95, 0.85
LOWER_GREEN, LOWER_YELLOW = 1.05, 1.15
BAND_GREEN, BAND_YELLOW = 0.05, 0.10
MIN_METRICS, MAX_METRICS = 5, 15  # EOS scorecard rule of thumb: 5-15 weekly metrics
CHRONIC_WEEKS = 3  # heuristic

DEMO = {
    "metrics": [
        {"name": "New MRR", "owner": "CRO", "target": 50000, "current": 43000, "previous": 47000, "direction": "higher_is_better", "consecutive_weeks_red": 1},
        {"name": "Critical Bugs", "owner": "CTO", "target": 0, "current": 2, "previous": 1, "direction": "lower_is_better"},
        {"name": "Runway (mo)", "owner": "CFO", "target": 18, "current": 16, "previous": 17, "direction": "higher_is_better"},
        {"name": "Active Users", "owner": "CPO", "target": 2000, "current": 2150, "previous": 2050},
        {"name": "Deployments/wk", "owner": "CTO", "target": 3, "current": 3, "previous": 3},
    ],
    "rocks": [{"description": "Hire 3 senior engineers", "owner": "CTO", "status": "off_track", "due_date": "2026-04-15"}],
}


def die(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8-sig").read()
    except (OSError, UnicodeDecodeError) as exc:
        die(f"cannot read {path}: {exc}")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        die(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict):
        die("top level must be a JSON object with a 'metrics' list")
    return data


def rag(direction, target, current):
    """Return (status, green_threshold_value, reason)."""
    if direction == "higher_is_better":
        if target <= 0:
            return "N/A", None, "target must be > 0 for higher_is_better"
        r = current / target
        return ("G" if r >= HIGHER_GREEN else "Y" if r >= HIGHER_YELLOW else "R"), target * HIGHER_GREEN, ""
    if direction == "lower_is_better":
        if target == 0:
            return ("G" if current <= 0 else "R"), 0, ""
        if target < 0:
            return "N/A", None, "negative target not supported for lower_is_better"
        r = current / target
        return ("G" if r <= LOWER_GREEN else "Y" if r <= LOWER_YELLOW else "R"), target * LOWER_GREEN, ""
    if target == 0:
        return "N/A", None, "target must be non-zero for on_target"
    d = abs(current - target) / abs(target)
    return ("G" if d < BAND_GREEN else "Y" if d < BAND_YELLOW else "R"), target, ""


def build(data):
    metrics = data.get("metrics")
    if not isinstance(metrics, list) or not metrics:
        die("input has no 'metrics' list (need at least one metric with name, target, current)")
    out = {"metrics_read": 0, "metrics_unreadable": [], "summary": {"green": 0, "yellow": 0, "red": 0, "na": 0},
           "scorecard": [], "rocks": [], "findings": [], "next_actions": []}
    f = out["findings"]
    for i, m in enumerate(metrics, 1):
        if not isinstance(m, dict) or not m.get("name") or not num(m.get("target")) or not num(m.get("current")):
            label = json.dumps(m)[:80]
            out["metrics_unreadable"].append(label)
            f.append({"rule": "unreadable-metric", "quote": label, "threshold": "needs name, numeric target, numeric current",
                      "fix": f"metric #{i}: add \"name\", \"target\" (number) and \"current\" (number); it was not scored"})
            continue
        direction = m.get("direction", "higher_is_better")
        if direction not in ("higher_is_better", "lower_is_better", "on_target"):
            f.append({"rule": "bad-direction", "quote": f"{m['name']}: direction={direction!r}", "threshold": "higher_is_better | lower_is_better | on_target",
                      "fix": f"set direction for '{m['name']}' to one of the three allowed values"})
            continue
        out["metrics_read"] += 1
        name, owner, target, cur = m["name"], m.get("owner") or "", m["target"], m["current"]
        prev = m.get("previous") if num(m.get("previous")) else None
        status, green_at, why = rag(direction, target, cur)
        if prev is None:
            trend = "n/a"
        elif cur == prev:
            trend = "flat"
        else:
            up = cur > prev
            trend = "improving" if up == (direction != "lower_is_better") else "declining"
        weeks = m.get("consecutive_weeks_red", 0) if num(m.get("consecutive_weeks_red")) else 0
        weeks = int(weeks) + (1 if status == "R" else 0)
        out["scorecard"].append({"name": name, "owner": owner or None, "target": target, "current": cur, "previous": prev,
                                 "direction": direction, "status": status, "trend": trend, "weeks_red": weeks})
        key = {"G": "green", "Y": "yellow", "R": "red", "N/A": "na"}[status]
        out["summary"][key] += 1
        if not owner:
            f.append({"rule": "no-owner", "quote": f"{name}: owner missing", "threshold": "every metric has one owner",
                      "fix": f"assign one named owner to '{name}'"})
        if status == "N/A":
            f.append({"rule": "unscorable-target", "quote": f"{name}: target={target}", "threshold": why,
                      "fix": f"set a valid target for '{name}'"})
        elif status == "R":
            if direction == "higher_is_better":
                gap = f"needs >= {green_at:g} to be green (now {cur:g}, target {target:g})"
            elif direction == "lower_is_better":
                gap = f"needs <= {green_at:g} to be green (now {cur:g}, target {target:g})"
            else:
                gap = f"needs to be within {BAND_GREEN:.0%} of {target:g} (now {cur:g})"
            f.append({"rule": "red-metric", "quote": f"{name}: current {cur:g} vs target {target:g}", "threshold": f"RAG bands are an internal heuristic; {gap}",
                      "fix": f"IDENTIFY: {name} ({owner or 'no owner'}) {gap}. Put it on the L10 issues list and agree one owner action with a date."})
        if status == "R" and weeks >= CHRONIC_WEEKS:
            f.append({"rule": "chronic-red", "quote": f"{name}: red {weeks} weeks running", "threshold": f">= {CHRONIC_WEEKS} weeks (heuristic)",
                      "fix": f"decide this week: change the target for '{name}' to a value you will defend, or replace the plan"})
    n = out["metrics_read"]
    if n == 0:
        die("no metric could be read; each needs name, numeric target and numeric current")
    if n > MAX_METRICS:
        f.append({"rule": "too-many-metrics", "quote": f"{n} metrics", "threshold": f"max {MAX_METRICS} (EOS scorecard guideline)",
                  "fix": f"drop {n - MAX_METRICS} metrics that are always green or have no owner"})
    elif n < MIN_METRICS:
        f.append({"rule": "too-few-metrics", "quote": f"{n} metrics", "threshold": f"min {MIN_METRICS} (EOS scorecard guideline)",
                  "fix": f"add {MIN_METRICS - n} weekly leading metric(s) covering sales, delivery, cash or people not yet shown"})
    rocks = data.get("rocks", [])
    for r in rocks if isinstance(rocks, list) else []:
        if not isinstance(r, dict):
            continue
        st = r.get("status")
        out["rocks"].append({"description": r.get("description", ""), "owner": r.get("owner", ""), "status": st, "due": r.get("due_date", "")})
        if st == "off_track":
            f.append({"rule": "rock-off-track", "quote": f"{r.get('description','')} ({r.get('owner','')})", "threshold": "rocks are on track or complete",
                      "fix": f"discuss '{r.get('description','')}' in IDS; either name the blocker owner or re-scope before {r.get('due_date') or 'quarter end'}"})
    reds = [x for x in out["scorecard"] if x["status"] == "R"]
    acts = []
    chronic = [x for x in reds if x["weeks_red"] >= CHRONIC_WEEKS]
    if chronic:
        acts.append(f"Resolve chronic red metric(s) this week: {', '.join(x['name'] for x in chronic)}")
    if reds:
        acts.append(f"IDS the {len(reds)} red metric(s): {', '.join(x['name'] for x in reds[:3])}")
    if any(x["rule"] in ("too-many-metrics", "too-few-metrics") for x in f):
        acts.append("Bring the scorecard to 5-15 metrics")
    out["next_actions"] = acts[:3]
    return out


def text(res):
    s = res["summary"]
    L = [f"WEEKLY SCORECARD  read {res['metrics_read']} metric(s), skipped {len(res['metrics_unreadable'])}",
         f"{s['green']}G / {s['yellow']}Y / {s['red']}R / {s['na']} n/a", "",
         f"{'Metric':<22} {'Owner':<10} {'Current':>10} {'Target':>10} RAG  Trend"]
    for m in res["scorecard"]:
        L.append(f"{m['name'][:22]:<22} {(m['owner'] or '-')[:10]:<10} {m['current']:>10g} {m['target']:>10g} [{m['status']}] {m['trend']}")
    if res["findings"]:
        L += ["", "FINDINGS"]
        for x in res["findings"]:
            L += [f"  [{x['rule']}] {x['quote']}  ({x['threshold']})", f"      fix: {x['fix']}"]
    if res["next_actions"]:
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    L += ["", f"FIX {len(res['findings'])} issue(s)" if res["findings"] else "PASS"]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Build a weekly company scorecard from JSON. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("--input", "-i", help="JSON file ('-' for stdin) with 'metrics' (name, owner, target, current, previous, direction, consecutive_weeks_red) and optional 'rocks'")
    ap.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA instead of a file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args()
    if a.demo:
        data = DEMO
    elif a.input:
        data = load(a.input)
    else:
        die("give --input FILE (or --demo for labelled sample data)")
    res = build(data)
    if a.demo:
        res["demo"] = True
    if a.format == "json" or a.json:
        print(json.dumps(res, indent=2))
    else:
        print(("DEMO DATA\n" if a.demo else "") + text(res))
    sys.exit(1 if res["findings"] else 0)


if __name__ == "__main__":
    main()
