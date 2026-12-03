#!/usr/bin/env python3
"""
Review audit: reply rate, reply latency, unanswered negative reviews and rating trend.

Reads your reviews export (CSV) and reports how many reviews got an owner reply, how long replies
took, which low-rated reviews are still unanswered, and whether the rating is falling. Google
publishes no reply-rate or latency target, so every threshold here is an internal heuristic read
from references/local-seo-rules.json (change it, or pass --rules).

Usage:
    python3 review_audit.py reviews.csv
    python3 review_audit.py reviews.csv --as-of 2026-12-01 --format json

Reviews (CSV): date, rating, text, replied (yes/no), reply_date. Column names such as stars, comment,
response_date are understood. A blank "replied" cell counts as unknown, not as unreplied.
The trend compares the last 90 days with the 90 days before them, ending on the newest review date
(or --as-of), so the same file always gives the same answer.

Exit codes: 0 healthy, 1 findings, 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
import statistics
from datetime import timedelta
from typing import Any, Dict, List

import local_cli as cli

ALIASES = {"review_date": "date", "created": "date", "time": "date", "stars": "rating", "star_rating": "rating",
           "score": "rating", "comment": "text", "review": "text", "review_text": "text", "body": "text",
           "responded": "replied", "owner_replied": "replied", "has_reply": "replied", "reply": "replied",
           "response_date": "reply_date", "replied_date": "reply_date", "owner_reply_date": "reply_date"}
YES = {"yes", "y", "true", "1", "replied", "x"}
NO = {"no", "n", "false", "0", "none"}


def stars(n: float) -> str:
    return f"{n:g} star" + ("" if n == 1 else "s")


def read_reviews(table: Dict[str, Any], not_read: List[str]) -> List[Dict[str, Any]]:
    cols, out, bad = table["columns"], [], []
    for r in table["rows"]:
        try:
            rating = float(r.get("rating", "").replace(",", "."))
            if not 1 <= rating <= 5:
                raise ValueError
        except ValueError:
            bad.append(f"line {r['_line']} rating {r.get('rating', '')!r}")
            continue
        d, rd = cli.parse_date(r.get("date")), cli.parse_date(r.get("reply_date"))
        flag = (r.get("replied") or "").strip().lower()
        if flag in YES or rd:
            replied = True
        elif flag in NO:
            replied = False
        else:
            replied = None
        out.append({"line": r["_line"], "rating": rating, "date": d, "reply_date": rd, "replied": replied,
                    "text": r.get("text", ""), "raw_date": r.get("date", ""), "raw_reply": r.get("reply_date", "")})
    if bad:
        not_read.append(f"{len(bad)} row(s) skipped, rating not 1-5: " + "; ".join(bad[:3]) + (" ..." if len(bad) > 3 else ""))
    if "date" not in cols:
        not_read.append("no date column, so latency and trend were not assessed")
    if "replied" not in cols and "reply_date" not in cols:
        not_read.append("no replied or reply_date column, so reply rate and latency were not assessed")
    elif sum(1 for x in out if x["replied"] is None):
        not_read.append(f"{sum(1 for x in out if x['replied'] is None)} review(s) with a blank replied cell: excluded from the reply rate")
    if not out:
        raise cli.InputError("no review row has a usable 1-5 rating")
    return out


def check_replies(revs: List[Dict[str, Any]], rules: Dict[str, Any], findings: List[Dict[str, Any]],
                  not_read: List[str], result: Dict[str, Any]) -> None:
    cfg = rules["reviews"]
    known = [r for r in revs if r["replied"] is not None]
    if not known:
        return
    replied = [r for r in known if r["replied"]]
    rate = len(replied) / len(known)
    result["reply_rate"] = round(rate, 3)
    if rate < cfg["min_reply_rate"]:
        findings.append(cli.finding(
            "reply-rate-low", "reviews.replied", f"{len(replied)} of {len(known)} reviews replied ({rate:.0%})",
            f"at least {cfg['min_reply_rate']:.0%} replied. {cfg['note']}",
            f"Reply to the {len(known) - len(replied)} unanswered reviews, starting with the queue below.",
            impact=3, heuristic=True))
    low = [r for r in known if not r["replied"] and r["rating"] <= cfg["low_rating_max"]]
    if low:
        shown = "; ".join(f'line {r["line"]} {stars(r["rating"])} "{cli.clip(r["text"], 50)}"' for r in low[:3])
        findings.append(cli.finding(
            "unanswered-negative-review", "reviews.replied", f"{len(low)} review(s) at {cfg['low_rating_max']} stars or less with no reply: {shown}",
            f"every review rated {cfg['low_rating_max']} stars or lower gets a reply (internal heuristic)",
            "Reply to each: acknowledge the specific problem, say what you changed or will check, offer an offline contact. "
            "Do not offer incentives to change the review.", impact=3, heuristic=True))
    lat, undated = [], 0
    for r in replied:
        if r["date"] and r["reply_date"]:
            days = (r["reply_date"] - r["date"]).days
            if days < 0:
                not_read.append(f'line {r["line"]}: reply_date {r["raw_reply"]!r} is before review date {r["raw_date"]!r}, skipped')
            else:
                lat.append((days, r))
        else:
            undated += 1
    if undated:
        not_read.append(f"{undated} replied review(s) lack a readable date or reply_date: left out of latency")
    if lat:
        med = statistics.median(d for d, _ in lat)
        result["median_reply_days"] = med
        slow = sorted((x for x in lat if x[0] > cfg["max_single_reply_days"]), key=lambda x: -x[0])
        if med > cfg["max_median_reply_days"]:
            findings.append(cli.finding(
                "reply-latency-high", "reviews.reply_date", f"median {med:g} days over {len(lat)} replies",
                f"median reply within {cfg['max_median_reply_days']} days. {cfg['note']}",
                f"Set a standing slot to answer new reviews within {cfg['max_median_reply_days']} days.", impact=2, heuristic=True))
        if slow:
            findings.append(cli.finding(
                "reply-very-late", "reviews.reply_date",
                "; ".join(f'line {r["line"]}: {d} days' for d, r in slow[:3]) + (f" (+{len(slow) - 3} more)" if len(slow) > 3 else ""),
                f"no reply later than {cfg['max_single_reply_days']} days after the review (internal heuristic)",
                "Check why these waited: route review alerts to a named person.", impact=1, heuristic=True))


def check_trend(revs: List[Dict[str, Any]], rules: Dict[str, Any], args: argparse.Namespace,
                findings: List[Dict[str, Any]], not_read: List[str], result: Dict[str, Any]) -> None:
    cfg = rules["reviews"]
    dated = [r for r in revs if r["date"]]
    if not dated:
        return
    anchor = cli.parse_date(args.as_of) if args.as_of else max(r["date"] for r in dated)
    if anchor is None:
        raise cli.InputError(f"--as-of {args.as_of!r} is not a date (use YYYY-MM-DD)")
    w = timedelta(days=cfg["trend_window_days"])
    recent = [r for r in dated if anchor - w < r["date"] <= anchor]
    prior = [r for r in dated if anchor - 2 * w < r["date"] <= anchor - w]
    result["trend_anchor"] = str(anchor)
    need = cfg["trend_min_reviews_per_window"]
    if len(recent) < need or len(prior) < need:
        not_read.append(f"rating trend not assessed: {len(recent)} reviews in the last {w.days} days and {len(prior)} in the {w.days} before, each window needs {need}")
    else:
        mr, mp = statistics.mean(r["rating"] for r in recent), statistics.mean(r["rating"] for r in prior)
        result["trend"] = {"recent_mean": round(mr, 2), "recent_n": len(recent), "prior_mean": round(mp, 2), "prior_n": len(prior)}
        if mp - mr >= cfg["trend_drop_stars"]:
            worst = min(recent, key=lambda r: (r["rating"], r["date"]))
            findings.append(cli.finding(
                "rating-decline", "reviews.rating", f'{mp:.2f} (n={len(prior)}) -> {mr:.2f} (n={len(recent)}); lowest recent: line {worst["line"]} {stars(worst["rating"])} "{cli.clip(worst["text"], 60)}"',
                f"drop of {cfg['trend_drop_stars']} stars or more between consecutive {w.days}-day windows (internal heuristic, small samples swing)",
                "Read the recent 1-3 star reviews, group the complaints by cause, and fix or answer the top cause.",
                impact=2, heuristic=True))
    if args.as_of:
        age = (anchor - max(r["date"] for r in dated)).days
        if age > cfg["stale_after_days"]:
            findings.append(cli.finding("no-recent-reviews", "reviews.date", f"newest review is {age} days before {anchor}",
                                        f"a review within {cfg['stale_after_days']} days (internal heuristic)",
                                        "Ask recent customers for a review with your profile's review link; never pay or gate by rating.",
                                        impact=1, heuristic=True))


def render(result: Dict[str, Any]) -> List[str]:
    lines = []
    if "reply_rate" in result:
        lines.append(f"Reply rate: {result['reply_rate']:.0%}" + (f", median reply time {result['median_reply_days']:g} day(s)" if "median_reply_days" in result else ""))
    if "trend" in result:
        t = result["trend"]
        lines.append(f"Rating trend: {t['prior_mean']:.2f} (n={t['prior_n']}) -> {t['recent_mean']:.2f} (n={t['recent_n']}), windows ending {result['trend_anchor']}")
    if result["queue"]:
        lines.append("")
        lines += ["Reply queue (lowest rating first, then oldest):"]
        lines += [f"  line {q['line']}: {stars(q['rating'])}, {q['date']}: \"{q['text']}\"" for q in result["queue"]]
    if "trend" not in result:
        lines += ["", "Rating trend: not assessed."]
    if "recency" in result:
        lines += ["", result["recency"]]
    return lines


def main() -> int:
    ap = argparse.ArgumentParser(description="Audit review replies, latency and rating trend from a reviews CSV.",
                                 epilog="Exit codes: 0 healthy, 1 findings, 2 unusable input.")
    ap.add_argument("reviews", help="reviews CSV (date, rating, text, replied, reply_date)")
    ap.add_argument("--as-of", help="reference date YYYY-MM-DD for the trend and recency (default: newest review)")
    ap.add_argument("--rules", help="rules JSON overriding references/local-seo-rules.json")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    args = ap.parse_args()
    table = cli.load_csv(args.reviews, ALIASES, ("rating",))
    rules = cli.load_rules(args.rules)
    not_read: List[str] = []
    revs = read_reviews(table, not_read)
    findings: List[Dict[str, Any]] = []
    result: Dict[str, Any] = {}
    check_replies(revs, rules, findings, not_read, result)
    check_trend(revs, rules, args, findings, not_read, result)
    open_ = sorted((r for r in revs if r["replied"] is False), key=lambda r: (r["rating"], r["date"] or cli.parse_date("2100-01-01")))
    result["queue"] = [{"line": r["line"], "rating": r["rating"], "date": r["raw_date"] or "no date",
                        "text": cli.clip(r["text"], 90)} for r in open_[:5]]
    if not args.as_of:
        result["recency"] = "Recency not assessed (pass --as-of YYYY-MM-DD to check for a stale profile)."
    report = cli.build_report("review_audit", args.reviews,
                              {"reviews": len(revs), "mean rating": round(statistics.mean(r["rating"] for r in revs), 2),
                               "dated": sum(1 for r in revs if r["date"])}, not_read, findings, result)
    return cli.emit(report, args.format, render)


if __name__ == "__main__":
    cli.run(main)
