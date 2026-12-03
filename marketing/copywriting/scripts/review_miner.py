#!/usr/bin/env python3
"""
Review Miner: voice-of-customer message map from your own reviews.

Reads a reviews CSV (G2, app store or Amazon style export) and builds a message map from the
customers' own words: recurring pains, desired outcomes, objections and phrases worth reusing.
Every entry carries a count, a split by rating band (positive 4-5, mixed 3, negative 1-2) and
quoted evidence with its source, rating and date. Thin data is flagged instead of overclaimed.

Usage:
    python3 review_miner.py reviews.csv
    python3 review_miner.py reviews.csv --brand ledgerline --format json
    python3 review_miner.py --help

Input: CSV with a header row. Recognised columns (case-insensitive, first match wins):
    text    text, review, review text, body, comment, content, review body
            (G2-style "What do you like best ..." / "What do you dislike ..." columns are joined)
    rating  rating, stars, star rating, score, overall rating   (1-5; "4/5" and "4 stars" are read)
    source  source, platform, site, store           (missing: reported as "unknown")
    date    date, review date, created, created at, posted

Theme matching is keyword and phrase matching (internal heuristic), not a language model: it
finds sentences that look like a pain, an outcome or an objection. Read the quoted evidence
before you write a line of copy from it. Outcome themes are mined only from positive, mixed and
unrated reviews (a "no more" in a 1-star review is rarely an outcome).

Exit codes: 0 enough data, nothing to fix; 1 findings (thin or lopsided data) -- the map is
still printed; 2 unusable input (missing, empty, not a reviews CSV).
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_lexicon import *  # noqa: F401,F403,E402
from review_reader import Unusable, read_reviews  # noqa: E402
from review_mining import mine_themes, mine_phrases, clip, cite, key_text  # noqa: E402


# ---------------------------------------------------------------- findings

def build_findings(reviews, dups, skipped, meta, args):
    n = len(reviews)
    F = []
    if n < args.min_reviews:
        F.append({
            "rule": "thin-data", "quote": f"{n} usable review(s) read",
            "why": f"under {args.min_reviews} reviews (internal heuristic; set --min-reviews): at this size one angry or "
                   f"glowing reviewer is a double-digit share, so counts are leads, not findings",
            "fix": f"Export more reviews (a longer date range, or add a second source) before writing copy from this map; "
                   f"until then use the quotes as interview prompts, not as claims.",
        })
    bands = Counter(r["band"] for r in reviews)
    for b in ("positive", "mixed", "negative"):
        c = bands.get(b, 0)
        if c < MIN_BAND:
            ex = next((r for r in reviews if r["band"] == b), None)
            q = f"line {ex['line']}: \"{clip(ex['text'], 90)}\"" if ex else f"no {b} reviews in the file"
            what = {"positive": "outcomes and reusable phrases", "mixed": "the trade-offs people accept",
                    "negative": "objections"}[b]
            F.append({
                "rule": f"thin-band-{b}", "quote": q,
                "why": f"{c} {b} review(s), under {MIN_BAND} (internal heuristic): {what} cannot be mined reliably "
                       f"from that band",
                "fix": f"Add more {b}-band reviews (filter your export by rating) or treat {what} as unconfirmed.",
            })
    unrated = bands.get("unrated", 0)
    if unrated / n > MAX_UNRATED_SHARE:
        ex = next(r for r in reviews if r["band"] == "unrated")
        why = ex["rating_note"] or "rating missing"
        F.append({
            "rule": "ratings-missing", "quote": f"line {ex['line']}: {why}",
            "why": f"{unrated} of {n} reviews have no usable rating (over {int(MAX_UNRATED_SHARE * 100)}%, internal "
                   f"heuristic), so the band split is unreliable; they are counted as unrated, never as 0 stars",
            "fix": "Re-export with the star rating column, or add ratings by hand for the rows you will quote.",
        })
    short = [r for r in reviews if len(re.findall(r"[A-Za-z']+", r["text"])) < 4]
    if short and len(short) / n > MAX_SHORT_SHARE:
        F.append({
            "rule": "mostly-short-reviews", "quote": f"line {short[0]['line']}: \"{short[0]['text']}\"",
            "why": f"{len(short)} of {n} reviews are under 4 words (over {int(MAX_SHORT_SHARE * 100)}%, internal heuristic): "
                   f"nothing to mine beyond the rating",
            "fix": "Export the long-form fields (G2 'like best' / 'dislike', Amazon review body) instead of the title only.",
        })
    if dups and len(dups) / (n + len(dups)) > MAX_DUP_SHARE:
        d = dups[0]
        F.append({
            "rule": "duplicate-reviews", "quote": f"line {d['line']}: \"{clip(d['text'], 90)}\"",
            "why": f"{len(dups)} duplicate review(s) dropped out of {n + len(dups)} (over {int(MAX_DUP_SHARE * 100)}%, "
                   f"internal heuristic): the export probably overlaps",
            "fix": "Re-export one non-overlapping date range per source so counts are not inflated.",
        })
    return F


# ---------------------------------------------------------------- report

def next_actions(findings, mm):
    acts = []
    if findings:
        acts.append("Fix the data first: " + findings[0]["fix"])
    def top(cat):
        rec = [t for t in mm[cat] if t["strength"] == "recurring"]
        return rec[0] if rec else None
    t = top("outcomes")
    if t:
        acts.append(f"Draft 3 headline options around \"{t['theme']}\" using this quote's wording: \"{t['evidence'][0]['quote']}\"")
    t = top("pains")
    if t:
        acts.append(f"Rewrite the hero problem line around \"{t['theme']}\" ({t['reviews']} reviews), e.g. from: \"{t['evidence'][0]['quote']}\"")
    t = top("objections")
    if t:
        acts.append(f"Add an FAQ or CTA-adjacent answer for \"{t['theme']}\" ({t['reviews']} reviews); check it against the product first")
    if not acts:
        acts.append("No recurring theme found: read the reviews yourself and rerun with more data")
    return acts[:3]


def main():
    ap = argparse.ArgumentParser(description="Mine a reviews CSV into a voice-of-customer message map (pains, "
                                             "outcomes, objections, phrases) with quoted evidence.")
    ap.add_argument("input", help="Reviews CSV (columns: source, rating, date, text; common aliases accepted)")
    ap.add_argument("--min-reviews", type=int, default=DEFAULT_MIN_REVIEWS,
                    help=f"below this many reviews the data is flagged thin (default {DEFAULT_MIN_REVIEWS}, internal heuristic)")
    ap.add_argument("--min-theme", type=int, default=DEFAULT_MIN_THEME,
                    help=f"reviews a theme needs to count as recurring (default {DEFAULT_MIN_THEME})")
    ap.add_argument("--min-phrase", type=int, default=DEFAULT_MIN_PHRASE,
                    help=f"reviews a phrase needs before it is offered for reuse (default {DEFAULT_MIN_PHRASE})")
    ap.add_argument("--brand", default="", help="Your product or company name; phrases containing it are left out")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    try:
        reviews, skipped, meta = read_reviews(args.input)
    except Unusable as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2

    seen, uniq, dups = {}, [], []
    for r in reviews:
        k = key_text(r["text"])
        if k in seen:
            dups.append(r)
        else:
            seen[k] = r
            uniq.append(r)
    reviews = uniq
    brand_words = {w for w in re.findall(r"[a-z0-9']+", args.brand.lower())}

    findings = build_findings(reviews, dups, skipped, meta, args)
    mm = {
        "pains": mine_themes(reviews, "pains", PAINS, args.min_theme),
        "outcomes": mine_themes(reviews, "outcomes", OUTCOMES, args.min_theme),
        "objections": mine_themes(reviews, "objections", OBJECTIONS, args.min_theme),
        "phrases": mine_phrases(reviews, args.min_phrase, brand_words),
    }
    themed = set()
    for cat, themes in (("pains", PAINS), ("objections", OBJECTIONS)):
        rx = [re.compile(x, re.I) for _, x in themes]
        for i, r in enumerate(reviews):
            if any(x.search(r["text"]) for x in rx):
                themed.add(i)
    unmapped_neg = [r for i, r in enumerate(reviews) if r["band"] == "negative" and i not in themed]

    n = len(reviews)
    bands = Counter(r["band"] for r in reviews)
    sources = Counter(r["source"] for r in reviews)
    dates = sorted(r["date"] for r in reviews if r["date"])
    read = {
        "file": args.input, "reviews": n, "duplicates_dropped": len(dups), "rows_skipped_empty": len(skipped),
        "sources": dict(sources.most_common()),
        "bands": {b: bands.get(b, 0) for b in BANDS},
        "date_range": [dates[0], dates[-1]] if dates else None,
        "dated": len(dates), "undated": n - len(dates),
    }
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    actions = next_actions(findings, mm)
    report = {"verdict": verdict, "read": read, "findings": findings, "message_map": mm,
              "unmapped_negative_reviews": [{"line": r["line"], "quote": clip(r["text"]), "cite": cite(r)}
                                            for r in unmapped_neg[:3]] if unmapped_neg else [],
              "next_actions": actions}
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if findings else 0

    L = [verdict]
    drange = f"{dates[0]} to {dates[-1]} ({len(dates)} dated)" if dates else "no usable dates"
    L.append(f"Read {args.input}: {n} reviews ({len(dups)} duplicate dropped, {len(skipped)} empty row skipped); "
             f"sources: {', '.join(f'{k} {v}' for k, v in sources.most_common())}; {drange}")
    L.append("Bands: " + ", ".join(f"{b} {bands.get(b, 0)}" for b in BANDS)
             + ("   (unrated = rating missing or invalid, never counted as 0 stars)" if bands.get("unrated") else ""))
    if not meta["has_source_col"]:
        L.append("Note: no source column; every review is labelled 'unknown'.")
    L.append("")
    if findings:
        L.append("Data findings")
        for i, f in enumerate(findings, 1):
            L += [f"{i}. [{f['rule']}] {f['quote']}", f"   Why: {f['why']}", f"   Fix: {f['fix']}"]
        L.append("")
    titles = {"pains": "Pains (what they say hurts, in their words)",
              "outcomes": "Desired outcomes (what they say they got)",
              "objections": "Objections (what gives them pause)"}
    for cat in ("pains", "outcomes", "objections"):
        L.append(titles[cat])
        if not mm[cat]:
            L.append("  none found in this data")
        for t in mm[cat][:6]:
            split = ", ".join(f"{b} {c}" for b, c in t["by_band"].items())
            L.append(f"  - {t['theme']}: {t['reviews']} of {n} reviews [{split}] ({t['strength']})")
            for e in t["evidence"]:
                L.append(f"      \"{e['quote']}\" ({e['cite']}, line {e['line']})")
        if mm[cat]:
            L.append(f"  Use: {CATEGORY_USE[cat]}")
        L.append("")
    L.append(f"Phrases worth reusing (in {args.min_phrase}+ reviews; verbatim customer wording)")
    if not mm["phrases"]:
        L.append("  none repeated often enough")
    for p in mm["phrases"]:
        split = ", ".join(f"{b} {c}" for b, c in p["by_band"].items())
        L.append(f"  - \"{p['phrase']}\": {p['reviews']} reviews [{split}]")
        L.append(f"      e.g. \"{p['evidence']['quote']}\" ({p['evidence']['cite']}, line {p['evidence']['line']})")
    L.append("")
    if unmapped_neg:
        L.append(f"Unmapped negative reviews: {len(unmapped_neg)} matched no pain or objection pattern; read them. e.g.")
        for r in unmapped_neg[:3]:
            L.append(f"  \"{clip(r['text'])}\" ({cite(r)}, line {r['line']})")
        L.append("")
    L.append("Next actions")
    for i, a in enumerate(actions, 1):
        L.append(f"  {i}. {a}")
    L.append("")
    L.append("Counts are distinct reviews matched by keyword patterns (internal heuristic). Quote customers only as "
             "anonymous or with their permission, and check the source platform's terms before reusing text publicly.")
    print("\n".join(L))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
