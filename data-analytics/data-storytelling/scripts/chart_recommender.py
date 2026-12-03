#!/usr/bin/env python3
"""
Chart recommender: pick chart types from the shape of your results, and flag bad choices in a chart spec.

Reads a results table (CSV or JSON), classifies every column (time, numeric, category), and
recommends a chart for each question the data can answer. With --spec it also checks the charts you
planned: pie with too many slices, dual axis, truncated bar axis, line over unordered categories,
3D effects, columns that do not exist. Limits come from references/chart-rules.json and can be
overridden with flags.

Usage:
    python3 chart_recommender.py results.csv
    python3 chart_recommender.py results.csv --spec charts.json --format json
    python3 chart_recommender.py results.csv --spec charts.json --max-pie-slices 6

Spec format: {"charts": [{"id": "c1", "type": "pie|bar|column|line|area|scatter|stacked_bar|histogram",
  "x": "column", "y": "column" or ["a", "b"], "y_axis": {"min": 0}, "y2": "column", "3d": false}]}

Exit codes: 0 no flagged chart (or no spec), 1 flagged chart, 2 unusable input (BLOCKED line on stderr).
"""

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any, Dict, List

from story_core import Table, Unusable, emit, finding, load_table, read_text, report, run

REF = Path(__file__).resolve().parent.parent / "references" / "chart-rules.json"
BARS = {"bar", "column", "stacked_bar", "stacked_column", "histogram"}


def load_rules() -> Dict[str, Any]:
    try:
        return json.loads(REF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise Unusable(f"chart rules file missing or invalid: {REF}")


def pearson(a: List[float], b: List[float]) -> float:
    ma, mb = statistics.mean(a), statistics.mean(b)
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b))
    return num / den if den else float("nan")


def recommend(t: Table, lim: Dict[str, int]) -> List[Dict[str, str]]:
    recs: List[Dict[str, str]] = []
    nums = [c for c in t.cols("numeric") if c != t.n_column()] or t.cols("numeric")
    times, cats, n = t.cols("time"), t.cols("category"), len(t.rows)
    med = {c: statistics.median([abs(v) for v in t.values(c) if v is not None] or [0]) for c in nums}
    if times and nums:
        x = times[0]
        if n < lim["line_min_points"]:
            recs.append({"chart": "column", "x": x, "y": ", ".join(nums), "why": f"only {n} time points; columns read better than a trend line (rule: internal heuristic, line_min_points = {lim['line_min_points']})"})
        else:
            big, small = max(med.values()), min(v for v in med.values() if v > 0) if any(v > 0 for v in med.values()) else 0
            if small and big / small > lim["scale_gap_ratio"]:
                recs.append({"chart": "line, one panel per measure (small multiples)", "x": x, "y": ", ".join(nums),
                             "why": f"typical values differ by {big / small:.0f}x across {', '.join(nums)}, so one axis flattens the small ones; do not fix it with a second axis"})
            else:
                recs.append({"chart": "line", "x": x, "y": ", ".join(nums), "why": f"{n} ordered time points, same scale: a line shows direction and turning points"})
        if cats:
            k = len({r.get(cats[0]) for r in t.rows})
            recs.append({"chart": "line per group" if k <= lim["max_line_series"] else "small multiples or highlight one line", "x": x, "y": nums[0],
                         "why": f"{k} groups in '{cats[0]}' (more than {lim['max_line_series']} lines is unreadable; internal heuristic)"})
    if cats and nums and not times:
        c, k = cats[0], len({r.get(cats[0]) for r in t.rows})
        longest = max((len(str(r.get(c))) for r in t.rows), default=0)
        vals = [v for v in t.values(nums[0]) if v is not None]
        shares = t.is_rate(nums[0]) and vals and 99 <= sum(vals) <= 101
        horizontal = k > lim["bar_horizontal_over"] or longest > lim["label_max_chars_vertical"]
        if k > lim["top_n_over"]:
            recs.append({"chart": "horizontal bar, top 10 plus 'Other'", "x": nums[0], "y": c, "why": f"{k} categories: too many to read; group the tail (internal heuristic, top_n_over = {lim['top_n_over']})"})
        else:
            recs.append({"chart": ("horizontal bar" if horizontal else "column") + ", sorted by value", "x": c, "y": nums[0],
                         "why": f"{k} categories compared on one measure; sort by value, start the axis at zero" + ("; labels or count call for horizontal bars" if horizontal else "")})
        if shares:
            recs.append({"chart": "100% stacked bar" + (" (a pie is acceptable at this slice count)" if k <= lim["pie_max_slices"] else ""), "x": c, "y": nums[0], "why": f"'{nums[0]}' sums to about 100: parts of one whole"})
        if len(cats) >= 2 and nums:
            recs.append({"chart": "heatmap table or grouped column", "x": f"{cats[0]} x {cats[1]}", "y": nums[0], "why": "two category columns and a measure"})
    if len(nums) >= 2:
        a, b = nums[0], nums[1]
        pair = [(x, y) for x, y in zip(t.values(a), t.values(b)) if x is not None and y is not None]
        if len(pair) >= 3 and not times:
            r = pearson([p[0] for p in pair], [p[1] for p in pair])
            recs.append({"chart": "scatter", "x": a, "y": b, "why": f"two measures over {len(pair)} points (r = {r:.2f}); a scatter shows the shape, and r alone does not say cause"})
    if len(nums) == 1 and not times and not cats and n >= lim["histogram_min_rows"]:
        recs.append({"chart": "histogram", "x": nums[0], "y": "count", "why": f"one measure over {n} rows: show its distribution"})
    if not recs:
        recs.append({"chart": "table", "x": "-", "y": ", ".join(nums), "why": "no pairing of columns suggests a chart; show the values"})
    return recs[:6]


def check_spec(t: Table, spec: Any, lim: Dict[str, int], flags: Dict[str, str]) -> List[Dict[str, str]]:
    charts = spec.get("charts") if isinstance(spec, dict) and "charts" in spec else [spec] if isinstance(spec, dict) and "type" in spec else None
    if not charts or not all(isinstance(c, dict) for c in charts):
        raise Unusable("chart spec must be an object with a 'charts' list (or one chart with a 'type')")
    out: List[Dict[str, str]] = []
    for i, ch in enumerate(charts, 1):
        cid, typ = str(ch.get("id", f"chart {i}")), str(ch.get("type", "")).lower()
        where = f"spec {cid}"
        quote = json.dumps({k: v for k, v in ch.items() if k in ("type", "x", "y", "y2", "y_axis", "secondary_axis", "3d")})
        ys = ch.get("y") if isinstance(ch.get("y"), list) else [ch.get("y")] if ch.get("y") else []
        for col in [ch.get("x"), ch.get("y2")] + ys:
            if col and col not in t.columns:
                out.append(finding("unknown-column", where, quote, f"column '{col}' is not in the results file", "the results file's header",
                                   f"Use one of: {', '.join(t.columns)}."))
        x = ch.get("x") if ch.get("x") in t.columns else None
        if typ == "pie":
            slices = len({str(r.get(x)) for r in t.rows}) if x else int(ch.get("slices", 0) or 0)
            if slices > lim["pie_max_slices"]:
                out.append(finding("pie-too-many-slices", where, quote, f"{slices} slices (limit {lim['pie_max_slices']})", "internal heuristic: " + flags["pie-too-many-slices"],
                                   f"Use a sorted horizontal bar chart of '{x or 'the categories'}', or keep the top {lim['pie_max_slices'] - 1} and group the rest as 'Other'."))
            if ys and ys[0] in t.columns and any(v < 0 for v in t.values(ys[0]) if v is not None):
                out.append(finding("pie-negative-or-not-parts", where, quote, f"'{ys[0]}' contains negative values", flags["pie-negative-or-not-parts"], "Use a bar chart; a pie cannot show negative values."))
        if ch.get("y2") or ch.get("secondary_axis") or ch.get("dual_axis") or (isinstance(ch.get("y_axes"), list) and len(ch["y_axes"]) > 1):
            out.append(finding("dual-axis", where, quote, "the chart uses a second y axis", "internal heuristic: " + flags["dual-axis"],
                               "Split into two panels that share the x axis, or index both series to 100 at the first period and plot them on one axis."))
        axis = ch.get("y_axis") or ch.get("axis") or {}
        lo = axis.get("min") if isinstance(axis, dict) else None
        if typ in BARS and isinstance(lo, (int, float)) and lo > 0:
            out.append(finding("truncated-bar-axis", where, quote, f"the {typ} chart's value axis starts at {lo}, not 0", flags["truncated-bar-axis"],
                               "Set y_axis.min to 0, or switch to a dot plot or line if the interesting range does not include zero."))
        if typ in ("line", "area") and x and t.kind[x] == "category":
            out.append(finding("line-on-categories", where, quote, f"'{x}' holds unordered categories ({len({str(r.get(x)) for r in t.rows})} values) but a {typ} connects them", "internal heuristic: " + flags["line-on-categories"],
                               f"Use a sorted bar chart of '{x}'."))
        if ch.get("3d") or ch.get("three_d"):
            out.append(finding("3d-effect", where, quote, "the chart is drawn in 3D", "internal heuristic: " + flags["3d-effect"], "Turn the 3D effect off."))
    return out


def sections(rep: Dict[str, Any]) -> List[str]:
    out = ["", "Recommended charts:"]
    for i, r in enumerate(rep["recommendations"], 1):
        out.append(f"  {i}. {r['chart']}: x = {r['x']}, y = {r['y']}")
        out.append(f"     why: {r['why']}")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Recommend chart types from your data's shape and flag bad choices in a chart spec.",
                                 epilog="Exit codes: 0 clean, 1 flagged chart, 2 unusable input.")
    ap.add_argument("data", help="results file (CSV or JSON)")
    ap.add_argument("--spec", help="JSON file describing the charts you plan to draw")
    ap.add_argument("--max-pie-slices", type=int, help="override the pie slice limit (default from references/chart-rules.json)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    a = ap.parse_args()
    ref = load_rules()
    lim = {k: v["value"] for k, v in ref["rules"].items()}
    if a.max_pie_slices is not None:
        if a.max_pie_slices < 2:
            raise Unusable("--max-pie-slices must be 2 or more")
        lim["pie_max_slices"] = a.max_pie_slices
    t = load_table(a.data)
    recs = recommend(t, lim)
    findings: List[Dict[str, str]] = []
    if a.spec:
        try:
            spec = json.loads(read_text(a.spec, "chart spec"))
        except json.JSONDecodeError as exc:
            raise Unusable(f"{a.spec} is not valid JSON: line {exc.lineno} col {exc.colno}")
        findings = check_spec(t, spec, lim, ref["flags"])
    kinds = {f["rule"] for f in findings}
    actions = []
    if kinds & {"dual-axis", "truncated-bar-axis"}:
        actions.append("Fix the axes first: remove the second y axis and start bar axes at zero; both change what the chart seems to say.")
    if kinds & {"pie-too-many-slices", "line-on-categories", "pie-negative-or-not-parts", "unknown-column"}:
        actions.append("Swap the chart type or column named in each finding for the recommended chart below.")
    if not a.spec:
        actions.append("Write the charts you plan as a spec and re-run with --spec to have them checked.")
    read = f"{t.summary()}; spec: {a.spec or 'none given (recommendations only)'}"
    return emit(report("chart_recommender", read, findings, actions, {"recommendations": recs, "limits": lim, "rules_note": ref["note"]}), a.format, sections)


if __name__ == "__main__":
    run(main)
