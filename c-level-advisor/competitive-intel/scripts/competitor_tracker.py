#!/usr/bin/env python3
"""
Competitor Tracker - compare the two latest dated snapshots per competitor.

Input shape (scores are 0-10 per dimension; omit a dimension you did not observe):
  {"competitors": [{"name": "Rival", "tier": 1,
     "tracking_entries": [{"date": "2026-01-01", "scores": {"product": 5, "pricing": 6}},
                          {"date": "2026-02-01", "scores": {"product": 8, "pricing": 6}}]}]}
Dimensions: product, pricing, funding, hiring, partnerships, customers, messaging, market_share.

Usage:
    python3 competitor_tracker.py --input tracking.json [--format text|json]

Exit codes: 0 no alerts, 1 alerts or competitors with fewer than 2 snapshots, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import date

DIMENSIONS = ["product", "pricing", "funding", "hiring", "partnerships", "customers", "messaging", "market_share"]
# Heuristic: smallest absolute score move (0-10 scale) worth an alert, per dimension. HIGH when the move is
# >= 3 points. These are team-tuned cut-offs, not industry benchmarks.
THRESHOLDS = {"product": 2, "pricing": 1, "funding": 1, "hiring": 2, "partnerships": 1,
              "customers": 2, "messaging": 2, "market_share": 1}
HIGH_MOVE = 3
FIXES = {
    "product": "review their release notes and update the feature-gap table and battlecard",
    "pricing": "re-check their pricing page and decide a response before the next quote goes out",
    "funding": "assess what the new money funds (hiring, price cuts, M&A) and brief the CEO and CFO",
    "hiring": "scan their open roles for the domain they are staffing and test your roadmap against it",
    "partnerships": "check which integrations or channels they gained and whether you have a counter",
    "customers": "pull the logos they won or lost and run win/loss interviews on any overlapping deals",
    "messaging": "diff their homepage and ads against your positioning and refresh your battlecard",
    "market_share": "validate the share figure with a second source, then review positioning with the CMO",
}


class InputError(Exception):
    pass


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("competitors"), list) or not data["competitors"]:
        raise InputError("top level must be an object with a non-empty 'competitors' list")
    for i, c in enumerate(data["competitors"]):
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c["name"].strip():
            raise InputError(f"competitors[{i}] needs a 'name' string")
        ents = c.get("tracking_entries")
        if not isinstance(ents, list):
            raise InputError(f"{c['name']}: 'tracking_entries' must be a list")
        for j, e in enumerate(ents):
            where = f"{c['name']} entry {j}"
            if not isinstance(e, dict):
                raise InputError(f"{where}: must be an object")
            try:
                date.fromisoformat(str(e.get("date")))
            except ValueError:
                raise InputError(f"{where}: date {e.get('date')!r} must be YYYY-MM-DD")
            sc = e.get("scores")
            if not isinstance(sc, dict) or not sc:
                raise InputError(f"{where}: 'scores' must be a non-empty object")
            for k, v in sc.items():
                if k not in DIMENSIONS:
                    raise InputError(f"{where}: unknown dimension {k!r} (use {', '.join(DIMENSIONS)})")
                if not is_num(v) or not 0 <= v <= 10:
                    raise InputError(f"{where}: {k}={v!r} must be a number 0-10")
    return data


def analyze(data):
    alerts, summaries = [], []
    for c in data["competitors"]:
        name = c["name"]
        ents = sorted(c["tracking_entries"], key=lambda e: e["date"])
        if len(ents) < 2:
            summaries.append({"name": name, "status": f"{len(ents)} snapshot(s); need 2 or more to compare", "changes": []})
            continue
        prev, cur = ents[-2], ents[-1]
        changes, skipped = [], []
        for d in DIMENSIONS:
            a, b = prev["scores"].get(d), cur["scores"].get(d)
            if a is None or b is None:
                if (a is None) != (b is None):
                    skipped.append(d)
                continue
            if b == a:
                continue
            delta = round(b - a, 1)
            pct = round(delta / a * 100, 1) if a else None
            changes.append({"dimension": d, "previous": a, "current": b, "change": delta, "pct_change": pct})
            if abs(delta) >= THRESHOLDS[d]:
                sev = "HIGH" if abs(delta) >= HIGH_MOVE else "MEDIUM"
                alerts.append({
                    "competitor": name, "dimension": d, "severity": sev,
                    "quote": f"{name} {d}: {a} -> {b} ({prev['date']} to {cur['date']})",
                    "rule": f"absolute move {abs(delta)} >= {THRESHOLDS[d]} (heuristic threshold for {d}; HIGH at {HIGH_MOVE}+)",
                    "fix": FIXES[d],
                })
        both = [d for d in DIMENSIONS if d in prev["scores"] and d in cur["scores"]]
        tp, tc = sum(prev["scores"][d] for d in both), sum(cur["scores"][d] for d in both)
        summaries.append({
            "name": name, "tier": c.get("tier"), "period": f"{prev['date']} to {cur['date']}",
            "trajectory": "strengthening" if tc > tp else "weakening" if tc < tp else "stable",
            "compared_dimensions": both, "not_comparable": skipped,
            "movement": round(sum(abs(x["change"]) for x in changes), 1),
            "changes": sorted(changes, key=lambda x: -abs(x["change"])),
        })
    alerts.sort(key=lambda a: (a["severity"] != "HIGH", a["competitor"]))
    incomplete = [s for s in summaries if s.get("status")]
    actions = [f"{a['fix']} ({a['competitor']}, {a['dimension']})" for a in alerts][:3]
    if not actions and incomplete:
        actions = [f"log a second dated snapshot for {s['name']}" for s in incomplete][:3]
    return {"competitors_read": len(data["competitors"]), "summaries": summaries, "alerts": alerts,
            "incomplete": [s["name"] for s in incomplete], "next_actions": actions}


def render(r):
    L = [f"TRACKING: read {r['competitors_read']} competitors; {len(r['alerts'])} alerts; {len(r['incomplete'])} without two snapshots", ""]
    for a in r["alerts"]:
        L += [f"[{a['severity']}] {a['quote']}", f"  rule: {a['rule']}", f"  fix: {a['fix']}"]
    for s in r["summaries"]:
        L.append("")
        if s.get("status"):
            L.append(f"{s['name']}: {s['status']}")
            continue
        L.append(f"{s['name']} (tier {s.get('tier', '?')}): {s['trajectory']}, {s['period']}, total movement {s['movement']}")
        for c in s["changes"][:5]:
            pct = "n/a" if c["pct_change"] is None else f"{c['pct_change']}%"
            L.append(f"  {c['dimension']}: {c['previous']} -> {c['current']} ({c['change']:+}, {pct})")
        if s["not_comparable"]:
            L.append(f"  not comparable (observed in one snapshot only): {', '.join(s['not_comparable'])}")
    if r["next_actions"]:
        L += ["", "NEXT ACTIONS"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    n = len(r["alerts"]) + len(r["incomplete"])
    L += ["", f"FIX {n} issues" if n else "PASS: no significant competitor movement"]
    return "\n".join(L)


def main():
    p = argparse.ArgumentParser(description="Compare each competitor's two latest dated snapshots across 8 dimensions")
    p.add_argument("input_pos", nargs="?", help="path to the JSON file (same as --input)")
    p.add_argument("--input", help="path to the JSON tracking file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_pos
    if not path:
        print("error: give an input file (--input tracking.json)", file=sys.stderr)
        return 2
    try:
        r = analyze(load(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if (r["alerts"] or r["incomplete"]) else 0


if __name__ == "__main__":
    sys.exit(main())
