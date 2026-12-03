#!/usr/bin/env python3
"""
Headline Scorer

Check a headline against five copy rules (internal heuristic, not a published
study) and print findings that quote the headline, each with a rewrite hint
built from its own words. Nothing is invented: a criterion that cannot be
judged from the text alone (traffic match without ad copy) is reported as
"not assessed" and left out of the score.

Usage:
    python3 scripts/headline_scorer.py --headline "Save 10 hours a week on reporting" --audience "agency owners"
    python3 scripts/headline_scorer.py --headline "Marketing Automation Software" --traffic-source paid-social --format json
    python3 scripts/headline_scorer.py --input headlines.txt        # one headline per line

Exit codes: 0 every headline passes, 1 at least one finding, 2 unusable input.
"""

import argparse
import json
import re
import sys

PASS_AT = 7          # of 10, heuristic
WEAK_WORDS = [
    "innovative", "revolutionary", "powerful", "cutting-edge", "next-generation",
    "world-class", "best-in-class", "state-of-the-art", "leading", "premier",
    "ultimate", "advanced", "seamless", "robust", "scalable", "solution", "solutions",
    "platform", "software",
]
OUTCOME_VERBS = {
    "save", "grow", "increase", "reduce", "boost", "generate", "get", "build", "start",
    "achieve", "cut", "launch", "win", "close", "stop", "automate", "turn", "hit",
    "double", "triple", "find", "see", "keep", "ship", "fix", "reach", "learn", "book",
}
EMOTION = {"stop", "never", "finally", "imagine", "tired", "hate", "love", "without", "worry", "effortless"}
YOU = {"you", "your", "you're"}
HOOK_Q = {"stop", "tired", "why", "how", "what", "imagine", "finally", "never"}
TIME_RE = re.compile(r"\b(minutes?|seconds?|hours?|days?|weeks?|months?|years?|overnight|instantly|daily|weekly|monthly)\b", re.I)
NUM_RE = re.compile(r"\d[\d,.]*\s*(%|x|k|hours?|minutes?|days?|weeks?|months?|min|hrs?)?|\$\s?\d", re.I)
CRITERIA = ["value", "specific", "audience", "traffic", "hook"]


def words(text):
    return re.findall(r"[a-z0-9$%'-]+", text.lower())


def stem_hit(token, vocab):
    return token in vocab or any(token == v + "s" or token == v + "ing" for v in vocab)


def score_headline(headline, audience, traffic):
    h = headline.strip()
    toks = words(h)
    findings, scores, notes = [], {}, {}
    weak = [w for w in WEAK_WORDS if re.search(r"(?<![a-z-])" + re.escape(w) + r"(?![a-z-])", h.lower())]
    has_num = bool(NUM_RE.search(h) or TIME_RE.search(h))
    verbs = [t for t in toks if stem_hit(t, OUTCOME_VERBS)]
    aud_words = [t for t in words(audience) if len(t) > 3] if audience else []
    aud_hit = [t for t in aud_words if t in toks or t.rstrip("s") in toks]
    you = [t for t in toks if t in YOU]

    # 1 value: names an outcome, not a product category
    if verbs and len(toks) >= 4:
        scores["value"] = 2
    elif verbs or len(toks) >= 4 and not weak:
        scores["value"] = 1
    else:
        scores["value"] = 0
    if scores["value"] < 2:
        findings.append({
            "criterion": "value", "quote": h,
            "rule": "headline should name an outcome (verb + result), not a product category",
            "fix": value_fix(h),
        })

    # 2 specific: a number/timeframe and no vague superlatives
    if has_num and not weak:
        scores["specific"] = 2
    elif has_num or (not weak and len(toks) >= 5):
        scores["specific"] = 1
    else:
        scores["specific"] = 0
    if scores["specific"] < 2:
        bits = []
        if weak:
            bits.append("vague words: " + ", ".join(f'"{w}"' for w in weak))
        if not has_num:
            bits.append("no number, timeframe or amount")
        findings.append({
            "criterion": "specific", "quote": h,
            "rule": "specific = at least one real number or timeframe and no vague superlatives (" + "; ".join(bits) + ")",
            "fix": f"Replace the vague part with a measured result you can prove, e.g. \"{strip_weak(h) or '[outcome]'}: [N] [unit] in [timeframe]\"",
        })

    # 3 audience
    if aud_hit:
        scores["audience"] = 2
    elif you or (audience and False):
        scores["audience"] = 1
    else:
        scores["audience"] = 0
    if scores["audience"] < 1:
        who = audience or "[your audience]"
        findings.append({
            "criterion": "audience", "quote": h,
            "rule": "name who it is for (audience words from --audience) or address the reader with \"you\"",
            "fix": f"\"{strip_weak(h) or h} for {who}\"" if audience else f"Add the audience: \"{h} for [who it is for]\" (pass --audience to get a ready rewrite)",
        })

    # 4 traffic: only judgeable for paid-social from the text; others need ad copy
    if traffic == "paid-social":
        if "?" in h or any(t in HOOK_Q for t in toks):
            scores["traffic"] = 2
        else:
            scores["traffic"] = 0
            findings.append({
                "criterion": "traffic", "quote": h,
                "rule": "paid-social visitors are interrupted: open with a question or pain hook",
                "fix": f"\"Tired of [pain]? {h}\" or \"Why {lower_first(h)}?\"",
            })
    else:
        notes["traffic"] = f"not assessed: message match for {traffic} needs the ad/email/keyword text; compare it to the headline by hand"

    # 5 hook
    emo = [t for t in toks if t in EMOTION]
    if (emo or "?" in h) and has_num:
        scores["hook"] = 2
    elif emo or "?" in h or has_num:
        scores["hook"] = 1
    else:
        scores["hook"] = 0
    if scores["hook"] < 1:
        findings.append({
            "criterion": "hook", "quote": h,
            "rule": "a hook is a logical element (number) plus an emotional one (pain, relief, question)",
            "fix": f"Pair a number with a pain: \"Stop [pain]: {strip_weak(h) or h} in [N] [unit]\"",
        })

    n = len(scores)
    total = sum(scores.values())
    pct = round(total / (2 * n) * 100)
    if len(toks) > 12:
        findings.append({
            "criterion": "length", "quote": h,
            "rule": f"{len(toks)} words; keep to 12 or fewer (heuristic)",
            "fix": f"Cut to the outcome and the audience: \"{' '.join(h.split()[:8])}...\" then move detail to the subheadline",
        })
    passed = pct >= PASS_AT * 10 and len(findings) <= 1
    return {
        "headline": h, "audience": audience, "traffic_source": traffic,
        "word_count": len(toks),
        "score_pct": pct, "assessed_criteria": n, "scores": scores,
        "not_assessed": notes, "weak_words_found": weak,
        "pass": passed, "pass_threshold_pct": PASS_AT * 10,
        "score_basis": "internal heuristic, not a published benchmark",
        "findings": findings,
        "alternatives": alternatives(h, audience),
    }


def strip_weak(h):
    out = h
    for w in sorted(WEAK_WORDS, key=len, reverse=True):
        out = re.sub(r"(?<![A-Za-z-])" + re.escape(w) + r"(?![A-Za-z-])\s*", "", out, flags=re.I)
    return out.strip(" -:,")


def lower_first(s):
    return s[:1].lower() + s[1:] if s else s


def is_outcome(h):
    t = words(h)
    return bool(t) and stem_hit(t[0], OUTCOME_VERBS)


def value_fix(h):
    core = strip_weak(h) or "[product]"
    if is_outcome(h):
        return f"Add a timeframe or proof to the outcome: \"{core} in [timeframe], with [product]\""
    return f"Lead with the result the visitor gets: \"Get [result] in [timeframe] with {core}\""


def alternatives(h, audience):
    core = strip_weak(h) or "[what you sell]"
    who = audience or "[your audience]"
    if is_outcome(h):
        return [
            {"axis": "outcome", "copy": f"{core}, without [main cost or effort]"},
            {"axis": "problem", "copy": f"Stop [pain]. {core}"},
            {"axis": "social proof", "copy": f"{core}: how [N]+ {who} did it with [product]"},
        ]
    return [
        {"axis": "outcome", "copy": f"Get [measurable result] with {core}, without [main cost or effort]"},
        {"axis": "problem", "copy": f"Stop [pain] for {who}: {core}"},
        {"axis": "social proof", "copy": f"How [N]+ {who} use {core} to [result]"},
    ]


def render_text(results):
    lines = []
    for r in results:
        lines.append(f"Headline: \"{r['headline']}\"  ({r['word_count']} words)")
        lines.append(f"Heuristic score: {r['score_pct']}% over {r['assessed_criteria']} assessed criteria "
                     f"(pass at {r['pass_threshold_pct']}%; {r['score_basis']})")
        for k, v in r["scores"].items():
            lines.append(f"  {k:<10} {v}/2")
        for k, v in r["not_assessed"].items():
            lines.append(f"  {k:<10} {v}")
        for i, f in enumerate(r["findings"], 1):
            lines.append(f"FINDING {i} [{f['criterion']}] {f['rule']}")
            lines.append(f"  quote: \"{f['quote']}\"")
            lines.append(f"  fix:   {f['fix']}")
        if r["findings"]:
            lines.append("Alternatives (fill the brackets with facts you can prove):")
            for a in r["alternatives"]:
                lines.append(f"  [{a['axis']}] {a['copy']}")
        lines.append("")
    bad = sum(1 for r in results if not r["pass"])
    lines.append("PASS" if not bad else f"FIX {sum(len(r['findings']) for r in results)} findings in {bad} of {len(results)} headline(s)")
    return "\n".join(lines)


def _one_line_error(message):
    print("Error: " + message.splitlines()[0], file=sys.stderr)
    sys.exit(2)


def main():
    p = argparse.ArgumentParser(description="Check headline copy against five heuristic rules and print rewrites.")
    p.error = _one_line_error
    p.add_argument("--headline", help="Headline text to check")
    p.add_argument("--input", help="Text file with one headline per line (or - for stdin)")
    p.add_argument("--audience", default="", help="Who the page is for, e.g. 'agency owners'")
    p.add_argument("--traffic-source", default="organic",
                   choices=["organic", "paid-search", "paid-social", "email", "referral"])
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    heads = []
    if a.headline is not None:
        heads.append(a.headline)
    if a.input:
        try:
            raw = sys.stdin.read() if a.input == "-" else open(a.input, encoding="utf-8").read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"Error: cannot read {a.input}: {e}", file=sys.stderr)
            return 2
        heads += [l.strip() for l in raw.splitlines() if l.strip()]
    heads = [h for h in heads if h.strip()]
    if not heads:
        print("Error: give a non-empty --headline or --input file with at least one line", file=sys.stderr)
        return 2
    if any(not re.search(r"[A-Za-z]{2}", h) for h in heads):
        print("Error: headline has no words to score", file=sys.stderr)
        return 2
    results = [score_headline(h, a.audience.strip(), a.traffic_source) for h in heads]
    if fmt == "json":
        print(json.dumps({"results": results, "pass": all(r["pass"] for r in results)}, indent=2))
    else:
        print(render_text(results))
    return 0 if all(r["pass"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
