#!/usr/bin/env python3
"""
Account-history analyzer for community marketing.

Reads a CSV export of your own activity (date, community, type, promotional, score) and reports
the promotional share against a ratio you set, posting cadence per community, and engagement per
post against your own median. Nothing is fetched; the numbers are the ones you wrote down.

Usage:
    python3 account_history.py history.csv
    python3 account_history.py history.csv --max-promo-share 0.1 --min-items 10 --format json

CSV columns (header required, any order, case-insensitive):
    date          YYYY-MM-DD (a trailing time is ignored)
    community     name as you like it ("r/examplesaas", "Acme Discord")
    type          post | comment
    promotional   yes | no  (also true/false, y/n, 1/0)
    score         optional integer (upvotes, reactions); blank means not recorded, never zero

Thresholds are internal heuristics, not community rules; many communities state their own ratio, so
set --max-promo-share to theirs. A community with fewer than --min-items rows is reported as too few
to judge, not scored.

Exit codes: 0 clean, 1 findings, 2 unusable input (BLOCKED line on stderr).
"""

import argparse
import csv
import io
import math
import statistics
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

import community_cli as cc

YES, NO = {"yes", "y", "true", "1", "promotional"}, {"no", "n", "false", "0", "organic", ""}
H = "internal heuristic"


def parse_rows(raw: str, name: str) -> Tuple[List[Dict[str, Any]], List[str], bool]:
    reader = csv.DictReader(io.StringIO(raw))
    cols = [(c or "").strip().lower() for c in (reader.fieldnames or [])]
    missing = [c for c in ("date", "community", "type", "promotional") if c not in cols]
    if missing:
        raise cc.InputError(f"{name} is not an activity CSV: missing column(s) {', '.join(missing)}; header needs date,community,type,promotional[,score]")
    rows, skipped = [], []
    for n, rec in enumerate(reader, start=2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in rec.items() if k}
        try:
            d = datetime.fromisoformat(r["date"][:10]).date()
        except ValueError:
            skipped.append(f"line {n}: bad date \"{r['date']}\"")
            continue
        t, p = r["type"].lower(), r["promotional"].lower()
        if t not in ("post", "comment") or not r["community"] or p not in YES | NO:
            skipped.append(f"line {n}: unreadable type/community/promotional ({r['type']!r}, {r['community']!r}, {r['promotional']!r})")
            continue
        score: Optional[int] = None
        if r.get("score", "") != "":
            try:
                score = int(float(r["score"]))
            except ValueError:
                skipped.append(f"line {n}: score \"{r['score']}\" is not a number (row kept, score treated as missing)")
        rows.append({"date": d, "community": r["community"], "type": t, "promo": p in YES, "score": score, "line": n})
    if not rows or len(skipped) > len(rows):
        raise cc.InputError(f"{name}: only {len(rows)} readable row(s), {len(skipped)} unreadable (first: {skipped[0] if skipped else 'none'})")
    return rows, skipped, "score" in cols


def max_window(dates: List[date], days: int = 7) -> Tuple[int, Optional[date]]:
    best, start = 0, None
    ds = sorted(dates)
    for i, d in enumerate(ds):
        n = sum(1 for x in ds[i:] if x < d + timedelta(days=days))
        if n > best:
            best, start = n, d
    return best, start


def analyze(rows: List[Dict[str, Any]], o: argparse.Namespace, has_score_col: bool):
    findings: List[Dict[str, Any]] = []
    by: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by[r["community"]].append(r)
    table: List[Dict[str, Any]] = []
    judged: List[str] = []
    all_scored = [r["score"] for r in rows if r["type"] == "post" and r["score"] is not None]
    median_all = statistics.median(all_scored) if len(all_scored) >= o.min_posts else None

    def promo_check(label: str, items: List[Dict[str, Any]], weight: int) -> None:
        promo = sum(r["promo"] for r in items)
        share = promo / len(items)
        if share > o.max_promo_share:
            add = max(0, math.ceil(promo / o.max_promo_share) - len(items))
            findings.append(cc.finding("promo-share", H, label, f"{promo} of {len(items)} items promotional ({share:.0%}); limit {o.max_promo_share:.0%}",
                f"Add {add} genuine non-promotional comments or posts in {label} before the next promotional one (need {math.ceil(promo / o.max_promo_share)} items for {promo} promotional at {o.max_promo_share:.0%}).", weight=weight))

    if len(rows) >= o.min_items:
        promo_check("all communities", rows, 1)
    for name, items in sorted(by.items()):
        items.sort(key=lambda r: (r["date"], r["line"]))
        posts = [r for r in items if r["type"] == "post"]
        promo = sum(r["promo"] for r in items)
        span = (items[-1]["date"] - items[0]["date"]).days
        row = {"community": name, "items": len(items), "posts": len(posts), "promotional": promo,
               "share": None, "first": items[0]["date"].isoformat(), "last": items[-1]["date"].isoformat(),
               "posts_per_30d": None, "median_score": None}
        if len(items) >= o.min_items:
            row["share"] = round(promo / len(items), 3)
            judged.append(name)
            if name and len(by) > 0:
                promo_check(name, items, 2)
        if span >= 14 and posts:
            row["posts_per_30d"] = round(len(posts) * 30 / span, 1)
        w_promo, start = max_window([r["date"] for r in items if r["promo"]])
        if w_promo > o.max_promo_per_week:
            findings.append(cc.finding("promo-burst", H, name, f"{w_promo} promotional items within 7 days starting {start}; limit {o.max_promo_per_week}",
                f"Space promotional items at least {math.ceil(7 / o.max_promo_per_week)} days apart in {name}.", weight=2))
        w_posts, pstart = max_window([r["date"] for r in posts])
        if w_posts > o.max_posts_per_week:
            findings.append(cc.finding("post-burst", H, name, f"{w_posts} posts within 7 days starting {pstart}; limit {o.max_posts_per_week}",
                f"Hold posts to {o.max_posts_per_week} a week in {name}; answer other people's threads in between.", weight=1))
        if items[0]["promo"]:
            findings.append(cc.finding("lurk-first", H, name, f"first activity on {items[0]['date']} was promotional ({items[0]['type']})",
                f"For new communities, comment helpfully for a couple of weeks before any promotional post; for {name}, start with answers to other people's questions.", weight=2))
        scored = [r["score"] for r in posts if r["score"] is not None]
        if scored:
            row["median_score"] = statistics.median(scored)
        if median_all and len(scored) >= o.min_posts and statistics.median(scored) < o.low_engagement * median_all:
            findings.append(cc.finding("low-engagement", H, name, f"median post score {statistics.median(scored):g} over {len(scored)} posts vs your overall median {median_all:g} (below {o.low_engagement:.0%})",
                f"Compare {name} with your best community: post the formats that scored above {median_all:g} there, or drop {name} for now.", weight=1))
        table.append(row)
    pr = [r["score"] for r in rows if r["type"] == "post" and r["promo"] and r["score"] is not None]
    np_ = [r["score"] for r in rows if r["type"] == "post" and not r["promo"] and r["score"] is not None]
    if len(pr) >= o.min_posts and len(np_) >= o.min_posts and statistics.median(pr) < o.low_engagement * statistics.median(np_):
        findings.append(cc.finding("promo-engagement", H, "promotional vs other posts", f"promotional median {statistics.median(pr):g} ({len(pr)} posts) vs other posts {statistics.median(np_):g} ({len(np_)} posts)",
            "Reframe promotional posts as a story or lesson that happens to mention the product; do not post more of the same format.", weight=2))
    return findings, table, median_all, judged


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Analyze your own community activity CSV. Offline; fetches nothing.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", help="activity CSV: date,community,type,promotional[,score]")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--max-promo-share", type=float, default=0.10, help="promotional share limit, 0-1 (default 0.10; use the community's own ratio)")
    ap.add_argument("--min-items", type=int, default=10, help="rows needed before a share is judged (default 10)")
    ap.add_argument("--min-posts", type=int, default=3, help="scored posts needed before engagement is judged (default 3)")
    ap.add_argument("--max-promo-per-week", type=int, default=2)
    ap.add_argument("--max-posts-per-week", type=int, default=3)
    ap.add_argument("--low-engagement", type=float, default=0.5, help="flag when a median is below this fraction of the comparison median (default 0.5)")
    o = ap.parse_args(argv)
    try:
        if not 0 < o.max_promo_share <= 1:
            raise cc.InputError("--max-promo-share must be between 0 and 1")
        raw = cc.read_file(o.input, "history CSV")
        rows, skipped, has_score = parse_rows(raw, o.input)
    except cc.InputError as exc:
        return cc.blocked(str(exc))
    findings, table, median_all, judged = analyze(rows, o, has_score)
    unscored = sum(1 for r in rows if r["type"] == "post" and r["score"] is None)
    read = (f"Read {o.input}: {len(rows)} rows, {len(table)} communities, {sum(r['type'] == 'post' for r in rows)} posts"
            + (f", {len(skipped)} unreadable row(s) skipped" if skipped else "")
            + ("" if has_score else "; no score column, engagement not analyzed")
            + (f"; {unscored} post(s) with no score excluded from engagement" if has_score and unscored else ""))
    notes = [f"{t['community']}: {t['items']} item(s), under {o.min_items}; promotional share not judged" for t in table if t["share"] is None]
    notes += skipped[:5]
    if median_all is None and has_score:
        notes.append(f"overall engagement median: fewer than {o.min_posts} scored posts; not computed")
    report = {"verdict": cc.verdict(findings), "read": read, "findings": findings, "communities": table,
              "overall_median_post_score": median_all, "not_judged": notes, "next_actions": cc.next_actions(findings)}
    lines = ["Per community (items / promotional / share / posts per 30 days / median post score):"]
    for t in table:
        s = "n/a" if t["share"] is None else f"{t['share']:.0%}"
        c = "n/a" if t["posts_per_30d"] is None else t["posts_per_30d"]
        m = "missing" if t["median_score"] is None else f"{t['median_score']:g}"
        lines.append(f"  {t['community']}: {t['items']} / {t['promotional']} / {s} / {c} / {m}  ({t['first']} to {t['last']})")
    extra = ["\n".join(lines)]
    if notes:
        extra.append("Not judged:\n" + "\n".join(f"  - {n}" for n in notes))
    for f in findings:
        f.pop("weight", None) if o.format == "json" else None
    return cc.emit(report, o.format, extra)


if __name__ == "__main__":
    sys.exit(main())
