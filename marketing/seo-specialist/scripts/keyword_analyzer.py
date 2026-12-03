#!/usr/bin/env python3
"""Keyword analyzer: search intent, content type and priority from YOUR keyword data.

Intent is a pattern heuristic on the words. Priority needs both volume and difficulty
from your SEO tool; without them the keyword is reported as "unscored", never guessed.
Priority bands (internal heuristic): High = volume >= 500 and KD <= 40;
Low = volume < 100 or KD > 60; otherwise Medium.

Usage:
    python3 scripts/keyword_analyzer.py --keywords keywords.csv
    python3 scripts/keyword_analyzer.py --keyword "cloud cost optimization" --format json

Input CSV: header row with a keyword/query column, optional volume and difficulty (KD) columns.
Exit codes: 0 every keyword scored, no findings; 1 findings (missing data, duplicates,
unclassifiable intent); 2 unusable input (missing/empty file, no keyword column).
"""
import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

INTENT_PATTERNS = {
    "transactional": r'\b(buy|purchase|price|pricing|discount|deal|coupon|order|subscribe|sign up|free trial|hire|book)\b',
    "commercial": r'\b(best|top|reviews?|comparison|vs|versus|alternatives?|compare|which|rating|recommended)\b',
    "navigational": r'\b(login|log in|sign in|dashboard|account|official|docs|documentation|support|contact)\b',
    "informational": r'\b(what is|what are|how to|how do|how does|why|guide|tutorial|explain|definition|meaning|examples?|overview|learn|checklist|tips)\b',
}
CONTENT_TYPE = {
    "informational": "blog post, tutorial or guide",
    "commercial": "comparison page, review or buyer's guide",
    "transactional": "product, pricing or landing page",
    "navigational": "homepage, product page or documentation",
    "unclassified": "decide intent by reading the live SERP for this term",
}
KEY_COLS = ('keyword', 'query', 'term', 'keywords', 'search term')
VOL_COLS = ('volume', 'search_volume', 'search volume', 'vol', 'monthly searches')
KD_COLS = ('difficulty', 'kd', 'keyword_difficulty', 'keyword difficulty')


def die(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def classify_intent(kw):
    k = kw.lower()
    hits = {i: len(re.findall(p, k)) for i, p in INTENT_PATTERNS.items()}
    best = max(hits.values())
    if best == 0:
        return "unclassified"
    for i in ("transactional", "commercial", "navigational", "informational"):  # tie order
        if hits[i] == best:
            return i


def to_int(v):
    try:
        return int(float(str(v).replace(',', '').strip()))
    except (ValueError, TypeError):
        return None


def priority(vol, kd):
    if vol is None or kd is None:
        return "unscored"
    if vol >= 500 and kd <= 40:
        return "High"
    if vol < 100 or kd > 60:
        return "Low"
    return "Medium"


def load(path):
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        die(f"cannot read {path} as UTF-8 text")
    if not text.strip():
        die(f"{path} is empty")
    first = text.splitlines()[0]
    if ',' not in first and '\t' not in first and first.strip().lower() not in KEY_COLS:
        # plain list, one keyword per line
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if text.lstrip()[0] in '{[<' or any(not re.search(r'[A-Za-z]{2}', l) for l in lines):
            die(f"{path} is not a keyword list (looks like JSON/markup or has lines without words); expected CSV with a keyword column or one keyword per line")
        rows_ = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
        if all(all(len(w) >= 3 and any(w.lower() in r for r in rows_) for w in l.split()) for l in lines):
            die(f"{path} looks like keyboard mashing, not keywords")
        return [{"keyword": l.strip()} for l in text.splitlines() if l.strip()], 0
    delim = '\t' if '\t' in first and ',' not in first else ','
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = {(c or '').strip().lower(): c for c in (reader.fieldnames or [])}
    kc = next((cols[c] for c in KEY_COLS if c in cols), None)
    if kc is None:
        die(f"no keyword column in header {list(cols)}; expected one of {list(KEY_COLS)}")
    vc = next((cols[c] for c in VOL_COLS if c in cols), None)
    dc = next((cols[c] for c in KD_COLS if c in cols), None)
    rows, skipped = [], 0
    for r in reader:
        k = (r.get(kc) or '').strip()
        if not k:
            skipped += 1
            continue
        rows.append({"keyword": k, "volume": to_int(r.get(vc)) if vc else None, "difficulty": to_int(r.get(dc)) if dc else None})
    if not rows:
        die(f"{path} has a header but no keyword rows")
    return rows, skipped


def analyze(rows):
    out, findings, seen = [], [], {}
    for e in rows:
        kw, vol, kd = e["keyword"], e.get("volume"), e.get("difficulty")
        intent = classify_intent(kw)
        pr = priority(vol, kd)
        out.append({"keyword": kw, "volume": vol, "difficulty": kd, "intent": intent,
                    "content_type": CONTENT_TYPE[intent], "priority": pr})
        norm = " ".join(sorted(kw.lower().split()))
        if norm in seen:
            findings.append({"rule": "duplicate_keyword", "quote": f'"{kw}" duplicates "{seen[norm]}"',
                             "threshold": "one row per keyword (word order ignored)",
                             "fix": f'Keep one row for "{seen[norm]}" and map a single page to it to avoid cannibalization.'})
        else:
            seen[norm] = kw
        if intent == "unclassified":
            findings.append({"rule": "intent_unclassified", "quote": f'"{kw}"',
                             "threshold": "intent word present (heuristic)",
                             "fix": f'Search "{kw}" and note whether the top 10 are guides, product pages or comparisons; build that page type.'})
        if pr == "unscored":
            missing = [n for n, v in (("volume", vol), ("difficulty", kd)) if v is None]
            findings.append({"rule": "missing_data", "quote": f'"{kw}": no {" or ".join(missing)}',
                             "threshold": "volume and difficulty both present to assign priority",
                             "fix": f'Export {" and ".join(missing)} for "{kw}" from your keyword tool and add the column.'})
    return out, findings


def main():
    p = argparse.ArgumentParser(description="Analyze keywords for intent and priority")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--keywords", help="CSV (or one-per-line) file")
    g.add_argument("--keyword", help="single keyword")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--sort", choices=["priority", "volume", "keyword", "difficulty"], default="priority")
    a = p.parse_args()
    if a.keyword is not None:
        if not a.keyword.strip():
            die("empty keyword")
        rows, skipped = [{"keyword": a.keyword.strip()}], 0
    else:
        if not Path(a.keywords).is_file():
            die(f"{a.keywords} not found")
        rows, skipped = load(a.keywords)
    res, findings = analyze(rows)
    order = {"High": 0, "Medium": 1, "Low": 2, "unscored": 3}
    keys = {"priority": lambda r: (order[r["priority"]], -(r["volume"] or 0)), "volume": lambda r: -(r["volume"] or 0),
            "keyword": lambda r: r["keyword"].lower(), "difficulty": lambda r: (r["difficulty"] is None, r["difficulty"] or 0)}
    res.sort(key=keys[a.sort])
    n = len(findings)
    verdict = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"
    top = [f["fix"] for f in findings[:3]]
    if a.json or a.format == "json":
        print(json.dumps({"read": {"keywords": len(rows), "rows_skipped_blank": skipped}, "keywords": res,
                          "findings": findings, "next_actions": top, "verdict": verdict}, indent=2))
    else:
        print(f"Read {len(rows)} keywords ({skipped} blank rows skipped)")
        print(f"{'keyword':<38}{'intent':<15}{'vol':>7}{'KD':>5}  priority   build")
        for r in res:
            print(f"{r['keyword'][:37]:<38}{r['intent']:<15}{str(r['volume'] if r['volume'] is not None else '-'):>7}"
                  f"{str(r['difficulty'] if r['difficulty'] is not None else '-'):>5}  {r['priority']:<10} {r['content_type']}")
        for i, f in enumerate(findings, 1):
            print(f"\n{i}. {f['rule']}: {f['quote']}\n   rule: {f['threshold']}\n   fix:  {f['fix']}")
        if top:
            print("\nNext actions:")
            for i, x in enumerate(top, 1):
                print(f"  {i}. {x}")
        print(f"\n{verdict}")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
