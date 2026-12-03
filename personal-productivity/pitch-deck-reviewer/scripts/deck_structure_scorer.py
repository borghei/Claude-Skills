#!/usr/bin/env python3
"""Pitch deck structure reviewer.

Reads a slide-by-slide markdown summary, matches slides to the required
slides for the stage by SLIDE TITLE (not by keywords anywhere in the text),
and checks that each matched slide carries evidence (numbers, an amount).
Every finding quotes the input and gives a rewrite. No score is reported:
a keyword check cannot rank decks, only find gaps.

Usage:
    python3 deck_structure_scorer.py deck_summary.md [--stage seed|series-a] [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
import argparse
import json
import re
import sys
from pathlib import Path

NUM = re.compile(r"\d")
MONEY = re.compile(r"[$€£]\s*\d|\d\s*(?:[kKmMbB]|million|billion|thousand)\b|\b\d[\d,.]*\s*(?:usd|eur|gbp)\b", re.I)
VAGUE = re.compile(r"\b(strong|great|huge|massive|rapid|explosive|amazing|significant|tremendous)\b", re.I)

# key, label, title regex, evidence kind, importance (ranking only), fix text
RULES = {
    "vision": ("Title / vision", r"title|vision|tagline|mission|overview|intro|company|purpose", "words",
               5, "Slide 1: '<Company> - <what we do, for whom, in one sentence>'."),
    "problem": ("Problem", r"problem|pain|broken|challenge", "words", 12,
                "State the pain in the customer's words with one number: 'X% of <customer> lose <N hours/$> per <period> because <cause>'."),
    "why_now": ("Why now", r"why now|timing|shift|unlock|what changed|inflection", "words", 10,
                "Name the change and its date: '<regulation/technology/behaviour> changed in <year>, which makes <X> possible for the first time'."),
    "solution": ("Solution / product", r"solution|product|how it works|how we", "words", 10,
                 "Describe what the customer does with it in one sentence and add a screenshot reference: 'Customers <verb> <outcome> in <time>'."),
    "market": ("Market size", r"market|tam|sam\b|som\b|addressable|opportunity", "number", 10,
               "Bottoms-up: '<N customers> x <$ ACV> = <$ market>', with the source and year of the customer count."),
    "model": ("Business model", r"business model|monetiz|pricing|revenue model|how we (?:make|charge)|unit economics", "number", 8,
              "Give the price point and billing unit: '<$X> per <seat/month/transaction>, <Y>% gross margin'."),
    "traction": ("Traction", r"traction|growth|metrics|proof|results|progress", "number", 12,
                 "Replace adjectives with figures and a period: '$80k -> $312k MRR over 12 months, <N> customers, <N>% MoM'."),
    "competition": ("Competition / differentiation", r"competi|alternative|landscape|differentiat|\bvs\b|positioning", "words", 10,
                    "Name 3-4 real alternatives (include the status quo) and the one dimension where you win."),
    "team": ("Team", r"team|founders?|who we are|background|leadership", "words", 10,
             "One line per founder: '<Name>: <years> at <relevant employer/role>, built <relevant thing>'."),
    "ask": ("Ask / round", r"\bask\b|raising|round|use of (?:funds|proceeds)|funding", "money", 8,
            "State amount, instrument and milestones: 'Raising $<X> seed to reach <milestone> in <N> months'."),
    "what_we_do": ("What we do (one-liner)", r"what we do|one[- ]liner|about|overview|company", "words", 5,
                   "One sentence a stranger could repeat: '<Company> helps <customer> <outcome> by <mechanism>'."),
    "unit_econ": ("Unit economics", r"unit economics|cac|ltv|payback|margin|economics", "number", 12,
                  "Show CAC, LTV (or payback in months) and gross margin as numbers with the period they cover."),
    "customers": ("Customer evidence", r"case stud|customer|testimonial|logos?|references?", "number", 8,
                  "Name a customer and a measured outcome: '<Customer> cut <metric> by <N>% in <period>' plus one quote."),
    "roadmap": ("Roadmap / next 12-18 months", r"roadmap|milestones|next 12|next 18|plan", "words", 8,
                "List 3 milestones with dates that the round pays for."),
    "why_us": ("Why us / founder advantage", r"why us|why we|unfair|insight|founder.?market|moat", "words", 6,
               "State the insight others lack and the evidence you have it."),
}

STAGES = {
    "seed": ["vision", "problem", "why_now", "solution", "market", "model", "traction", "competition", "team", "ask"],
    "series-a": ["vision", "what_we_do", "traction", "unit_econ", "customers", "market", "competition",
                 "roadmap", "team", "ask", "why_us"],
}
# heuristic (references/pitch_deck_heuristics.md): seed 10-12 slides, Series A 12-15
COUNT_LIMITS = {"seed": (8, 14), "series-a": (10, 18)}

START = re.compile(r"^\s*(?:(?P<h>#{1,6})\s+|(?:\d+)[.)]\s+|slide\s*\d+\s*[:\-.]\s*)(?P<t>\S.*)$", re.I)


class Unusable(Exception):
    pass


def parse_slides(text):
    lines = text.splitlines()
    starts = [(i, START.match(l)) for i, l in enumerate(lines)]
    starts = [(i, m) for i, m in starts if m]
    numbered = [(i, m) for i, m in starts if not m.group("h")]
    if numbered:
        starts = numbered
    else:
        if len(starts) > 1 and starts[0][1].group("h") == "#" and starts[0][0] == next(
                (j for j, l in enumerate(lines) if l.strip()), -1):
            starts = starts[1:]
    slides = []
    for n, (i, m) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(lines)
        first = re.sub(r"[*_`]", "", m.group("t")).strip()
        parts = re.split(r"\s+[—–-]\s+|:\s+", first, maxsplit=1)
        title = parts[0].strip()
        body = " ".join([parts[1]] if len(parts) > 1 else [])
        body = (body + " " + " ".join(l.strip() for l in lines[i + 1:end] if l.strip() and l.strip() != "---")).strip()
        slides.append({"n": n + 1, "title": title, "body": body, "line": i + 1})
    return slides


def is_placeholder(body):
    b = body.strip()
    return not b or bool(re.fullmatch(r"(\[[^\]]*\]\s*)+", b))


def review(text, stage):
    slides = parse_slides(text)
    if len(slides) < 3:
        raise Unusable("found %d slide(s); expected a numbered or headed list of slides "
                       "(e.g. '1. **Title** - text'); see assets/deck_summary_template.md" % len(slides))
    ph = [s for s in slides if is_placeholder(s["body"])]
    if len(ph) * 2 >= len(slides):
        raise Unusable("%d of %d slides are empty or still template placeholders [..]; fill them in first"
                       % (len(ph), len(slides)))
    findings = []
    covered, used = [], set()
    for key in STAGES[stage]:
        label, tre, ev, imp, fix = RULES[key]
        hit = next((s for s in slides if s["n"] not in used and re.search(tre, s["title"], re.I)), None)
        if not hit:
            findings.append({"rule": label, "kind": "missing-slide", "quote": None, "importance": imp,
                             "threshold": "a slide titled for '%s' is required at %s stage" % (label, stage),
                             "fix": fix})
            continue
        used.add(hit["n"])
        quote = "%d. %s - %s" % (hit["n"], hit["title"], hit["body"][:120])
        body = hit["body"]
        problem = None
        if is_placeholder(body):
            problem, thr = "slide is empty or a template placeholder", "slide needs real content"
        elif ev == "number" and not NUM.search(body):
            problem, thr = "no number on a slide that must carry evidence", "at least 1 figure"
        elif ev == "money" and not MONEY.search(body):
            problem, thr = "no amount on the ask slide", "an amount such as $2M"
        elif ev == "words" and len(body.split()) < 5:
            problem, thr = "fewer than 5 words of content", "5+ words (heuristic)"
        elif key == "traction" and stage == "series-a" and len(re.findall(r"\d+(?:[.,]\d+)?", body)) < 2:
            problem, thr = "a single figure is not a trend", "2+ figures over time (Series A heuristic)"
        elif key == "traction" and VAGUE.search(body) and len(NUM.findall(body)) < 2:
            problem, thr = "adjective '%s' with almost no figures" % VAGUE.search(body).group(0), "figures instead of adjectives"
        if problem:
            findings.append({"rule": label, "kind": "weak-slide", "quote": quote, "problem": problem,
                             "importance": imp, "threshold": thr, "fix": fix})
        else:
            covered.append(label)
    n = len(slides)
    lo, hi = COUNT_LIMITS[stage]
    if n > hi or n < lo:
        findings.append({"rule": "Slide count", "kind": "count", "quote": "%d slides" % n, "importance": 3,
                         "threshold": "%d-%d slides for %s (heuristic)" % (lo, hi, stage),
                         "fix": ("Cut or merge slides to <= %d: fold secondary slides into the appendix." % hi) if n > hi
                         else "Add the missing required slides listed above; you have %d, target %d+." % (n, lo)})
    for s in ph:
        findings.append({"rule": "Placeholder", "kind": "placeholder", "quote": "%d. %s - %s" % (s["n"], s["title"], s["body"][:60]),
                         "importance": 4, "threshold": "no unfilled [..] text",
                         "fix": "Replace the placeholder on slide %d with the real content." % s["n"]})
    findings.sort(key=lambda f: -f["importance"])
    actions = ["%s: %s" % (f["rule"], f["fix"]) for f in findings[:3]]
    outline = []
    for f in findings:
        if f["kind"] == "missing-slide":
            outline.append("- **%s** - %s" % (f["rule"], f["fix"]))
    return {"stage": stage, "slides_read": n, "slides": [{"n": s["n"], "title": s["title"]} for s in slides],
            "covered": covered, "findings": findings, "next_actions": actions,
            "paste_ready_outline": outline}


def render(r):
    f = r["findings"]
    out = ["Pitch deck structure - %s stage" % r["stage"],
           "Read: %d slides (%s)" % (r["slides_read"], "; ".join("%d %s" % (s["n"], s["title"]) for s in r["slides"])),
           "Covered with evidence: %s" % (", ".join(r["covered"]) or "none"), ""]
    for x in f:
        out.append("[%s] %s" % (x["kind"], x["rule"]))
        if x["quote"]:
            out.append("  Input: %s" % x["quote"])
        if x.get("problem"):
            out.append("  Problem: %s" % x["problem"])
        out.append("  Rule: %s" % x["threshold"])
        out.append("  Fix: %s" % x["fix"])
    if r["paste_ready_outline"]:
        out += ["", "Slides to add (paste into your summary):"] + r["paste_ready_outline"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + ["  %d. %s" % (i + 1, a) for i, a in enumerate(r["next_actions"])]
    out += ["", "Structure only: this does not judge the business or content quality.",
            ("FIX %d issues" % len(f)) if f else "PASS"]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Review a pitch deck summary against the required slides for a stage.")
    p.add_argument("deck_summary", nargs="?", help="slide-by-slide markdown summary (or --input)")
    p.add_argument("--input", help="same as the positional path")
    p.add_argument("--stage", choices=["seed", "series-a"], default="seed")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.deck_summary
    if not path:
        print("BLOCKED: no input file given", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text(encoding="utf-8")
        if not text.strip():
            raise Unusable("file is empty")
        r = review(text, a.stage)
    except Unusable as e:
        print("BLOCKED: %s" % e, file=sys.stderr)
        return 2
    except (OSError, UnicodeDecodeError) as e:
        print("BLOCKED: cannot read %s: %s" % (path, e.__class__.__name__), file=sys.stderr)
        return 2
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print(render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
