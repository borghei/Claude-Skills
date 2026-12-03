#!/usr/bin/env python3
"""
Tweet Performance Analyzer

Reads an exported X/Twitter analytics CSV and reports which of YOUR tweets
under-performed against YOUR own median, which habits correlate with lower
engagement, and when your engagement is best. Nothing is compared to an
outside benchmark.

Columns (aliases in brackets): text [content], impressions, and either
engagements or likes+retweets+replies. Optional: created_at [date], type,
has_media, tweet_id. Lines starting with '#' are ignored.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 tweet_analyzer.py tweets.csv
    python3 tweet_analyzer.py tweets.csv --format json --top 5
"""

import argparse
import csv
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional

MIN_ROWS = 5            # heuristic: fewer tweets cannot show a pattern
MIN_GROUP = 5           # heuristic: min tweets on each side of a comparison
UNDER_RATIO = 0.5       # heuristic: finding when engagement rate < 50% of own median
DRAG_LIFT = -25.0       # heuristic: pattern flagged when lift <= -25%
URL_RE = re.compile(r"https?://\S+")
MEDIA_TYPES = {"image", "video", "gif", "photo"}
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class InputError(Exception):
    pass


def parse_datetime(s: str):
    """Return (datetime or None, has_time_of_day)."""
    s = (s or "").strip()
    if not s:
        return None, False
    for fmt, has_time in (("%Y-%m-%d %H:%M:%S", True), ("%Y-%m-%dT%H:%M:%S", True),
                          ("%Y-%m-%d %H:%M", True), ("%m/%d/%Y %H:%M", True),
                          ("%Y-%m-%dT%H:%M:%SZ", True), ("%Y-%m-%d", False),
                          ("%m/%d/%Y", False)):
        try:
            return datetime.strptime(s, fmt), has_time
        except ValueError:
            continue
    return None, False


def to_int(v) -> Optional[int]:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def load_tweets(path: str) -> Dict[str, Any]:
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
    text_col = "text" if "text" in cols else ("content" if "content" in cols else None)
    date_col = "created_at" if "created_at" in cols else ("date" if "date" in cols else None)
    has_eng = "engagements" in cols
    has_parts = any(c in cols for c in ("likes", "retweets", "replies"))
    missing = []
    if not text_col:
        missing.append("text (or content)")
    if "impressions" not in cols:
        missing.append("impressions")
    if not has_eng and not has_parts:
        missing.append("engagements (or likes/retweets/replies)")
    if missing:
        raise InputError("missing required column(s): " + ", ".join(missing)
                         + f"; found: {', '.join(cols)}")

    tweets, skipped = [], 0
    any_time = False
    for row in reader:
        imp = to_int(row.get("impressions"))
        if has_eng:
            eng = to_int(row.get("engagements"))
        else:
            parts = [to_int(row.get(c)) for c in ("likes", "retweets", "replies")]
            eng = sum(p for p in parts if p is not None) if any(p is not None for p in parts) else None
        text = (row.get(text_col) or "").strip()
        if imp is None or imp <= 0 or eng is None or not text:
            skipped += 1
            continue
        dt, has_time = (parse_datetime(row.get(date_col, "")) if date_col else (None, False))
        any_time = any_time or (dt is not None and has_time)
        ttype = (row.get("type") or "").strip().lower() or None
        if "has_media" in cols and (row.get("has_media") or "").strip():
            media = row["has_media"].strip().lower() in ("yes", "true", "1")
        elif ttype:
            media = ttype in MEDIA_TYPES
        else:
            media = None
        tweets.append({
            "tweet_id": (row.get("tweet_id") or "").strip(),
            "text": text, "created_at": dt, "impressions": imp, "engagements": eng,
            "engagement_rate": round(eng / imp * 100, 2), "type": ttype, "has_media": media,
        })
    return {"tweets": tweets, "skipped": skipped, "has_time": any_time,
            "engagements_derived": not has_eng, "has_dates": date_col is not None,
            "has_type": "type" in cols}


def mean(xs):
    return round(statistics.mean(xs), 2) if xs else None


def group_stats(tweets, keyfn):
    g = defaultdict(list)
    for t in tweets:
        k = keyfn(t)
        if k is not None:
            g[k].append(t["engagement_rate"])
    return {k: {"count": len(v), "avg_engagement_rate": mean(v)} for k, v in g.items()}


PATTERNS = {
    "has a question": lambda t: "?" in t,
    "contains a number": lambda t: bool(re.search(r"\d", URL_RE.sub("", t))),
    "contains a link": lambda t: bool(URL_RE.search(t)),
    "over 200 characters": lambda t: len(t) > 200,
    "contains a hashtag": lambda t: "#" in t,
}
PATTERN_FIX = {
    "has a question": "Questions are costing you here; end with a statement or a specific ask instead.",
    "contains a number": "Numbers are not helping; lead with the outcome in plain words.",
    "contains a link": "Keep the link out of the post body: post the text alone and put the URL in the first reply.",
    "over 200 characters": "Cut to the first sentence; test 10 posts under 200 characters and re-run this tool.",
    "contains a hashtag": "Drop the hashtags from the next 10 posts and re-run this tool to compare.",
}


def rewrite(text: str) -> str:
    """Concrete rewrite for an under-performing tweet, chosen by its most likely cause."""
    if URL_RE.search(text):
        body = re.sub(r"\s+", " ", URL_RE.sub("", text)).strip()
        return f"{body}\n[reply 1: {URL_RE.search(text).group(0)}]"
    if len(text) > 200:
        first = re.split(r"(?<=[.!?])\s+", text)[0]
        return first if len(first) < len(text) else text[:140].rstrip() + "..."
    if "?" not in text:
        return text.rstrip(".") + ". Which of these have you tried?"
    return text.rstrip("?") + "? Reply with your number."


def analyze(data: Dict[str, Any], top: int) -> Dict[str, Any]:
    tweets = data["tweets"]
    rates = [t["engagement_rate"] for t in tweets]
    med = statistics.median(rates)
    imps = [t["impressions"] for t in tweets]
    med_imp = statistics.median(imps)
    total_imp = sum(imps)
    total_eng = sum(t["engagements"] for t in tweets)
    overall = {
        "tweets_analyzed": len(tweets),
        "total_impressions": total_imp,
        "median_engagement_rate": round(med, 2),
        "pooled_engagement_rate": round(total_eng / total_imp * 100, 2),
        "median_impressions": med_imp,
    }
    findings = []

    # 1. Tweets that got reach but under-engaged (own-median heuristic)
    under = [t for t in tweets if t["impressions"] >= med_imp and t["engagement_rate"] < med * UNDER_RATIO]
    under.sort(key=lambda t: t["engagement_rate"])
    for t in under[:3]:
        findings.append({
            "rule": "under-engaged",
            "evidence": f'"{t["text"][:120]}" got {t["impressions"]:,} impressions but '
                        f'{t["engagement_rate"]:.2f}% engagement',
            "threshold": f"below {UNDER_RATIO:.0%} of your median {med:.2f}% with at least median reach (heuristic)",
            "fix": rewrite(t["text"]),
        })

    # 2. Habits that correlate with lower engagement
    patterns = {}
    for name, fn in PATTERNS.items():
        w = [t["engagement_rate"] for t in tweets if fn(t["text"])]
        wo = [t["engagement_rate"] for t in tweets if not fn(t["text"])]
        if len(w) >= MIN_GROUP and len(wo) >= MIN_GROUP and statistics.mean(wo) > 0:
            lift = (statistics.mean(w) - statistics.mean(wo)) / statistics.mean(wo) * 100
            patterns[name] = {"with_n": len(w), "without_n": len(wo),
                              "with_avg": mean(w), "without_avg": mean(wo), "lift_pct": round(lift, 1)}
            if lift <= DRAG_LIFT:
                findings.append({
                    "rule": "habit-correlates-with-lower-engagement",
                    "evidence": f"tweets that {name}: {mean(w)}% avg (n={len(w)}) vs {mean(wo)}% without (n={len(wo)})",
                    "threshold": f"lift <= {DRAG_LIFT:.0f}% with n >= {MIN_GROUP} on each side (heuristic, correlation only)",
                    "fix": PATTERN_FIX[name],
                })

    by_type = group_stats(tweets, lambda t: t["type"]) if data["has_type"] else {}
    media = {}
    flags = [t["has_media"] for t in tweets]
    if all(f is not None for f in flags):
        media = {"with_media": group_stats(tweets, lambda t: "m" if t["has_media"] else None).get("m"),
                 "without_media": group_stats(tweets, lambda t: "m" if not t["has_media"] else None).get("m")}

    times = {}
    if data["has_time"]:
        hours = group_stats(tweets, lambda t: f"{t['created_at'].hour:02d}:00" if t["created_at"] else None)
        times["best_hours"] = sorted(({"hour": h, **s} for h, s in hours.items() if s["count"] >= 3),
                                     key=lambda x: -x["avg_engagement_rate"])[:3]
    if data["has_dates"]:
        days = group_stats(tweets, lambda t: t["created_at"].strftime("%A") if t["created_at"] else None)
        times["by_day"] = {d: days[d] for d in DAYS if d in days}
        times["best_days"] = sorted(({"day": d, **s} for d, s in days.items() if s["count"] >= 3),
                                    key=lambda x: -x["avg_engagement_rate"])[:3]

    top_tweets = sorted(tweets, key=lambda t: -t["engagement_rate"])[:top]
    top_out = [{"text": t["text"], "engagement_rate": t["engagement_rate"],
                "impressions": t["impressions"]} for t in top_tweets]

    actions = []
    if under:
        actions.append(f"Post the rewrite above for \"{under[0]['text'][:50]}\" and compare its rate to {med:.2f}%.")
    for f in findings:
        if f["rule"].startswith("habit") and len(actions) < 3:
            actions.append(f["fix"])
    if times.get("best_days") and len(actions) < 3:
        actions.append(f"Schedule the next posts on {times['best_days'][0]['day']} "
                       f"({times['best_days'][0]['avg_engagement_rate']}% avg, n={times['best_days'][0]['count']}).")
    return {"overall": overall, "by_type": by_type, "media": media, "patterns": patterns,
            "times": times, "top_tweets": top_out, "findings": findings,
            "next_actions": actions[:3]}


def render(res, data, path):
    o = res["overall"]
    out = [f"Read {path}: {o['tweets_analyzed']} tweets analyzed, {data['skipped']} skipped "
           f"(missing text, impressions or engagement)."]
    if data["engagements_derived"]:
        out.append("No engagements column: engagements = likes + retweets + replies.")
    if not data["has_dates"]:
        out.append("No date column: posting-time analysis skipped.")
    elif not data["has_time"]:
        out.append("Dates have no time of day: hour analysis skipped, day-of-week only.")
    if not data["has_type"]:
        out.append("No type column: content-type analysis skipped.")
    out.append(f"\nMedian engagement rate {o['median_engagement_rate']}% | pooled {o['pooled_engagement_rate']}% "
               f"| median impressions {o['median_impressions']:,.0f}")
    if res["by_type"]:
        out.append("\nBy type (engagement rate, n):")
        for k, s in sorted(res["by_type"].items(), key=lambda x: -x[1]["avg_engagement_rate"]):
            out.append(f"  {k:<10} {s['avg_engagement_rate']}%  n={s['count']}")
    if res["times"].get("best_days"):
        out.append("\nBest days (n>=3): " + ", ".join(
            f"{d['day']} {d['avg_engagement_rate']}% (n={d['count']})" for d in res["times"]["best_days"]))
    if res["times"].get("best_hours"):
        out.append("Best hours (n>=3): " + ", ".join(
            f"{d['hour']} {d['avg_engagement_rate']}% (n={d['count']})" for d in res["times"]["best_hours"]))
    out.append("\nTop tweets:")
    for t in res["top_tweets"]:
        out.append(f"  [{t['engagement_rate']}%] {t['text'][:80]}")
    fs = res["findings"]
    if fs:
        out.append("\nFindings:")
        for i, f in enumerate(fs, 1):
            out.append(f"  {i}. {f['rule']}: {f['evidence']}\n     rule: {f['threshold']}\n     fix: {f['fix']}")
        out.append("\nNext actions:")
        for i, a in enumerate(res["next_actions"], 1):
            out.append(f"  {i}. {a}")
        out.append(f"\nFIX {len(fs)} issue{'s' if len(fs) != 1 else ''}")
    else:
        out.append("\nPASS: no tweet fell below half your median and no habit shows a clear drag.")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Analyze tweet performance from an exported CSV")
    p.add_argument("file", help="CSV file with tweet data")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--min-impressions", type=int, default=0, help="ignore tweets below this reach")
    p.add_argument("--top", type=int, default=5, help="top tweets to list (default 5)")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    try:
        data = load_tweets(a.file)
        if a.min_impressions > 0:
            data["tweets"] = [t for t in data["tweets"] if t["impressions"] >= a.min_impressions]
        if len(data["tweets"]) < MIN_ROWS:
            raise InputError(f"need at least {MIN_ROWS} usable tweets, found {len(data['tweets'])}")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    res = analyze(data, a.top)
    res["skipped_rows"] = data["skipped"]
    res["verdict"] = "PASS" if not res["findings"] else f"FIX {len(res['findings'])} issues"
    if fmt == "json":
        print(json.dumps(res, indent=2, default=str))
    else:
        print(render(res, data, a.file))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
