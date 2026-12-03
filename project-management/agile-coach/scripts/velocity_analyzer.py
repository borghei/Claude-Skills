#!/usr/bin/env python3
"""Velocity Analyzer - sprint history -> findings, fixes and a forecast range.

Usage:
    python3 velocity_analyzer.py sprints.json [--forecast 3] [--format text|json]
    python3 velocity_analyzer.py --sprints sprints.json      (legacy flag, same thing)
    python3 velocity_analyzer.py --example                   (prints the input shape)

Input: {"team": "...", "sprints": [{"name": "...", "committed_points": n, "completed_points": n}, ...]}
At least 3 sprints. Exit: 0 no findings, 1 findings, 2 unusable input.
All thresholds are internal heuristics, not published benchmarks.
"""

import argparse
import json
import math
import sys

MIN_SPRINTS = 3
# Heuristic thresholds (internal, not from a published source)
CV_LIMIT = 30.0          # coefficient of variation above this = unstable
RELIABILITY_LOW = 80.0   # avg completed/committed below this = overcommitting
RELIABILITY_HIGH = 120.0  # above this = padding the commitment
TREND_LIMIT = 10.0       # % change recent vs earlier


class InputError(Exception):
    pass


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    return data


def validate(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with 'sprints'")
    sprints = data.get("sprints")
    if not isinstance(sprints, list) or not sprints:
        raise InputError("'sprints' must be a non-empty list")
    if len(sprints) < MIN_SPRINTS:
        raise InputError(f"need at least {MIN_SPRINTS} sprints, got {len(sprints)}")
    rows = []
    for i, s in enumerate(sprints):
        if not isinstance(s, dict):
            raise InputError(f"sprint {i + 1} is not an object")
        name = str(s.get("name") or f"Sprint {i + 1}")
        done = s.get("completed_points")
        if not num(done) or done < 0:
            raise InputError(f"sprint '{name}': 'completed_points' must be a number >= 0, got {done!r}")
        com = s.get("committed_points")
        if com is not None and (not num(com) or com < 0):
            raise InputError(f"sprint '{name}': 'committed_points' must be a number >= 0, got {com!r}")
        rows.append({"name": name, "committed": com, "completed": done})
    return str(data.get("team") or "unnamed team"), rows


def stats(vals):
    n = len(vals)
    mean = sum(vals) / n
    s = sorted(vals)
    median = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    sd = math.sqrt(sum((x - mean) ** 2 for x in vals) / n)
    return {"mean": round(mean, 1), "median": round(median, 1), "std_dev": round(sd, 1),
            "min": min(vals), "max": max(vals), "count": n}


def analyze(team, rows, horizon):
    vel = [r["completed"] for r in rows]
    st = stats(vel)
    findings = []

    paired = [r for r in rows if r["committed"]]
    skipped = len(rows) - len(paired)
    reliability = None
    if paired:
        reliability = round(sum(min(r["completed"] / r["committed"], 1.5) for r in paired) / len(paired) * 100, 1)
        worst = min(paired, key=lambda r: r["completed"] / r["committed"])
        if reliability < RELIABILITY_LOW:
            findings.append({
                "rule": f"commitment reliability < {RELIABILITY_LOW:.0f}% (heuristic)",
                "evidence": f"average {reliability}% over {len(paired)} sprints; worst: {worst['name']} "
                            f"committed {worst['committed']}, completed {worst['completed']}",
                "fix": f"Commit to the median velocity ({st['median']} points) next sprint instead of the "
                       f"recent commitments; add stories only after the sprint goal is safe."})
        elif reliability > RELIABILITY_HIGH:
            findings.append({
                "rule": f"commitment reliability > {RELIABILITY_HIGH:.0f}% (heuristic)",
                "evidence": f"average {reliability}%: the team finishes far more than it commits",
                "fix": f"Raise the commitment toward the median velocity ({st['median']} points)."})

    cv = round(st["std_dev"] / st["mean"] * 100, 1) if st["mean"] > 0 else None
    if st["mean"] == 0:
        findings.append({"rule": "velocity is zero in every sprint",
                         "evidence": f"completed_points = {vel}",
                         "fix": "Check that completed points are recorded for done work; velocity cannot be forecast from zeros."})
    elif cv > CV_LIMIT:
        lo = min(rows, key=lambda r: r["completed"])
        hi = max(rows, key=lambda r: r["completed"])
        findings.append({
            "rule": f"coefficient of variation > {CV_LIMIT:.0f}% (heuristic)",
            "evidence": f"CV {cv}%: {lo['name']} completed {lo['completed']}, {hi['name']} completed {hi['completed']}",
            "fix": f"Forecast with the range, not the mean; ask the team what happened in {lo['name']} "
                   f"and add it to the next retro."})

    recent = vel[-3:]
    earlier = vel[-6:-3] if len(vel) >= 6 else vel[:-3]
    trend = None
    if earlier:
        e_avg = sum(earlier) / len(earlier)
        r_avg = sum(recent) / len(recent)
        if e_avg > 0:
            trend = round((r_avg - e_avg) / e_avg * 100, 1)
            if trend < -TREND_LIMIT:
                findings.append({
                    "rule": f"recent velocity down more than {TREND_LIMIT:.0f}% (heuristic)",
                    "evidence": f"last {len(recent)} sprints average {r_avg:.1f} vs {e_avg:.1f} before ({trend:+.1f}%)",
                    "fix": f"Plan the next sprint at the recent average ({r_avg:.0f} points) and "
                           f"investigate capacity, carry-over and unplanned work."})

    rs = stats(recent)
    forecast = {
        "basis": f"last {len(recent)} sprints, mean +/- 1 standard deviation (heuristic)",
        "sprints_ahead": horizon,
        "conservative_per_sprint": round(max(rs["mean"] - rs["std_dev"], 0)),
        "expected_per_sprint": round(rs["mean"]),
        "optimistic_per_sprint": round(rs["mean"] + rs["std_dev"]),
    }
    forecast["conservative_total"] = forecast["conservative_per_sprint"] * horizon
    forecast["expected_total"] = forecast["expected_per_sprint"] * horizon
    forecast["optimistic_total"] = forecast["optimistic_per_sprint"] * horizon

    return {
        "team": team, "verdict": "FIX" if findings else "PASS",
        "read": {"sprints": len(rows), "sprints_without_commitment": skipped},
        "statistics": stats(vel), "commitment_reliability_pct": reliability,
        "trend_pct": trend, "coefficient_of_variation_pct": cv,
        "findings": findings, "forecast": forecast,
        "next_actions": [f["fix"] for f in findings[:3]],
        "sprints": [dict(r, reliability_pct=(round(r["completed"] / r["committed"] * 100, 1) if r["committed"] else None))
                    for r in rows],
    }


def render(r):
    out = [f"Velocity analysis: {r['team']}",
           f"Read: {r['read']['sprints']} sprints"
           + (f" ({r['read']['sprints_without_commitment']} without a commitment figure, left out of reliability)"
              if r['read']['sprints_without_commitment'] else ""), ""]
    s = r["statistics"]
    out.append(f"Velocity: mean {s['mean']}, median {s['median']}, std dev {s['std_dev']}, range {s['min']}-{s['max']}")
    out.append("Commitment reliability: " + (f"{r['commitment_reliability_pct']}%" if r['commitment_reliability_pct'] is not None else "n/a (no commitments given)"))
    out.append("Trend: " + (f"{r['trend_pct']:+.1f}%" if r['trend_pct'] is not None else "n/a (fewer than 4 sprints)"))
    out.append("")
    out.append("| Sprint | Committed | Completed | Reliability |")
    out.append("|---|---|---|---|")
    for sp in r["sprints"]:
        rel = f"{sp['reliability_pct']:.0f}%" if sp["reliability_pct"] is not None else "n/a"
        out.append(f"| {sp['name']} | {sp['committed'] if sp['committed'] is not None else 'n/a'} | {sp['completed']} | {rel} |")
    f = r["forecast"]
    out += ["", f"Forecast, next {f['sprints_ahead']} sprints ({f['basis']}):",
            "| | Per sprint | Total |", "|---|---|---|",
            f"| Conservative | {f['conservative_per_sprint']} | {f['conservative_total']} |",
            f"| Expected | {f['expected_per_sprint']} | {f['expected_total']} |",
            f"| Optimistic | {f['optimistic_per_sprint']} | {f['optimistic_total']} |", ""]
    for i, x in enumerate(r["findings"], 1):
        out += [f"FINDING {i}: {x['rule']}", f"  Input: {x['evidence']}", f"  Fix: {x['fix']}"]
    if r["findings"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out.append("")
    out.append(f"FIX {len(r['findings'])} issue(s)" if r["findings"] else "PASS: no velocity findings")
    return "\n".join(out)


EXAMPLE = {"team": "Team Alpha", "sprints": [
    {"name": "Sprint 1", "committed_points": 30, "completed_points": 28},
    {"name": "Sprint 2", "committed_points": 30, "completed_points": 31},
    {"name": "Sprint 3", "committed_points": 32, "completed_points": 30}]}


def main():
    p = argparse.ArgumentParser(description="Analyze sprint velocity and forecast a range. Exit 0 clean, 1 findings, 2 bad input.")
    p.add_argument("input", nargs="?", help="sprint history JSON file")
    p.add_argument("--sprints", dest="legacy", help="same as the positional file (legacy)")
    p.add_argument("--input", dest="opt_input", help="same as the positional file")
    p.add_argument("--forecast", type=int, default=3, help="sprints to forecast (default 3)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.input or a.opt_input or a.legacy
    try:
        if not path:
            raise InputError("no input file given (see --help, --example shows the shape)")
        if a.forecast < 1:
            raise InputError("--forecast must be at least 1")
        team, rows = validate(load(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res = analyze(team, rows, a.forecast)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
