#!/usr/bin/env python3
"""Engagement calculator: judge your own posts against your own baseline.

Reads a posts file (JSON), computes engagement rate per post and per format,
and flags posts and formats that fall well below the account's own median.
No invented industry benchmarks: the comparison is internal.

Usage:
    python3 engagement_calculator.py posts.json
    python3 engagement_calculator.py posts.json --format json
    cat posts.json | python3 engagement_calculator.py -

Input JSON:
    {"platform": "linkedin", "posts": [
      {"id": "1", "type": "carousel", "impressions": 8500, "likes": 280,
       "comments": 45, "shares": 32, "saves": 18, "clicks": 95, "date": "2026-03-01"}]}

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

PLATFORMS = {"linkedin", "twitter", "instagram", "tiktok", "facebook"}
METRICS = ("likes", "comments", "shares", "saves", "clicks")
MIN_POSTS = 3                 # fewer rows cannot define a baseline
LOW_VS_MEDIAN = 0.6           # heuristic: below 60% of your median rate is a laggard
MIN_FORMAT_POSTS = 2          # format verdicts need at least 2 posts
LOW_COMMENT_RATIO = 0.05      # heuristic: comments per like across the set


class InputError(Exception):
    pass


def fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def load(args):
    try:
        raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {args.file}: {e}")
    if not raw.strip():
        raise InputError("input is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise InputError(f"not valid JSON ({e})")
    if not isinstance(data, dict) or not isinstance(data.get("posts"), list):
        raise InputError('expected an object with a "posts" list')
    platform = str(data.get("platform", "")).lower()
    if platform not in PLATFORMS:
        raise InputError(f'"platform" must be one of {sorted(PLATFORMS)} (got {data.get("platform")!r})')
    if not data["posts"]:
        raise InputError('"posts" is empty')
    return platform, data["posts"]


def num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
        return None
    return v


def parse_posts(posts):
    ok, skipped = [], []
    for i, p in enumerate(posts, 1):
        pid = str(p.get("id", f"row {i}")) if isinstance(p, dict) else f"row {i}"
        if not isinstance(p, dict):
            skipped.append({"id": pid, "reason": "not an object"})
            continue
        imp = num(p.get("impressions"))
        if not imp:
            skipped.append({"id": pid, "reason": f"impressions missing or not a positive number ({p.get('impressions')!r})"})
            continue
        vals = {m: num(p.get(m, 0)) for m in METRICS}
        bad = [m for m, v in vals.items() if v is None]
        if bad:
            skipped.append({"id": pid, "reason": f"non-numeric {', '.join(bad)}"})
            continue
        total = sum(vals.values())
        ok.append({
            "id": pid, "type": (str(p["type"]).strip() or None) if p.get("type") is not None else None,
            "has_comments": "comments" in p, "date": str(p.get("date", "")),
            "impressions": imp, "engagements": total,
            "rate": round(total / imp * 100, 2), **vals,
        })
    return ok, skipped


def analyze(platform, posts):
    ok, skipped = parse_posts(posts)
    findings = []
    for s in skipped:
        findings.append({
            "rule": "unparseable row", "quote": f'{s["id"]}: {s["reason"]}',
            "threshold": "each post needs a positive numeric impressions value",
            "fix": f'Fill in impressions for "{s["id"]}" from the platform analytics export, or delete the row.',
        })
    if len(ok) < MIN_POSTS:
        raise InputError(f"only {len(ok)} usable post(s); need at least {MIN_POSTS} to form a baseline")

    rates = [p["rate"] for p in ok]
    median = statistics.median(rates)
    total_imp = sum(p["impressions"] for p in ok)
    overall = round(sum(p["engagements"] for p in ok) / total_imp * 100, 2)

    untyped = [p for p in ok if not p["type"]]
    fmt = {}
    for p in ok:
        if not p["type"]:
            continue
        f = fmt.setdefault(p["type"], {"posts": 0, "impressions": 0, "engagements": 0})
        f["posts"] += 1; f["impressions"] += p["impressions"]; f["engagements"] += p["engagements"]
    for f in fmt.values():
        f["rate"] = round(f["engagements"] / f["impressions"] * 100, 2)
    ranked = sorted(((k, v) for k, v in fmt.items() if v["posts"] >= MIN_FORMAT_POSTS),
                    key=lambda kv: -kv[1]["rate"])
    best = ranked[0] if ranked else None

    floor = median * LOW_VS_MEDIAN
    for p in sorted(ok, key=lambda x: x["rate"]):
        if p["rate"] < floor:
            fix = f'Do not repeat the "{p["type"]}" treatment of post {p["id"]} as is.' if p["type"] else f'Review the hook and topic of post {p["id"]}; it has no "type", so no format comparison is possible.'
            if best and p["type"] and best[0] != p["type"]:
                fix = (f'Post {p["id"]} ({p["type"]}) reached {p["rate"]}%; your {best[0]} posts average '
                       f'{best[1]["rate"]}%. Redo the topic as a {best[0]}.')
            findings.append({
                "rule": "post below your own baseline",
                "quote": f'post {p["id"]} ({p["type"] or "no type"}, {p["date"] or "no date"}): {p["rate"]}% on {int(p["impressions"])} impressions',
                "threshold": f"under {LOW_VS_MEDIAN:.0%} of your median {median:.2f}% = {floor:.2f}% (heuristic)",
                "fix": fix,
            })
    withc = [p for p in ok if p["has_comments"]]
    likes = sum(p["likes"] for p in withc); comments = sum(p["comments"] for p in withc)
    if likes and comments / likes < LOW_COMMENT_RATIO:
        findings.append({
            "rule": "few comments relative to likes",
            "quote": f"{int(comments)} comments vs {int(likes)} likes ({comments / likes:.3f} per like)",
            "threshold": f"under {LOW_COMMENT_RATIO} comments per like (heuristic)",
            "fix": "End the next 3 posts with one specific question that can be answered in one line, and reply to every comment in the first hour.",
        })
    for k, v in fmt.items():
        if v["posts"] >= MIN_FORMAT_POSTS and v["rate"] < floor and not any(k in x["quote"] for x in findings if x["rule"].startswith("post below")):
            findings.append({
                "rule": "format below your own baseline",
                "quote": f'{k}: {v["rate"]}% across {v["posts"]} posts',
                "threshold": f"under {floor:.2f}% (heuristic)",
                "fix": f"Cut {k} posts from the next 2 weeks and replace them with " + (best[0] if best else "your best format") + ".",
            })

    actions = []
    if untyped:
        actions.append(f'Add a "type" (carousel, text, video ...) to {len(untyped)} post(s) to enable format comparison.')
    if best:
        actions.append(f'Shift the next 2 weeks toward {best[0]} ({best[1]["rate"]}% over {best[1]["posts"]} posts).')
    if any(f["rule"] == "unparseable row" for f in findings):
        actions.append("Complete the rows listed as unparseable, then re-run.")
    if any(f["rule"].startswith("post below") for f in findings):
        actions.append("Review the lowest posts for hook and format before reusing the topic.")
    return {
        "platform": platform,
        "read": {"posts_total": len(posts), "posts_used": len(ok), "posts_skipped": len(skipped)},
        "median_rate": round(median, 2), "overall_rate": overall,
        "by_format": fmt,
        "posts": sorted(ok, key=lambda x: -x["rate"]),
        "findings": findings,
        "next_actions": actions[:3], "posts_without_type": len(untyped),
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "note": "Comparisons are against your own posts. No external benchmark is applied.",
    }


def render(r):
    L = [f"# Engagement report ({r['platform']})", "",
         f"Read {r['read']['posts_used']} of {r['read']['posts_total']} posts "
         f"({r['read']['posts_skipped']} skipped). Median rate {r['median_rate']}%, overall {r['overall_rate']}%.", "",
         "| Format | Posts | Rate |", "|---|---|---|"]
    for k, v in sorted(r["by_format"].items(), key=lambda kv: -kv[1]["rate"]):
        L.append(f"| {k} | {v['posts']} | {v['rate']}% |")
    if r["findings"]:
        L += ["", "## Findings"]
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. {f['rule']}: {f['quote']}", f"   - Threshold: {f['threshold']}", f"   - Fix: {f['fix']}"]
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    L += ["", r["note"], r["verdict"]]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser(description="Compute engagement rates and flag posts below your own baseline.")
    ap.add_argument("file", nargs="?", help='posts JSON file, or "-" for stdin')
    ap.add_argument("--input", dest="file_opt", help="same as the positional file")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", dest="json_alias", help="alias for --format json")
    args = ap.parse_args()
    args.file = args.file_opt or args.file
    if not args.file:
        fail("no input file given (pass a posts JSON file or - for stdin)")
    try:
        platform, posts = load(args)
        result = analyze(platform, posts)
    except InputError as e:
        fail(str(e))
    if args.format == "json" or args.json_alias:
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    sys.exit(1 if result["findings"] else 0)


if __name__ == "__main__":
    main()
