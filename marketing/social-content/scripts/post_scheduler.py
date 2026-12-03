#!/usr/bin/env python3
"""Post scheduler: build a dated posting calendar from your cadence and pillar mix.

The day and time slots are heuristic starting points per platform (common
practice, not measured for your audience); replace them with your own
analytics once you have 8+ weeks of data. Dates start from --start (required), so the
same arguments always give the same calendar.

Usage:
    python3 post_scheduler.py --platform linkedin --posts-per-week 4 --start 2026-01-05
    python3 post_scheduler.py --config schedule.json --format json

Config JSON (all keys optional): {"platform": "linkedin", "posts_per_week": 4,
  "weeks": 2, "timezone": "Europe/Berlin", "start": "2026-01-05",
  "pillars": {"educational": 50, "promotional": 10, "stories": 40}}

Exit codes: 0 calendar produced, 2 unusable input (bad platform, range, date,
timezone, pillars or config file). Generator: it never exits 1.
"""

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover
    ZoneInfo = None

PLATFORM_OPTIMAL = {
    "linkedin": {"best_days": ["tuesday", "wednesday", "thursday"], "good_days": ["monday", "friday"],
                 "best_times": ["07:30", "08:30", "09:30"], "good_times": ["12:00", "17:30"],
                 "max_per_day": 1, "min_per_week": 1, "max_per_week": 5,
                 "formats": ["carousel", "text", "poll", "document", "video"]},
    "twitter": {"best_days": ["monday", "tuesday", "wednesday", "thursday", "friday"], "good_days": [],
                "best_times": ["08:00", "09:00", "10:00", "12:00", "13:00"], "good_times": ["15:00", "17:00"],
                "max_per_day": 3, "min_per_week": 1, "max_per_week": 15,
                "formats": ["thread", "text", "image", "poll", "quote_tweet"]},
    "instagram": {"best_days": ["tuesday", "wednesday", "thursday"], "good_days": ["monday", "friday"],
                  "best_times": ["09:00", "11:00", "14:00"], "good_times": ["12:00", "17:00"],
                  "max_per_day": 2, "min_per_week": 1, "max_per_week": 10,
                  "formats": ["reel", "carousel", "story", "image"]},
    "tiktok": {"best_days": ["tuesday", "wednesday", "thursday", "friday"], "good_days": ["monday", "saturday"],
               "best_times": ["07:00", "10:00", "14:00", "19:00"], "good_times": ["12:00", "17:00"],
               "max_per_day": 2, "min_per_week": 1, "max_per_week": 12, "formats": ["video"]},
    "facebook": {"best_days": ["tuesday", "wednesday", "thursday"], "good_days": ["monday", "friday"],
                 "best_times": ["09:00", "13:00"], "good_times": ["11:00", "15:00"],
                 "max_per_day": 1, "min_per_week": 1, "max_per_week": 7,
                 "formats": ["native_video", "image", "text", "link"]},
}
DEFAULT_PILLARS = {"industry_insights": 30, "educational": 25, "behind_the_scenes": 20,
                   "personal_opinion": 15, "promotional": 10}
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


class InputError(Exception):
    pass


def normalize_pillars(p):
    if not isinstance(p, dict) or not p:
        raise InputError('"pillars" must be a non-empty object of name: weight')
    out = {}
    for k, v in p.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            raise InputError(f'pillar "{k}" needs a positive number (got {v!r})')
        out[str(k)] = float(v)
    tot = sum(out.values())
    return {k: v / tot for k, v in out.items()}


def allocate(pillars, n):
    """Largest-remainder allocation so the slots sum to exactly n."""
    raw = {k: v * n for k, v in pillars.items()}
    cnt = {k: int(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: (-(raw[k] - cnt[k]), -pillars[k]))[: n - sum(cnt.values())]:
        cnt[k] += 1
    slots = []
    for k in sorted(cnt, key=lambda k: -pillars[k]):
        slots += [k] * cnt[k]
    return slots


def build(platform, ppw, weeks, tz, start, pillars):
    cfg = PLATFORM_OPTIMAL[platform]
    if not cfg["min_per_week"] <= ppw <= cfg["max_per_week"]:
        raise InputError(f"posts-per-week {ppw} is outside {cfg['min_per_week']}-{cfg['max_per_week']} for {platform}")
    if not 1 <= weeks <= 12:
        raise InputError(f"weeks {weeks} is outside 1-12")
    if start.weekday() != 0:
        raise InputError(f"start {start} is a {DAYS[start.weekday()].title()}; use a Monday")
    if tz != "UTC":
        try:
            ZoneInfo(tz)
        except Exception:
            raise InputError(f"unknown timezone {tz!r} (use an IANA name such as Europe/Berlin)")
    days = cfg["best_days"] + cfg["good_days"]
    slots = []
    per_day = {}
    while len(slots) < ppw:
        for d in days:
            if len(slots) >= ppw:
                break
            if per_day.get(d, 0) < cfg["max_per_day"]:
                per_day[d] = per_day.get(d, 0) + 1
                slots.append(d)
    slots.sort(key=DAYS.index)
    pill = allocate(pillars, ppw)
    times = cfg["best_times"] + cfg["good_times"]
    plan = []
    for w in range(weeks):
        ws = start + timedelta(weeks=w)
        posts = []
        for i, day in enumerate(slots):
            t = times[i % len(times)]  # consecutive posts on one day get different times
            posts.append({
                "date": (ws + timedelta(days=DAYS.index(day))).isoformat(), "day": day.title(), "time": t,
                "timezone": tz, "pillar": pill[(i + w) % len(pill)].replace("_", " ").title(),
                "suggested_format": cfg["formats"][(i + w) % len(cfg["formats"])], "status": "planned",
            })
        posts.sort(key=lambda p: (p["date"], p["time"]))
        plan.append({"week": w + 1, "start_date": ws.isoformat(), "posts": posts})
    return {
        "platform": platform, "posts_per_week": ppw, "weeks": weeks, "timezone": tz, "start": start.isoformat(),
        "pillar_mix": {k.replace("_", " ").title(): f"{v * 100:.0f}%" for k, v in pillars.items()},
        "pillar_slots_per_week": {k.replace("_", " ").title(): pill.count(k) for k in pillars},
        "schedule": plan,
        "total_posts": ppw * weeks,
        "note": "Days and times are heuristic starting points, not measured for your audience. "
                "Compare them with your own analytics after 8 weeks.",
        "verdict": f"PASS: {ppw * weeks} posts scheduled over {weeks} week(s)",
    }


def render(r):
    L = [f"# {r['platform'].title()} calendar: {r['posts_per_week']} posts/week from {r['start']} ({r['timezone']})", "",
         "Pillar mix: " + ", ".join(f"{k} {v}" for k, v in r["pillar_mix"].items()), ""]
    for w in r["schedule"]:
        L += [f"## Week {w['week']} (from {w['start_date']})", "", "| Date | Day | Time | Pillar | Format | Status |", "|---|---|---|---|---|---|"]
        L += [f"| {p['date']} | {p['day']} | {p['time']} | {p['pillar']} | {p['suggested_format']} | {p['status']} |" for p in w["posts"]]
        L.append("")
    L += [r["note"], r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Generate a dated posting calendar.")
    ap.add_argument("--platform", "-p", choices=sorted(PLATFORM_OPTIMAL))
    ap.add_argument("--posts-per-week", "-n", type=int)
    ap.add_argument("--weeks", "-w", type=int)
    ap.add_argument("--timezone", "--tz", default=None)
    ap.add_argument("--start", help="Monday of week 1, YYYY-MM-DD (required)")
    ap.add_argument("--config", "--input", dest="config", help="JSON config file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    a = ap.parse_args()
    try:
        cfg = {}
        if a.config:
            try:
                raw = Path(a.config).read_text(encoding="utf-8")
                cfg = json.loads(raw)
            except (OSError, UnicodeDecodeError) as e:
                raise InputError(f"cannot read {a.config}: {e}")
            except json.JSONDecodeError as e:
                raise InputError(f"{a.config} is not valid JSON ({e})")
            if not isinstance(cfg, dict):
                raise InputError("config must be a JSON object")
        pick = lambda cli, key, dflt: cli if cli is not None else cfg.get(key, dflt)
        platform = str(pick(a.platform, "platform", "linkedin")).lower()
        if platform not in PLATFORM_OPTIMAL:
            raise InputError(f"platform {platform!r} not in {sorted(PLATFORM_OPTIMAL)}")
        ppw, weeks = pick(a.posts_per_week, "posts_per_week", 4), pick(a.weeks, "weeks", 2)
        if not all(isinstance(x, int) and not isinstance(x, bool) for x in (ppw, weeks)):
            raise InputError("posts_per_week and weeks must be integers")
        tz = str(pick(a.timezone, "timezone", "UTC"))
        s = pick(a.start, "start", None)
        if s is None:
            raise InputError("--start is required (Monday of week 1, YYYY-MM-DD) so the calendar is repeatable")
        else:
            try:
                start = datetime.strptime(str(s), "%Y-%m-%d").date()
            except ValueError:
                raise InputError(f"start {s!r} is not YYYY-MM-DD")
        pillars = normalize_pillars(cfg.get("pillars", DEFAULT_PILLARS))
        result = build(platform, ppw, weeks, tz, start, pillars)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(result, indent=2) if (a.format == "json" or a.json_alias) else render(result))


if __name__ == "__main__":
    main()
