#!/usr/bin/env python3
"""
Board Metrics Dashboard Generator - Generates formatted board-ready metrics dashboards.

Takes raw metric values and targets, calculates status (RAG), trends, and produces
a formatted dashboard suitable for board decks. Supports multiple output formats.
"""

import argparse
import csv
import io
import math
import json
import sys
from datetime import datetime


RAG_THRESHOLDS = {
    "higher_is_better": {"green": 0.95, "yellow": 0.85},
    "lower_is_better": {"green": 1.05, "yellow": 1.15},
    "exact": {"green": 0.02, "yellow": 0.05},
}


def calculate_rag(actual: float, target: float, direction: str = "higher_is_better") -> str:
    """Calculate RAG status based on actual vs target."""
    if target == 0:
        return "N/A"
    ratio = actual / target
    thresholds = RAG_THRESHOLDS.get(direction, RAG_THRESHOLDS["higher_is_better"])

    if direction == "higher_is_better":
        if ratio >= thresholds["green"]:
            return "G"
        elif ratio >= thresholds["yellow"]:
            return "Y"
        else:
            return "R"
    elif direction == "lower_is_better":
        if ratio <= thresholds["green"]:
            return "G"
        elif ratio <= thresholds["yellow"]:
            return "Y"
        else:
            return "R"
    else:
        deviation = abs(1 - ratio)
        if deviation <= thresholds["green"]:
            return "G"
        elif deviation <= thresholds["yellow"]:
            return "Y"
        else:
            return "R"


def calculate_trend(current: float, previous: float) -> str:
    """Determine trend direction."""
    if previous == 0:
        return "New"
    change = (current - previous) / abs(previous)
    if change > 0.02:
        return "Up"
    elif change < -0.02:
        return "Down"
    else:
        return "Flat"


def _num(value: float, max_dec: int = 2) -> str:
    """Trim trailing zeros but never round a non-zero value to zero (0.04 stays 0.04)."""
    text = f"{value:,.{max_dec}f}".rstrip("0").rstrip(".")
    if text in ("0", "-0") and value != 0:
        return f"{value:.3g}"
    return text


def format_value(value: float, fmt: str = "number") -> str:
    """Format a metric value for display."""
    if fmt == "currency":
        if abs(value) >= 1_000_000:
            return f"${_num(value / 1_000_000)}M"
        if abs(value) >= 1_000:
            return f"${_num(value / 1_000, 1)}K"
        return f"${_num(value)}"
    if fmt == "percent":
        return f"{_num(value)}%"
    if fmt == "ratio":
        return f"{_num(value)}x"
    if fmt == "months":
        return f"{_num(value, 1)} mo"
    if fmt == "integer":
        return f"{value:,.0f}"
    return _num(value)


FORMATS = ("number", "currency", "percent", "ratio", "months", "integer")
def generate_dashboard(metrics: list) -> dict:
    """Generate a complete metrics dashboard."""
    dashboard = {
                "metrics_count": len(metrics),
        "summary": {"green": 0, "yellow": 0, "red": 0, "na": 0},
        "metrics": [],
        "alerts": [],
        "notes": [],
        "recommendations": [],
    }

    for m in metrics:
        name = m["name"]
        actual = m["actual"]
        target = m["target"]
        previous = m["previous"]  # None when not supplied
        direction = m["direction"]
        fmt = m["format"]
        owner = m["owner"]

        rag = calculate_rag(actual, target, direction)
        trend = calculate_trend(actual, previous) if previous is not None else "n/a"
        if fmt == "percent" and 0 < abs(actual) <= 1 and 0 < abs(target) <= 1:
            dashboard["notes"].append(
                f"{name}: percent values {format_value(actual, fmt)} vs {format_value(target, fmt)} are shown as entered. "
                f"If {_num(actual)} means {_num(actual * 100)}%, enter {_num(actual * 100)} instead.")
        variance_pct = ((actual - target) / abs(target) * 100) if target != 0 else 0

        metric_result = {
            "name": name,
            "actual": actual,
            "actual_formatted": format_value(actual, fmt),
            "target": target,
            "target_formatted": format_value(target, fmt),
            "previous": previous,
            "previous_formatted": format_value(previous, fmt) if previous is not None else "n/a",
            "variance_pct": round(variance_pct, 1),
            "status": rag,
            "trend": trend,
            "owner": owner,
        }
        dashboard["metrics"].append(metric_result)

        # Update summary
        if rag == "G":
            dashboard["summary"]["green"] += 1
        elif rag == "Y":
            dashboard["summary"]["yellow"] += 1
        elif rag == "R":
            dashboard["summary"]["red"] += 1
        else:
            dashboard["summary"]["na"] += 1

        # Generate alerts for red metrics
        if rag == "R":
            dashboard["alerts"].append({
                "metric": name,
                "owner": owner,
                "message": f"{name} is {format_value(actual, fmt)} vs target {format_value(target, fmt)} ({variance_pct:+.1f}%)",
                "fix": f"{owner}: add a one-sentence cause for {name} and the dated action that closes the "
                       f"{format_value(abs(target - actual), fmt)} gap.",
            })

    s = dashboard["summary"]
    n = len(metrics)
    if n > 8:
        dashboard["alerts"].append({
            "metric": "(dashboard)", "owner": "COO",
            "message": f"{n} metrics shown; SKILL.md limit is 8.",
            "fix": "Drop the metrics the board has not asked about until 8 or fewer remain.", "kind": "count"})
    red_owners = sorted({a["owner"] for a in dashboard["alerts"] if a.get("kind") != "count"})
    if s["red"] >= 3:
        dashboard["recommendations"].append(
            f"{s['red']} metrics are red: hold an executive review before the board meeting.")
    if red_owners:
        dashboard["recommendations"].append(f"Collect variance explanations from: {', '.join(red_owners)}.")
    if s["green"] == n:
        dashboard["recommendations"].append("All metrics green: confirm the targets were set ambitiously.")
    if s["na"]:
        dashboard["recommendations"].append(
            f"{s['na']} metric(s) have a target of 0, so no status was computed: set a non-zero target.")
    dashboard["next_actions"] = [a["fix"] for a in dashboard["alerts"]][:3]
    dashboard["verdict"] = "PASS" if not dashboard["alerts"] else f"FIX {len(dashboard['alerts'])} issue(s)"
    return dashboard


def format_text(dashboard: dict) -> str:
    """Format dashboard as board-ready text."""
    lines = [
        f"Read {dashboard['metrics_count']} metric(s)",
        f"Summary: {dashboard['summary']['green']}G / {dashboard['summary']['yellow']}Y / "
        f"{dashboard['summary']['red']}R / {dashboard['summary']['na']} no-status",
        "",
        f"{'Metric':<22} {'Actual':>10} {'Target':>10} {'Prev':>10} {'Var%':>8} {'RAG':>4} {'Trend':<6} {'Owner':<8}",
        "-" * 78,
    ]
    for m in dashboard["metrics"]:
        lines.append(
            f"{m['name']:<22} {m['actual_formatted']:>10} {m['target_formatted']:>10} "
            f"{m['previous_formatted']:>10} {m['variance_pct']:>+7.1f}% {'[' + m['status'] + ']':>4} "
            f"{m['trend']:<6} {m['owner']:<8}"
        )
    if dashboard["alerts"]:
        lines.extend(["", "ALERTS:"])
        for a in dashboard["alerts"]:
            lines.append(f"  [R] {a['message']} (owner {a['owner']})")
            lines.append(f"      fix: {a['fix']}")
    if dashboard["notes"]:
        lines.extend(["", "NOTES:"] + [f"  - {n}" for n in dashboard["notes"]])
    if dashboard["recommendations"]:
        lines.extend(["", "ALSO:"] + [f"  -> {r}" for r in dashboard["recommendations"]])
    if dashboard["next_actions"]:
        lines.extend(["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(dashboard["next_actions"], 1)])
    lines.extend(["", dashboard["verdict"]])
    return "\n".join(lines)


def fail(msg: str):
    print(f"BLOCKED: {msg}")
    sys.exit(2)


def clean(rows, where: str) -> list:
    """Validate raw rows; exit 2 on anything unusable. No silent defaults for actual/target."""
    if not isinstance(rows, list) or not rows:
        fail(f"{where}: expected a non-empty list of metrics")
    out = []
    for i, r in enumerate(rows, 1):
        ref = f"{where} metric #{i}"
        if not isinstance(r, dict):
            fail(f"{ref} is not an object")
        name = str(r.get("name") or "").strip()
        if not name:
            fail(f"{ref} has no name")
        vals = {}
        for k in ("actual", "target", "previous"):
            raw = r.get(k)
            if raw is None or str(raw).strip() == "":
                if k == "previous":
                    vals[k] = None
                    continue
                fail(f"{ref} ({name}) is missing '{k}'")
            try:
                vals[k] = float(str(raw).replace(",", ""))
            except ValueError:
                fail(f"{ref} ({name}) has non-numeric {k}: {raw!r}")
            if not math.isfinite(vals[k]):
                fail(f"{ref} ({name}) has a non-finite {k}: {raw!r}; enter a real number")
        direction = (r.get("direction") or "higher_is_better").strip()
        if direction not in RAG_THRESHOLDS:
            fail(f"{ref} ({name}) has unknown direction {direction!r}; use {', '.join(RAG_THRESHOLDS)}")
        fmt = (r.get("format") or "number").strip()
        if fmt not in FORMATS:
            fail(f"{ref} ({name}) has unknown format {fmt!r}; use {', '.join(FORMATS)}")
        if vals["target"] == 0:
            fail(f"{ref} ({name}) has a target of 0, so no status can be computed; set a non-zero target")
        out.append({"name": name, **vals, "direction": direction, "format": fmt,
                    "owner": (r.get("owner") or "").strip() or "Unassigned"})
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Turn metric actuals and targets into a board dashboard with RAG status and trend. "
                    "RAG cut-offs (heuristic): higher_is_better G>=95% of target, Y>=85%; "
                    "lower_is_better G<=105%, Y<=115%; exact G within 2%, Y within 5%."
    )
    parser.add_argument("input_pos", nargs="?", metavar="input", help="JSON file (list or {\"metrics\": [...]})")
    parser.add_argument("--input", "-i", dest="input_opt", help="JSON file (list or {\"metrics\": [...]})")
    parser.add_argument("--csv", help="CSV with columns name,actual,target[,previous,direction,format,owner]")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()

    path = args.input_opt or args.input_pos
    if path and args.csv:
        fail("give either a JSON file or --csv, not both")
    src = path or args.csv
    if not src:
        fail("no input: give a JSON file or --csv (see --help)")
    try:
        with open(src, encoding="utf-8", newline="") as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError) as e:
        fail(f"cannot read {src}: {e}")
    if not raw.strip():
        fail(f"{src} is empty")
    if args.csv:
        try:
            reader = csv.DictReader(io.StringIO(raw))
            rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if k is not None}
                    for row in reader]
        except csv.Error as e:
            fail(f"{src} is not valid CSV: {e}")
        if not reader.fieldnames or not {"name", "actual", "target"} <= {(c or "").strip().lower() for c in reader.fieldnames}:
            fail(f"{src} needs header columns name,actual,target")
    else:
        try:
            rows = json.loads(raw)
        except ValueError as e:
            fail(f"{src} is not valid JSON: {e}")
        if isinstance(rows, dict):
            rows = rows.get("metrics")
    dashboard = generate_dashboard(clean(rows, src))

    if args.json or args.format == "json":
        print(json.dumps(dashboard, indent=2))
    else:
        print(format_text(dashboard))
    sys.exit(0 if not dashboard["alerts"] else 1)


if __name__ == "__main__":
    main()
