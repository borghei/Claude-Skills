#!/usr/bin/env python3
"""Thumbnail Analyzer

Compares CTR across thumbnail attributes you tagged by hand (face, text, word
count, emotion, colour) and flags the groups that underperform the rest of YOUR
videos. It never looks at images. Correlation in a small sample, not proof.

CSV columns (required): video_id, ctr_pct. Optional: title, views, has_face,
has_text, text_words, colors_dominant, emotion.

Usage:
    python thumbnail_analyzer.py thumbnails.csv
    python thumbnail_analyzer.py thumbnails.csv --min-views 1000 --format json

Exit codes: 0 no underperforming group found, 1 at least one found, 2 unusable input.
"""
import argparse
import csv
import json
import statistics
import sys
from collections import defaultdict

MIN_GROUP = 3      # heuristic: a group needs >= 3 videos, and so must the rest
MIN_GAP = 0.20     # heuristic: flag a group whose mean CTR is >= 20% below the rest
YES = ("yes", "true", "1", "y")
NO = ("no", "false", "0", "n")


class Bad(Exception):
    pass


def load(path, min_views):
    try:
        with open(path, newline="", encoding="utf-8-sig") as fh:
            rd = csv.DictReader(fh)
            cols = [c.strip().lower() for c in (rd.fieldnames or [])]
            rows = list(rd)
    except OSError as e:
        raise Bad(f"cannot read {path}: {e.strerror}")
    except (UnicodeDecodeError, csv.Error):
        raise Bad(f"{path} is not a readable CSV")
    if "ctr_pct" not in cols or "video_id" not in cols:
        raise Bad("CSV needs header columns video_id and ctr_pct")
    good, skipped = [], []
    for n, raw in enumerate(rows, 2):
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        try:
            ctr = float(r["ctr_pct"])
            if not 0 <= ctr <= 100:
                raise ValueError
        except (ValueError, KeyError):
            skipped.append({"line": n, "reason": f"ctr_pct {r.get('ctr_pct')!r} is not a number 0-100"})
            continue
        views = None
        if r.get("views"):
            try:
                views = int(float(r["views"]))
            except ValueError:
                skipped.append({"line": n, "reason": f"views {r['views']!r} is not a number"})
                continue
        if min_views and (views is None or views < min_views):
            skipped.append({"line": n, "reason": f"views below --min-views {min_views}"})
            continue

        def flag(k):
            v = r.get(k, "").lower()
            return "yes" if v in YES else "no" if v in NO else None
        words = None
        if r.get("text_words"):
            try:
                words = int(float(r["text_words"]))
            except ValueError:
                words = None
        good.append({"video_id": r.get("video_id", ""), "title": r.get("title", ""), "ctr": ctr, "views": views,
                     "face": flag("has_face"), "text": flag("has_text"), "words": words,
                     "emotion": r.get("emotion", "").lower() or None,
                     "colors": [c for c in r.get("colors_dominant", "").lower().replace(",", "-").split("-") if c.strip()]})
    if not good:
        raise Bad("no usable rows (need numeric ctr_pct 0-100)")
    bad = [x for x in skipped if "min-views" not in x["reason"]]
    if bad and len(bad) * 2 >= len(rows):
        raise Bad(f"{len(bad)} of {len(rows)} rows rejected (e.g. line {bad[0]['line']}: {bad[0]['reason']}); fix the CSV")
    return good, skipped


def bucket(w):
    return None if w is None else "0 words" if w == 0 else "1-3 words" if w <= 3 else "4-5 words" if w <= 5 else "6+ words"


FIXES = {
    "face": ("Face", {"no": "Re-shoot the weakest no-face thumbnails with a clear face; test one first."}),
    "text": ("Text overlay", {"no": "Add a 1-3 word overlay to the weakest text-free thumbnails.",
                              "yes": "Remove or shorten overlay text on the weakest thumbnails."}),
    "words": ("Text length", {"*": "Cut overlay text to 1-3 words on the weakest thumbnails."}),
    "emotion": ("Emotion", {"*": "Swap the expression on the weakest thumbnails for your best-performing emotion."}),
    "color": ("Colour", {"*": "Re-grade the weakest thumbnails toward your best-performing colour."}),
}


def groups(data):
    g = defaultdict(list)
    for d in data:
        if d["face"]:
            g[("face", d["face"])].append(d)
        if d["text"]:
            g[("text", d["text"])].append(d)
        if bucket(d["words"]):
            g[("words", bucket(d["words"]))].append(d)
        if d["emotion"]:
            g[("emotion", d["emotion"])].append(d)
        for c in set(d["colors"]):
            g[("color", c.strip())].append(d)
    return g


def analyse(data):
    findings, table, seen = [], [], {}
    order = {"face": 0, "text": 1, "words": 2, "emotion": 3, "color": 4}
    for (attr, val), members in sorted(groups(data).items(), key=lambda kv: (order[kv[0][0]], kv[0][1])):
        ids = {id(m) for m in members}
        rest = [d for d in data if id(d) not in ids]
        row = {"attribute": attr, "value": val, "n": len(members),
               "mean_ctr": round(statistics.mean(m["ctr"] for m in members), 2)}
        if len(members) >= MIN_GROUP and len(rest) >= MIN_GROUP:
            rm = statistics.mean(d["ctr"] for d in rest)
            row["rest_mean_ctr"], row["rest_n"] = round(rm, 2), len(rest)
            if rm > 0 and row["mean_ctr"] <= rm * (1 - MIN_GAP):
                worst = min(members, key=lambda m: m["ctr"])
                key = frozenset(ids)
                if key in seen:
                    seen[key]["quote"] += f" [same videos also tagged {attr}={val}; cannot separate]"
                    table.append(row)
                    continue
                label, fx = FIXES[attr]
                fix = fx.get(val) or fx.get("*") or fx.get("yes", "")
                findings.append({
                    "rule": f"{label} group within 20% of the rest of your videos (heuristic)",
                    "quote": f"{label} = {val}: avg CTR {row['mean_ctr']:.1f}% (n={len(members)}) vs "
                             f"{rm:.1f}% for the other {len(rest)} videos",
                    "threshold": f"group mean >= {(1 - MIN_GAP) * 100:.0f}% of the rest; groups need >= {MIN_GROUP} videos",
                    "fix": f"{fix} Start with {worst['video_id']}"
                           + (f" '{worst['title'][:40]}'" if worst["title"] else "") + f" ({worst['ctr']:.1f}% CTR).",
                    "gap_pct": round((row["mean_ctr"] / rm - 1) * 100)})
                seen[key] = findings[-1]
        table.append(row)
    findings.sort(key=lambda x: x["gap_pct"])
    return findings, table


def main(argv=None):
    ap = argparse.ArgumentParser(description="Find underperforming thumbnail attributes from tagged CTR data")
    ap.add_argument("file", nargs="?")
    ap.add_argument("--input", dest="input")
    ap.add_argument("--format", choices=["text", "human", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--min-views", type=int, default=0, help="ignore videos below this view count")
    ap.add_argument("--top", type=int, default=5, help="best/worst videos to list")
    a = ap.parse_args(argv)
    path = a.input or a.file
    try:
        if not path:
            raise Bad("no input file given")
        data, skipped = load(path, a.min_views)
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    findings, table = analyse(data)
    ranked = sorted(data, key=lambda d: d["ctr"])
    mean = statistics.mean(d["ctr"] for d in data)
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' * (len(findings) != 1)}"
    res = {"verdict": verdict, "read": {"rows_used": len(data), "rows_skipped": len(skipped), "mean_ctr": round(mean, 2)},
           "skipped": skipped, "groups": table, "findings": findings,
           "best": ranked[::-1][:a.top], "worst": ranked[:a.top]}
    if a.json or a.format == "json":
        print(json.dumps(res, indent=2))
    else:
        print(f"# Thumbnail analysis\nRead {len(data)} videos (mean CTR {mean:.2f}%), skipped {len(skipped)}.")
        for s in skipped[:5]:
            print(f"  skipped line {s['line']}: {s['reason']}")
        if len(data) < 2 * MIN_GROUP:
            print(f"Only {len(data)} videos: groups need >= {MIN_GROUP} videos and so does the rest, so no comparison is reliable.")
        print("\nGroups (avg CTR, n):")
        for t in table:
            print(f"  {t['attribute']}={t['value']}: {t['mean_ctr']:.2f}% (n={t['n']})")
        print("\nWorst: " + "; ".join(f"{d['video_id']} {d['ctr']:.1f}%" for d in ranked[:a.top]))
        print("Best:  " + "; ".join(f"{d['video_id']} {d['ctr']:.1f}%" for d in ranked[::-1][:a.top]))
        print("Tags are hand-entered and this is correlation in your own sample, not a causal test.")
        for i, f in enumerate(findings, 1):
            print(f"\n[{i}] {f['rule']}\n    found: {f['quote']}\n    threshold: {f['threshold']}\n    fix: {f['fix']}")
        if findings:
            print("\nNext actions:")
            for i, f in enumerate(findings[:3], 1):
                print(f"  {i}. {f['fix']}")
        print(f"\n{verdict}")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
