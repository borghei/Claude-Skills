#!/usr/bin/env python3
"""
content_calendar_generator.py - build a posting calendar from your own post history.

Reads a posts export (CSV or JSON), measures engagement rate by weekday, hour, format and pillar,
and fills the next weeks with slots on your best-performing days, in your best formats, with topic
ideas taken from your top posts. Every slot says which of your numbers it rests on.

Usage:
    python3 content_calendar_generator.py posts.csv
    python3 content_calendar_generator.py posts.csv --weeks 4 --posts-per-week 4 --start 2026-12-07
    python3 content_calendar_generator.py posts.csv --format json      (legacy alias: --json)

Input columns (CSV header or JSON keys; see assets/sample_posts.csv):
    date         YYYY-MM-DD or "YYYY-MM-DD HH:MM" (required)
    engagements  total engagements (or likes, comments, shares, saves columns, summed)
    impressions  and/or reach (at least one)
    format       text | carousel | video | poll | image ... (optional, used for format choice)
    pillar       educational | promotional | social_proof ... (optional, used for pillar choice)
    text         the post's first line or topic (optional, used for topic ideas)

Engagement rate = engagements ÷ reach when every usable row has reach, else engagements ÷ impressions.
The basis is printed with every number. The 20% promotional cap and the "half the median" underperformer
rule are internal heuristics, not published benchmarks.

Exit codes: 0 calendar built and the history raised no issues, 1 calendar built with findings to act
on, 2 unusable input (missing file, no usable rows, fewer than 6 usable posts).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from social_data import (HEURISTIC_LABEL, PROMO_CAP_PCT, WEEKDAYS, InputError, add_rates,  # noqa: E402
                         group_rates, load_posts, median, read_rows, snippet, verdict)

MIN_POSTS = 6


def best(groups: dict, min_n: int = 2):
    ranked = sorted(((k, v) for k, v in groups.items() if v["posts"] >= min_n),
                    key=lambda kv: (-kv[1]["median_er"], -kv[1]["posts"], str(kv[0])))
    return ranked


def build(rows: list[dict], weeks: int, per_week: int | None, start: date | None) -> dict:
    posts, skipped = load_posts(rows)
    if len(posts) < MIN_POSTS:
        detail = f"; first problem: {skipped[0]}" if skipped else ""
        raise InputError(f"need at least {MIN_POSTS} posts with a date, engagements and impressions or reach; "
                         f"found {len(posts)} usable of {len(rows)} rows{detail}")
    basis = add_rates(posts)
    overall = median([p["er"] for p in posts])
    first, last = min(p["date"] for p in posts), max(p["date"] for p in posts)
    span_weeks = max(1, ((last - first).days // 7) + 1)
    hist_per_week = round(len(posts) / span_weeks, 1)
    if per_week is None:
        per_week = max(1, min(7, round(hist_per_week)))

    by_day = group_rates(posts, "weekday")
    by_hour = group_rates(posts, "hour")
    by_format = group_rates(posts, "format")
    by_pillar = group_rates(posts, "pillar")

    findings = []

    def add(rule, quote, problem, fix, basis_note=None):
        findings.append({"rule": rule, "quote": quote, "problem": problem, "fix": fix,
                         **({"basis": basis_note} if basis_note else {})})

    # ---- choose weekdays
    day_rank = best(by_day)
    days = [d for d, _ in day_rank][:per_week]
    untested = [d for d in WEEKDAYS[:5] if d not in by_day] + [d for d in WEEKDAYS[5:] if d not in by_day]
    while len(days) < per_week:
        pool = [d for d, _ in best(by_day, 1) if d not in days] or [d for d in untested if d not in days]
        if not pool:
            break
        days.append(pool[0])
    days.sort(key=WEEKDAYS.index)
    thin = [d for d in days if by_day.get(d, {"posts": 0})["posts"] < 2]
    if thin:
        add("history.thin_days", ", ".join(f"{d}: {by_day.get(d, {'posts': 0})['posts']} post(s)" for d in thin),
            "Some calendar days rest on fewer than 2 of your posts, so their ranking is a guess.",
            f"Treat {', '.join(thin)} as test slots for 4 weeks, then re-run this tool on the new export.")

    def slot_hour(day):
        hours = group_rates([p for p in posts if p["weekday"] == day], "hour")
        ranked = best(hours, 1)
        if ranked:
            return f"{ranked[0][0]:02d}:00", f"{ranked[0][1]['median_er']}% median at {ranked[0][0]:02d}:00 on {day}s"
        overall_hours = best(by_hour, 1)
        if overall_hours:
            return f"{overall_hours[0][0]:02d}:00", "best hour across all days"
        return "unset", "no posting times in the export"

    # ---- pillars: rank by median ER, cap promotional
    pillar_rank = [k for k, _ in best(by_pillar, 2)] or [k for k, _ in best(by_pillar, 1)]
    total_slots = per_week * weeks
    promo_cap_slots = int(total_slots * PROMO_CAP_PCT / 100)
    format_rank = [k for k, _ in best(by_format, 2)] or [k for k, _ in best(by_format, 1)]

    def best_format_for(pillar):
        sub = group_rates([p for p in posts if p["pillar"] == pillar], "format")
        ranked = best(sub, 1)
        return ranked[0][0] if ranked else (format_rank[0] if format_rank else None)

    top_posts: dict = {}
    for p in sorted(posts, key=lambda p: -p["er"]):
        if p["text"]:
            top_posts.setdefault(p["pillar"], []).append(p)
    all_top = [p for p in sorted(posts, key=lambda p: -p["er"]) if p["text"]]

    if start is None:
        start = last + timedelta(days=7 - last.weekday())  # Monday after the latest post
    # pillar quotas: weight = median rate squared (better pillars get more slots), promotional capped
    quotas: dict = {}
    if pillar_rank:
        weights = {k: by_pillar[k]["median_er"] ** 2 for k in pillar_rank}
        wsum = sum(weights.values()) or 1
        quotas = {k: int(total_slots * w / wsum) for k, w in weights.items()}
        if "promotional" in quotas:
            quotas["promotional"] = min(quotas["promotional"], promo_cap_slots)
        while sum(quotas.values()) < total_slots:
            k = max((k for k in pillar_rank if k != "promotional"), default=pillar_rank[0],
                    key=lambda k: weights[k] - quotas[k] * wsum / total_slots)
            quotas[k] += 1
    given = {k: 0 for k in quotas}

    def next_pillar(slot_no):
        if not quotas:
            return None
        open_ = [k for k in pillar_rank if given[k] < quotas[k]]
        if not open_:
            return pillar_rank[0]
        k = min(open_, key=lambda k: (given[k] + 1) / quotas[k])
        given[k] += 1
        return k

    calendar, used_topics, slot_no = [], {}, 0
    for w in range(weeks):
        monday = start - timedelta(days=start.weekday()) + timedelta(weeks=w)
        for day in days:
            when = monday + timedelta(days=WEEKDAYS.index(day))
            if when < start:
                when += timedelta(weeks=1)
            pillar = next_pillar(slot_no)
            slot_no += 1
            fmt = best_format_for(pillar) if pillar else (format_rank[0] if format_rank else None)
            hour, hour_why = slot_hour(day)
            pool = top_posts.get(pillar) or all_top
            idea = None
            if pool:
                k = used_topics.get(pillar, 0)
                src = pool[k % len(pool)]
                used_topics[pillar] = k + 1
                idea = f"New angle on \"{snippet(src['text'], 50)}\" ({src['er']}% on {src['date']})"
            d = by_day.get(day)
            calendar.append({
                "date": when.isoformat(), "day": day, "time": hour,
                "pillar": pillar or "unset (no pillar column)", "format": fmt or "unset (no format column)",
                "topic_idea": idea or "no post text in export",
                "evidence": (f"{day}: {d['median_er']}% median over {d['posts']} posts; {hour_why}" if d
                             else f"{day}: no history (test slot)"),
            })
    calendar.sort(key=lambda s: s["date"])

    # ---- findings from the history
    promo_hist = sum(1 for p in posts if p["pillar"] == "promotional")
    tagged = sum(1 for p in posts if p["pillar"])
    if tagged and promo_hist / tagged * 100 > PROMO_CAP_PCT:
        share = round(promo_hist / tagged * 100)
        promo_er = by_pillar.get("promotional", {}).get("median_er")
        add("history.promo_share", f"{promo_hist} of {tagged} posts promotional ({share}%), median {promo_er}%",
            f"Promotional share above {PROMO_CAP_PCT}% ({HEURISTIC_LABEL}).",
            f"The calendar caps promotional at {promo_cap_slots} of {total_slots} slots; publish it as built "
            f"instead of adding promotional posts back.", HEURISTIC_LABEL)
    for kind, groups in (("format", by_format), ("pillar", by_pillar)):
        for k, v in groups.items():
            if v["posts"] >= 3 and overall and v["median_er"] < overall / 2:
                add(f"history.weak_{kind}", f"{kind} '{k}': {v['median_er']}% median over {v['posts']} posts vs {overall}% overall",
                    f"This {kind} earns less than half your median rate (engagements ÷ {basis}; {HEURISTIC_LABEL}).",
                    f"Drop '{k}' from the next {weeks} weeks (the calendar already does) and retest it once with a different hook.",
                    HEURISTIC_LABEL)
    gaps = []
    wk = first - timedelta(days=first.weekday())
    while wk <= last:
        if not any(wk <= p["date"] < wk + timedelta(days=7) for p in posts):
            gaps.append(wk.isoformat())
        wk += timedelta(weeks=1)
    if gaps:
        add("history.gaps", "weeks with no posts: " + ", ".join(gaps[:4]),
            "Your history has silent weeks; a calendar only helps if every week ships.",
            f"Batch-write the first week's {per_week} posts before the calendar starts on {start.isoformat()}.")
    if skipped:
        add("input.skipped", skipped[0], f"{len(skipped)} row(s) could not be read and were left out.",
            "Re-export with date, engagements and impressions or reach on every row.")

    return {
        "verdict": verdict(findings),
        "read": {"rows": len(rows), "usable_posts": len(posts), "skipped": skipped,
                 "history": f"{first} to {last}", "posts_per_week_history": hist_per_week},
        "engagement_rate_basis": f"engagements ÷ {basis}",
        "median_engagement_rate": overall,
        "performance": {"weekday": by_day, "format": by_format, "pillar": by_pillar,
                        "hour": {f"{k:02d}:00": v for k, v in by_hour.items()}},
        "plan": {"weeks": weeks, "posts_per_week": per_week, "start": start.isoformat(),
                 "promotional_cap_slots": promo_cap_slots, "pillar_slots": quotas},
        "calendar": calendar,
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render_text(r: dict) -> str:
    rd = r["read"]
    out = [f"{r['verdict']}  content calendar: {len(r['calendar'])} slots from {rd['usable_posts']} of your posts ({rd['history']})",
           f"Engagement rate = {r['engagement_rate_basis']}; your median {r['median_engagement_rate']}%",
           f"Plan: {r['plan']['posts_per_week']}/week for {r['plan']['weeks']} weeks from {r['plan']['start']} "
           f"(history: {rd['posts_per_week_history']}/week)", ""]
    perf = r["performance"]
    for kind in ("weekday", "format", "pillar"):
        if perf[kind]:
            parts = sorted(perf[kind].items(), key=lambda kv: -kv[1]["median_er"])
            out.append(f"By {kind}: " + ", ".join(f"{k} {v['median_er']}% (n={v['posts']})" for k, v in parts))
    out += ["", "| Date | Day | Time | Pillar | Format | Topic idea | Evidence |",
            "|------|-----|------|--------|--------|------------|----------|"]
    for s in r["calendar"]:
        out.append(f"| {s['date']} | {s['day'][:3]} | {s['time']} | {s['pillar']} | {s['format']} | {s['topic_idea']} | {s['evidence']} |")
    if r["findings"]:
        out += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            out.append(f"{i}. [{f['rule']}] {f['quote']}: {f['problem']} Fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Build a posting calendar from your own post history (CSV or JSON export).")
    ap.add_argument("input", help="posts export, .csv or .json (see assets/sample_posts.csv)")
    ap.add_argument("--weeks", "-w", type=int, default=4, help="weeks to plan (1-12, default 4)")
    ap.add_argument("--posts-per-week", type=int, default=None, help="slots per week (default: your historical average)")
    ap.add_argument("--start", default=None, help="first day YYYY-MM-DD (default: the Monday after your latest post)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if args.json else args.format
    try:
        if not 1 <= args.weeks <= 12:
            raise InputError("--weeks must be between 1 and 12")
        if args.posts_per_week is not None and not 1 <= args.posts_per_week <= 7:
            raise InputError("--posts-per-week must be between 1 and 7")
        start = None
        if args.start:
            try:
                start = date.fromisoformat(args.start)
            except ValueError:
                raise InputError(f"--start '{args.start}' is not YYYY-MM-DD")
        result = build(read_rows(args.input), args.weeks, args.posts_per_week, start)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, default=str) if fmt == "json" else render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
