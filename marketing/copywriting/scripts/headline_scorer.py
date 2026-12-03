#!/usr/bin/env python3
"""
Headline Checker

Checks headlines for the problems that make visitors bounce: no stated
outcome, buzzwords, company-first openings, and a length outside 4-14 words
(internal heuristic). Each failing headline gets a rewrite built from its own
words and your --product phrase; facts only you know (a number, a time) are
left in [brackets] instead of invented.

There is no 0-100 score: a pattern score could not tell a real headline from
keyword soup, so the tool reports the checks a headline fails instead.

Usage:
    python3 headline_scorer.py "We provide innovative solutions for finance teams"
    python3 headline_scorer.py --file headlines.txt --product "payout matching" --format json

Exit codes: 0 every headline passes, 1 at least one fails a check, 2 no usable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copy_rules as R  # noqa: E402

OUTCOME_RE = re.compile(
    r"\b(without|faster|fewer|less|more|no more|never|stop|instead of|in \d+|under \d+|save|cut|grow|reduce|"
    r"increase|double|halve|close|ship|win|get|hire|launch|match|automate|finish|track|find|keep|avoid|turn)\b"
    r"|\d", re.I)


def check(headline: str, ctx: dict) -> dict:
    toks = R.words(headline)
    n = len(toks)
    fails = []
    buzz = [b for b in R.BUZZWORDS if re.search(r"\b" + re.escape(b) + r"\b", headline, re.I)]
    if n < 4:
        fails.append(f"{n} word(s): too short to say who it is for and what they get (4-14, internal heuristic)")
    elif n > 14:
        fails.append(f"{n} words: over 14, it stops reading as a headline (internal heuristic)")
    if buzz:
        fails.append(f"buzzwords that say nothing: {', '.join(buzz)}")
    if re.match(r"^(we|our|at \w+)\b", headline, re.I):
        fails.append("starts with the company (We/Our/At ...) instead of the reader")
    if not OUTCOME_RE.search(headline):
        fails.append("states no outcome: no result verb, number, timeframe or pain removed")
    if R.gibberish_share(toks) >= 0.5:
        fails.insert(0, "most words are not recognisable English")
    item = {"headline": headline, "words": n, "status": "FIX" if fails else "OK", "fails": fails}
    if fails:
        rew = R.rewrite_line(headline, ctx)
        if len(R.words(rew)) > 14:
            rew = R.shorten(rew, 12)
        product = ctx.get("product") or "[your product]"
        if len(R.words(rew)) < 3 or "most words are not recognisable English" in fails:
            rew = f"{product.capitalize()} [in N minutes] without [the pain you remove]"
        elif not OUTCOME_RE.search(rew):
            rew = f"{rew.rstrip('.')}: [the result, with a number]"
        item["rewrite"] = rew
    return item


def main():
    ap = argparse.ArgumentParser(description="Check headlines for outcome, buzzwords and focus; rewrite the weak ones.")
    ap.add_argument("headline", nargs="*", help="One or more headlines")
    ap.add_argument("--file", "-f", help="Text file, one headline per line")
    ap.add_argument("--product", default="", help="Product phrase used in rewrites")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    heads = [h.strip() for h in args.headline if h.strip()]
    if args.file:
        try:
            raw = Path(args.file).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"BLOCKED: cannot read {args.file}: {exc.strerror}", file=sys.stderr)
            return 2
        heads += [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    heads = [h for h in heads if R.words(h)]
    if not heads:
        print("BLOCKED: no headlines given (pass them as arguments or with --file)", file=sys.stderr)
        return 2
    ctx = {"product": args.product, "brand": ""}
    results = [check(h, ctx) for h in heads]
    bad = [r for r in results if r["status"] == "FIX"]
    verdict = "PASS" if not bad else f"FIX {len(bad)} headline{'s' if len(bad) != 1 else ''}"
    report = {"verdict": verdict, "read": {"headlines": len(results)}, "headlines": results,
              "next_actions": [f"Replace \"{b['headline']}\" with \"{b['rewrite']}\"" for b in bad][:3]}
    if args.json or args.format == "json":
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        L = [verdict, f"Read {len(results)} headline(s)", ""]
        for r in results:
            L.append(f"[{r['status']}] \"{r['headline']}\" ({r['words']} words)")
            for f in r["fails"]:
                L.append(f"   Why: {f}")
            if r.get("rewrite"):
                L.append(f"   Fix: \"{r['rewrite']}\"")
        print("\n".join(L))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
