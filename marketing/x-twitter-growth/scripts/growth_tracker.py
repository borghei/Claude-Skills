#!/usr/bin/env python3
"""
Twitter/X Growth Tracker

Reads a daily analytics CSV and compares each period with YOUR previous
period: follower growth, engagement rate, posting frequency. No outside
benchmarks are applied.

Columns: date, followers (required); impressions, engagements, likes,
retweets, replies, tweets_posted, profile_visits (optional; reported as
missing when absent, never scored as zero). Lines starting with '#' ignored.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 growth_tracker.py analytics.csv
    python3 growth_tracker.py analytics.csv --period monthly --format json
"""

import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

MIN_DAYS = 7                 # heuristic: fewer days is not a trend
ER_DROP = 20.0               # heuristic: flag engagement-rate drop >= 20% vs previous period
NUM = ["impressions", "engagements", "likes", "retweets", "replies", "tweets_posted", "profile_visits"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class InputError(Exception):
    pass


def parse_date(s: str) -> Optional[datetime]:
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
        try:
            return datetime.strptime((s or "").strip(), fmt)
        except ValueError:
            continue
    return None


def to_int(v) -> Optional[int]:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def load(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", newline="", encoding="utf-8") as f:
            lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (UnicodeDecodeError, OSError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not lines:
        raise InputError("file is empty")
    reader = csv.DictReader(lines)
    cols = [c.strip().lower() for c in (reader.fieldnames or [])]
    reader.fieldnames = cols
    if "date" not in cols or "followers" not in cols:
        raise InputError("missing required column(s): date, followers; found: " + ", ".join(cols))
    rows, skipped = [], 0
    for r in reader:
        dt, fol = parse_date(r.get("date", "")), to_int(r.get("followers"))
        if dt is None or fol is None or fol <= 0:
            skipped += 1
            continue
        e = {"date": dt, "followers": fol}
        for c in NUM:
            e[c] = to_int(r.get(c)) if c in cols else None
        rows.append(e)
    rows.sort(key=lambda x: x["date"])
    if len({r["date"] for r in rows}) < MIN_DAYS:
        raise InputError(f"need at least {MIN_DAYS} dated rows with followers, found {len(rows)}")
    return {"rows": rows, "skipped": skipped, "missing": [c for c in NUM if c not in cols]}


def group(rows, period):
    g = defaultdict(list)
    for r in rows:
        d = r["date"]
        if period == "monthly":
            k = d.strftime("%Y-%m")
        elif period == "weekly":
            s = d - timedelta(days=d.weekday())
            k = f"{s:%Y-%m-%d} to {s + timedelta(days=6):%Y-%m-%d}"
        else:
            k = d.strftime("%Y-%m-%d")
        g[k].append(r)
    return dict(sorted(g.items()))


def total(entries, col):
    vals = [e[col] for e in entries if e[col] is not None]
    return sum(vals) if vals else None


def metrics(entries, prev_followers):
    start = prev_followers if prev_followers is not None else entries[0]["followers"]
    end = entries[-1]["followers"]
    imp, eng = total(entries, "impressions"), total(entries, "engagements")
    tw, pv = total(entries, "tweets_posted"), total(entries, "profile_visits")
    return {
        "days": len(entries), "followers_start": start, "followers_end": end,
        "follower_growth": end - start,
        "follower_growth_pct": round((end - start) / start * 100, 2),
        "impressions": imp, "engagements": eng, "tweets_posted": tw, "profile_visits": pv,
        "engagement_rate": round(eng / imp * 100, 2) if imp and eng is not None else None,
        "followers_per_100_profile_visits": round((end - start) / pv * 100, 1) if pv and end > start else None,
    }


def trajectory(rows):
    pts = [(r["date"], r["followers"]) for r in rows]
    diffs = []
    for (d0, f0), (d1, f1) in zip(pts, pts[1:]):
        n = (d1 - d0).days
        if n > 0:
            diffs.append((f1 - f0) / n)
    if len(diffs) < MIN_DAYS - 1:
        return None
    recent = statistics.mean(diffs[-7:])
    cur = pts[-1][1]
    return {"current": cur, "avg_daily": round(statistics.mean(diffs), 1), "recent_daily": round(recent, 1),
            "projected_30d_linear": int(cur + recent * 30),
            "note": "linear extrapolation of the last 7 daily changes; not a forecast"}


def patterns(rows):
    freq, dow = defaultdict(list), defaultdict(list)
    for e in rows:
        if e["impressions"] and e["engagements"] is not None:
            rate = e["engagements"] / e["impressions"] * 100
            dow[e["date"].strftime("%A")].append(rate)
            if e["tweets_posted"]:
                b = "1/day" if e["tweets_posted"] == 1 else "2-3/day" if e["tweets_posted"] <= 3 else "4+/day"
                freq[b].append(rate)
    f = lambda g: {k: {"days": len(v), "avg_engagement_rate": round(statistics.mean(v), 2)} for k, v in g.items()}
    return {"posting_frequency": f(freq), "day_of_week": {d: f(dow)[d] for d in DAYS if d in dow}}


def find(periods):
    """Compare each of the last three periods with the one before it."""
    keys = list(periods)
    out = []
    for idx in range(max(1, len(keys) - 3), len(keys)):
        cur_k, prev_k = keys[idx], keys[idx - 1]
        cur, prev = periods[cur_k], periods[prev_k]
        out.extend(compare(cur_k, prev_k, cur, prev))
    return out


def compare(cur_k, prev_k, cur, prev):
    out = []
    if cur["follower_growth"] < 0:
        out.append({"rule": "follower-decline",
                    "evidence": f"{cur_k}: followers {cur['followers_start']:,} -> {cur['followers_end']:,} "
                                f"({cur['follower_growth']:+,})",
                    "threshold": "net follower change below 0",
                    "fix": f"Export the posts from {cur_k} and run: python3 scripts/tweet_analyzer.py <tweets.csv>; "
                           "stop the format with the lowest engagement rate for two weeks."})
    elif cur["follower_growth"] == 0 and cur["days"] >= 7:
        out.append({"rule": "flat-growth",
                    "evidence": f"{cur_k}: followers stayed at {cur['followers_end']:,} over {cur['days']} days",
                    "threshold": "zero net change over 7+ days",
                    "fix": "Put the best-performing post type from tweet_analyzer.py into this week's schedule 3 times."})
    ce, pe = cur["engagement_rate"], prev["engagement_rate"]
    if ce is not None and pe:
        drop = (pe - ce) / pe * 100
        if drop >= ER_DROP:
            out.append({"rule": "engagement-rate-drop",
                        "evidence": f"{prev_k}: {pe}% -> {cur_k}: {ce}% (-{drop:.0f}%)",
                        "threshold": f"drop of {ER_DROP:.0f}% or more vs previous period (heuristic)",
                        "fix": f"Re-run tweet_analyzer.py on the {cur_k} tweets and repeat the format with the highest rate; "
                               "cut the lowest-rate format from the next 7 posts."})
    ct, pt = cur["tweets_posted"], prev["tweets_posted"]
    if ct is not None and pt and cur["days"] >= 7 and prev["days"] > 0:
        # compare posts per day so a partial period is not read as a drop in pace
        cpace, ppace = ct / cur["days"], pt / prev["days"]
        if cpace < ppace * 0.5:
            out.append({"rule": "posting-volume-drop",
                        "evidence": f"{prev_k}: {pt} tweets in {prev['days']} days ({ppace:.1f}/day) -> "
                                    f"{cur_k}: {ct} tweets in {cur['days']} days ({cpace:.1f}/day)",
                        "threshold": "posts per day under half the previous period's pace (heuristic)",
                        "fix": f"Schedule at least {round(ppace * cur['days'])} posts for the next {cur['days']} days "
                               "(your previous pace)."})
    return out


def main():
    p = argparse.ArgumentParser(description="Track follower growth and engagement from a daily analytics CSV")
    p.add_argument("file", help="CSV file with daily analytics")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--period", choices=["daily", "weekly", "monthly"], default="weekly")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    try:
        d = load(a.file)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    rows = d["rows"]
    grouped = group(rows, a.period)
    periods, prev_end = {}, None
    for k, v in grouped.items():
        periods[k] = metrics(v, prev_end)
        prev_end = v[-1]["followers"]
    findings = find(periods)
    traj, pat = trajectory(rows), patterns(rows)
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    actions = [f["fix"] for f in findings][:3]
    res = {"verdict": verdict, "period": a.period, "rows_read": len(rows), "rows_skipped": d["skipped"],
           "columns_missing": d["missing"], "periods": periods, "trajectory": traj,
           "posting_patterns": pat, "findings": findings, "next_actions": actions}
    if fmt == "json":
        print(json.dumps(res, indent=2))
    else:
        out = [f"Read {a.file}: {len(rows)} days, {d['skipped']} skipped (bad date or followers)."]
        if d["missing"]:
            out.append("Columns absent (metrics shown as n/a, not zero): " + ", ".join(d["missing"]))
        out.append(f"\n{'Period':<25}{'Followers':>10}{'Growth':>8}{'Eng%':>7}{'Tweets':>7}")
        for k, m in periods.items():
            er = f"{m['engagement_rate']:.2f}" if m["engagement_rate"] is not None else "n/a"
            tw = m["tweets_posted"] if m["tweets_posted"] is not None else "n/a"
            out.append(f"{k:<25}{m['followers_end']:>10,}{m['follower_growth']:>+8,}{er:>7}{tw:>7}")
        if traj:
            out.append(f"\nTrajectory: {traj['recent_daily']:+.1f} followers/day recently; "
                       f"30-day linear projection {traj['projected_30d_linear']:,} ({traj['note']})")
        if pat["posting_frequency"]:
            out.append("Engagement by posting frequency: " + ", ".join(
                f"{k} {v['avg_engagement_rate']}% (n={v['days']})" for k, v in sorted(pat["posting_frequency"].items())))
        if findings:
            out.append("\nFindings:")
            for i, f in enumerate(findings, 1):
                out.append(f"  {i}. {f['rule']}: {f['evidence']}\n     rule: {f['threshold']}\n     fix: {f['fix']}")
            out.append("\nNext actions:")
            for i, x in enumerate(actions, 1):
                out.append(f"  {i}. {x}")
        out.append(f"\n{verdict if findings else 'PASS: latest period holds up against the previous one'}")
        print("\n".join(out))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
