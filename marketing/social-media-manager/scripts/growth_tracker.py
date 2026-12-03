#!/usr/bin/env python3
"""
growth_tracker.py - follower growth, engagement trend and posting cadence from weekly analytics.

Usage:
    python3 growth_tracker.py weekly.json
    python3 growth_tracker.py weekly.csv --format json      (legacy alias: --json)

Input: a JSON object {"platform": "linkedin", "weekly_data": [...]} or a CSV with one row per week.
Columns / keys per week:
    week         YYYY-MM-DD, the week's start date (required)
    followers    follower count at the end of the week (required)
    posts        posts published that week (optional)
    impressions  impressions that week (optional)
    reach        unique accounts reached (optional)
    engagements  total engagements that week (optional)

Engagement rate = engagements ÷ reach when every week has reach, else engagements ÷ impressions.
Projections are a straight-line extrapolation of your average weekly net gain, nothing more.
The 20% decline and 25% cadence-drop thresholds are internal heuristics, not published benchmarks.

Exit codes: 0 no issues, 1 findings, 2 unusable input (fewer than 3 weeks, missing followers, bad numbers).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from social_data import HEURISTIC_LABEL, InputError, median, parse_when, read_json, read_rows, to_number, verdict  # noqa: E402

MIN_WEEKS = 3


def load(path: str) -> tuple[str, list[dict]]:
    platform = "unspecified"
    if path.lower().endswith(".json"):
        data = read_json(path)
        if isinstance(data, dict):
            if not data:
                raise InputError("input is an empty object: expected {\"platform\": ..., \"weekly_data\": [...]}")
            platform = str(data.get("platform") or platform)
            if not isinstance(data.get("weekly_data"), list):
                raise InputError("missing 'weekly_data' list (one object per week)")
    rows = read_rows(path)
    weeks = []
    for i, r in enumerate(rows, 1):
        day, _ = parse_when(r.get("week") or r.get("date"))
        if day is None:
            raise InputError(f"row {i}: week '{r.get('week', '')}' is not YYYY-MM-DD")
        try:
            vals = {k: to_number(r.get(k)) for k in ("followers", "posts", "impressions", "reach", "engagements")}
        except (ValueError, TypeError):
            raise InputError(f"row {i} ({day}): a metric is not a number")
        if vals["followers"] is None:
            raise InputError(f"row {i} ({day}): 'followers' is required")
        if any(v is not None and v < 0 for v in vals.values()):
            raise InputError(f"row {i} ({day}): metrics cannot be negative")
        weeks.append({"week": day, **vals})
    if len(weeks) < MIN_WEEKS:
        raise InputError(f"need at least {MIN_WEEKS} weeks to show a trend; found {len(weeks)}")
    weeks.sort(key=lambda w: w["week"])
    return platform, weeks


def analyze(platform: str, weeks: list[dict]) -> dict:
    findings = []

    def add(rule, quote, problem, fix, basis=None):
        findings.append({"rule": rule, "quote": quote, "problem": problem, "fix": fix, **({"basis": basis} if basis else {})})

    basis = "reach" if all(w["reach"] for w in weeks) else "impressions"
    for i, w in enumerate(weeks):
        denom = w[basis]
        w["engagement_rate"] = round(w["engagements"] / denom * 100, 2) if (w["engagements"] is not None and denom) else None
        if i:
            prev = weeks[i - 1]
            w["net_followers"] = int(w["followers"] - prev["followers"])
            w["growth_pct"] = round(w["net_followers"] / prev["followers"] * 100, 2) if prev["followers"] else None

    # data integrity
    for w in weeks:
        if w["engagements"] is not None and w[basis] and w["engagements"] > w[basis]:
            add("data.engagements_exceed", f"{w['week']}: {int(w['engagements'])} engagements vs {int(w[basis])} {basis}",
                f"Engagements exceed {basis}, which usually means two exports were mixed.",
                f"Re-export the week of {w['week']} from one analytics screen and replace the row.")
    gaps = [weeks[i - 1]["week"] + timedelta(weeks=1) for i in range(1, len(weeks))
            if (weeks[i]["week"] - weeks[i - 1]["week"]).days > 8]
    if gaps:
        add("data.missing_weeks", "missing week(s) after: " + ", ".join(str(g - timedelta(weeks=1)) for g in gaps[:4]),
            "Weeks are missing, so week-over-week growth spans two weeks there.",
            "Add the rows for " + ", ".join(str(g) for g in gaps[:4]) + " from your analytics export.")

    first, last = weeks[0], weeks[-1]
    total = int(last["followers"] - first["followers"])
    n_steps = len(weeks) - 1
    avg_net = round(total / n_steps, 1)
    drops = [w for w in weeks[1:] if w["net_followers"] < 0]
    for w in drops[:3]:
        if w["posts"] == 0:
            fix = (f"The week of {w['week']} had no posts, so the loss is not from a post: check for a platform "
                   "spam purge that week, then keep at least one post in every week.")
        else:
            fix = (f"Open the posts published in the week of {w['week']} ({int(w['posts']) if w['posts'] is not None else '?'} posts) "
                   "and check unfollows per post; pull or rewrite the one with the most.")
        add("growth.follower_drop", f"{w['week']}: {int(w['followers'])} followers ({w['net_followers']:+d})",
            "Net follower loss this week.", fix)
    if total <= 0:
        add("growth.flat", f"{int(first['followers'])} → {int(last['followers'])} over {n_steps} weeks",
            "No net growth across the period.",
            "Add one weekly collaboration post (co-written with a partner account) for the next 4 weeks and track net followers per week.")

    k = min(4, len(weeks) // 2)
    head, tail = weeks[:k], weeks[-k:]
    er_head = median([w["engagement_rate"] for w in head])
    er_tail = median([w["engagement_rate"] for w in tail])
    if er_head and er_tail is not None and er_tail < er_head * 0.8:
        best = sorted([w for w in weeks if w["engagement_rate"] is not None], key=lambda w: -w["engagement_rate"])[:3]
        add("engagement.decline", f"median {er_head}% (first {k} weeks) → {er_tail}% (last {k} weeks)",
            f"Engagement rate fell more than 20% (engagements ÷ {basis}; {HEURISTIC_LABEL}).",
            "Re-run the formats from your best weeks: " + ", ".join(f"{w['week']} ({w['engagement_rate']}%)" for w in best)
            + "; list those weeks' posts and repeat their format next week.", HEURISTIC_LABEL)
    posts_head = median([w["posts"] for w in head])
    posts_tail = median([w["posts"] for w in tail])
    if posts_head and posts_tail is not None and posts_tail < posts_head * 0.75:
        add("cadence.drop", f"median {posts_head:g} posts/week → {posts_tail:g}",
            f"Posting cadence fell more than 25% ({HEURISTIC_LABEL}).",
            f"Restore {posts_head:g} posts a week: schedule the missing {posts_head - posts_tail:g} as of next Monday.", HEURISTIC_LABEL)
    zero = [w for w in weeks if w["posts"] == 0]
    if zero:
        add("cadence.silent_week", ", ".join(str(w["week"]) for w in zero[:4]) + " had 0 posts",
            "Silent weeks reset reach for the following week.",
            "Keep two evergreen posts drafted as a buffer for weeks you cannot write.")

    return {
        "verdict": verdict(findings),
        "platform": platform,
        "read": {"weeks": len(weeks), "period": f"{first['week']} to {last['week']}",
                 "missing": [k for k in ("posts", "impressions", "reach", "engagements") if all(w[k] is None for w in weeks)]},
        "engagement_rate_basis": f"engagements ÷ {basis}",
        "summary": {"start_followers": int(first["followers"]), "end_followers": int(last["followers"]),
                    "net_growth": total, "avg_net_per_week": avg_net,
                    "median_er_first_weeks": er_head, "median_er_last_weeks": er_tail},
        "projection_linear": {"method": "straight line from average weekly net gain",
                              "in_4_weeks": int(last["followers"] + avg_net * 4),
                              "in_13_weeks": int(last["followers"] + avg_net * 13)},
        "weekly": [{**w, "week": w["week"].isoformat()} for w in weeks],
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render_text(r: dict) -> str:
    s, p = r["summary"], r["projection_linear"]
    out = [f"{r['verdict']}  growth tracker ({r['platform']}): {r['read']['weeks']} weeks, {r['read']['period']}",
           f"Followers {s['start_followers']} → {s['end_followers']} ({s['net_growth']:+d}, {s['avg_net_per_week']:+g}/week)",
           f"Engagement rate = {r['engagement_rate_basis']}: median {s['median_er_first_weeks']}% early → {s['median_er_last_weeks']}% recent",
           f"Linear projection: {p['in_4_weeks']} in 4 weeks, {p['in_13_weeks']} in 13 weeks (straight line, not a forecast)"]
    if r["read"]["missing"]:
        out.append("Not supplied: " + ", ".join(r["read"]["missing"]))
    out += ["", "| Week | Followers | Net | Posts | ER % |", "|------|-----------|-----|-------|------|"]
    for w in r["weekly"]:
        net = f"{w['net_followers']:+d}" if "net_followers" in w else "-"
        posts = "-" if w["posts"] is None else f"{w['posts']:g}"
        er = "-" if w["engagement_rate"] is None else w["engagement_rate"]
        out.append(f"| {w['week']} | {int(w['followers'])} | {net} | {posts} | {er} |")
    if r["findings"]:
        out += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['quote']}: {f['problem']} Fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Follower growth, engagement trend and cadence from weekly analytics (JSON or CSV).")
    ap.add_argument("input", help="weekly analytics, .json or .csv (see assets/sample_weekly.json)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        platform, weeks = load(args.input)
        result = analyze(platform, weeks)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str) if fmt == "json" else render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
