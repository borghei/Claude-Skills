#!/usr/bin/env python3
"""Review a finished dashboard spec for the mistakes that make dashboards ignored or misleading.

Complements dashboard_spec_generator.py: the generator lays out a NEW dashboard from KPI
definitions; this reviews an EXISTING dashboard spec (what each tile shows and how).

Usage:
    python3 dashboard_reviewer.py dashboard.json
    python3 dashboard_reviewer.py dashboard.json --format json --max-tiles 8

Spec format (JSON object):
    title, audience, decision            (what the dashboard is for; audience and decision are required to pass)
    tiles: list of objects with
        metric (required), definition, chart_type, has_target (bool), comparison_period,
        filters (list), refresh, and optional chart facts: slices (int, for pie/donut),
        dual_axis (bool), three_d (bool), axis_starts_at_zero (bool, for bar/column)

Exit codes: 0 PASS, 1 findings, 2 unusable input (one line on stderr).
Rules are internal heuristics (no published standard sets these limits) unless a finding says otherwise.
"""

import argparse
import json
import os
import re
import sys

MAX_TILES = 8          # internal heuristic: SKILL.md guidance of 5-8 visuals per page
MAX_PIE_SLICES = 5     # internal heuristic: slices beyond ~5 cannot be compared by angle
PIE = ("pie", "donut", "doughnut")
BAR = ("bar", "column")


def _issue(tile, rule, problem, fix, sev="high"):
    return {"tile": tile, "rule": rule, "severity": sev, "problem": problem, "fix": fix,
            "basis": "internal heuristic"}


def _s(v):
    return v.strip() if isinstance(v, str) else ""


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s.lower())).strip()


def review(spec, max_tiles=MAX_TILES):
    tiles = spec["tiles"]
    issues, notes = [], []
    if not _s(spec.get("audience")):
        issues.append(_issue("dashboard", "NO_AUDIENCE", "no audience stated",
                             'add "audience": "<who opens this, e.g. regional sales managers>"'))
    if not _s(spec.get("decision")):
        issues.append(_issue("dashboard", "NO_DECISION", "no decision or question stated",
                             'add "decision": "<the call this dashboard supports, e.g. reassign pipeline coverage weekly>"'))
    if len(tiles) > max_tiles:
        extra = [_s(t.get("metric")) or "?" for t in tiles[max_tiles:]]
        issues.append(_issue("dashboard", "KPI_OVERLOAD",
                             f"{len(tiles)} tiles (limit {max_tiles}); beyond the limit: {', '.join(extra[:4])}",
                             f"cut to {max_tiles} or move {', '.join(extra[:3])} to a drill-down page"))
    defs = {}
    no_refresh = []
    for i, t in enumerate(tiles, 1):
        m = _s(t.get("metric"))
        label = f"tile {i} '{m}'" if m else f"tile {i}"
        if not m:
            issues.append(_issue(label, "NO_METRIC_NAME", "tile has no metric name", 'add "metric": "<name>"'))
        d = _s(t.get("definition"))
        if not d:
            issues.append(_issue(label, "NO_DEFINITION", "no definition",
                                 'add "definition": "<formula, source and exclusions>"'))
        elif m:
            defs.setdefault(_norm(m), []).append((i, m, d))
        ht = t.get("has_target")
        if ht is None:
            notes.append(f"{label}: has_target not stated, target check skipped")
        elif not isinstance(ht, bool):
            notes.append(f"{label}: has_target is {ht!r}, not true/false, target check skipped")
        elif ht is False:
            issues.append(_issue(label, "NO_TARGET", "has_target is false: the number has nothing to be judged against",
                                 'set a target and "has_target": true, or label the tile context-only', "medium"))
        if not _s(t.get("comparison_period")):
            issues.append(_issue(label, "NO_COMPARISON",
                                 "no comparison period" + (" (" + repr(t.get("comparison_period")) + ")" if "comparison_period" in t else " (field missing)"),
                                 'add "comparison_period": "vs prior month" (or YoY / vs target)', "medium"))
        if not _s(t.get("refresh")) and not _s(spec.get("refresh")):
            no_refresh.append(i)
        ct = _s(t.get("chart_type")).lower()
        if not ct:
            notes.append(f"{label}: chart_type not stated, chart checks skipped")
            continue
        slices = t.get("slices")
        if any(p in ct for p in PIE):
            if isinstance(slices, int) and not isinstance(slices, bool):
                if slices > MAX_PIE_SLICES:
                    issues.append(_issue(label, "PIE_TOO_MANY_SLICES",
                                         f"{ct} with {slices} slices (limit {MAX_PIE_SLICES})",
                                         "switch to a sorted horizontal bar chart"))
            else:
                why = "without a 'slices' count" if slices is None else f"with a non-integer 'slices' ({slices!r})"
                notes.append(f"{label}: {ct} {why}, slice limit not checked")
        if t.get("dual_axis") is True or "dual" in ct:
            issues.append(_issue(label, "DUAL_AXIS", f"dual-axis chart ({ct}); the two scales can be tuned to imply a link",
                                 "split into two charts sharing the time axis, or index both series to 100"))
        if t.get("three_d") is True or "3d" in ct or "3-d" in ct:
            issues.append(_issue(label, "THREE_D", f"3D chart ({ct}) distorts the values it encodes",
                                 "use the 2D version of the same chart"))
        if any(b in ct for b in BAR):
            z = t.get("axis_starts_at_zero")
            if z is False:
                issues.append(_issue(label, "TRUNCATED_BAR_AXIS", f"{ct} chart axis does not start at zero",
                                     "start the value axis at 0, or use a line or dot chart if the range matters"))
            elif z is None:
                notes.append(f"{label}: axis_starts_at_zero not stated for a {ct} chart, truncation not checked")
    if no_refresh:
        issues.append(_issue("dashboard", "NO_REFRESH",
                             f"no refresh cadence on tile(s) {', '.join(map(str, no_refresh))} or on the dashboard",
                             'add a dashboard-level "refresh": "daily 06:00" so readers know how old the numbers are', "low"))
    for key, rows in defs.items():
        if len(rows) > 1 and len({_norm(r[2]) for r in rows}) > 1:
            where = "; ".join(f"tile {i} says {d!r}" for i, _, d in rows)
            issues.append(_issue(f"tiles {', '.join(str(r[0]) for r in rows)}", "DUPLICATE_METRIC_DIFFERENT_DEFINITION",
                                 f"'{rows[0][1]}' appears {len(rows)} times with different definitions: {where}",
                                 f"keep one definition of '{rows[0][1]}' in the semantic layer and point every tile at it, "
                                 "or rename the variants"))
    rank = {"high": 0, "medium": 1, "low": 2}
    issues.sort(key=lambda x: rank[x["severity"]])
    acts = []
    for x in issues:
        a = f"{x['tile']}: {x['fix']}"
        if a not in acts:
            acts.append(a)
    return {"title": _s(spec.get("title")) or "(untitled)", "tiles_read": len(tiles), "issues": issues,
            "notes": notes, "next_actions": acts[:3],
            "verdict": "PASS" if not issues else f"FIX {len(issues)} issue(s)"}


def load(path):
    if not os.path.isfile(path):
        raise ValueError(f"file not found: {path}")
    try:
        with open(path, encoding="utf-8") as f:
            spec = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"cannot read {path} as JSON: {e}")
    if not isinstance(spec, dict):
        raise ValueError("dashboard spec must be a JSON object with a 'tiles' list")
    tiles = spec.get("tiles")
    if not isinstance(tiles, list) or not tiles or not all(isinstance(t, dict) for t in tiles):
        raise ValueError("dashboard spec needs a non-empty 'tiles' list of objects")
    return spec


def main():
    p = argparse.ArgumentParser(description="Review a dashboard spec: KPI overload, missing definitions/targets/"
                                            "comparisons, chart misuse, conflicting definitions, no audience or decision.")
    p.add_argument("input", nargs="?", help="dashboard spec JSON")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--max-tiles", type=int, default=MAX_TILES, help=f"tile limit (default {MAX_TILES}, internal heuristic)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        print("ERROR: give a dashboard spec JSON file", file=sys.stderr)
        return 2
    try:
        spec = load(path)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    if a.max_tiles < 1:
        print("ERROR: --max-tiles must be at least 1", file=sys.stderr)
        return 2
    r = review(spec, a.max_tiles)
    if a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print(f"Read dashboard '{r['title']}': {r['tiles_read']} tiles from {path}.")
        for n_ in r["notes"]:
            print(f"  missing: {n_}")
        for i, x in enumerate(r["issues"], 1):
            print(f"\n{i}. [{x['severity']}] {x['tile']}: {x['rule']}\n   Problem: {x['problem']}\n"
                  f"   Rule:    {x['basis']}\n   Fix:     {x['fix']}")
        if r["next_actions"]:
            print("\nNext actions:")
            for i, s in enumerate(r["next_actions"], 1):
                print(f"  {i}. {s}")
        print(f"\n{r['verdict']}")
    return 0 if not r["issues"] else 1


if __name__ == "__main__":
    sys.exit(main())
