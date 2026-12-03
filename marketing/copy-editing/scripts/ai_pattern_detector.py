#!/usr/bin/env python3
"""Find stock AI-writing phrases in copy before editing it.

Flags filler vocabulary, hedging phrases, generic openers, em-dash overuse and
uniform sentence length. Each finding quotes the text and gives a replacement.
The word lists are an editorial heuristic, not a detector of authorship: human
copy can match too, so treat hits as things to edit, not proof of origin.

Usage:
    python3 scripts/ai_pattern_detector.py article.md
    python3 scripts/ai_pattern_detector.py article.md --format json

Exit codes: 0 no patterns, 1 patterns found, 2 unusable input.
"""
import argparse
import json
import math
import re
import sys

from copy_common import InputError, add_format_args, context, load_text, quote, split_sentences, strip_markdown, want_json

FILLER = {
    "delve": "look into", "landscape": "market / field (name which)", "crucial": "important, or say what breaks without it",
    "vital": "important", "pivotal": "key", "leverage": "use", "robust": "strong (say how: tested, scaled to what)",
    "comprehensive": "complete (list what is covered)", "holistic": "end-to-end (say which steps)",
    "foster": "build", "facilitate": "help", "utilize": "use", "furthermore": "also (or start a new sentence)",
    "moreover": "also (or start a new sentence)", "navigate": "handle", "embark": "start", "tapestry": "mix",
    "multifaceted": "complex (name the facets)", "underscore": "show",
    "streamline": "simplify", "optimize": "improve", "innovative": "new (say what is new)",
    "cutting-edge": "modern (say what is modern about it)", "game-changer": "(state the change in numbers)",
    "paradigm": "model", "synergy": "(name the collaboration or delete)", "ecosystem": "set of tools / partners (name them)",
    "empower": "let ... do", "transformative": "(state what changes)", "seamless": "easy (say how many steps)",
    "elevate": "improve", "spearhead": "lead", "groundbreaking": "new (say what is new)",
}
CRITICAL = {"delve", "landscape", "crucial", "vital", "pivotal", "leverage", "robust", "comprehensive",
            "holistic", "foster", "facilitate", "utilize", "furthermore", "moreover", "navigate", "embark",
            "tapestry", "multifaceted", "underscore"}
HEDGING = ["it's important to note", "it is important to note", "it's worth mentioning",
           "it is worth mentioning", "one might argue", "in many cases", "it goes without saying",
           "needless to say"]
OPENERS = [r"^in today'?s (digital|modern|fast-paced|competitive|evolving)",
           r"^in the (rapidly|ever|constantly) (evolving|changing)",
           r"^in an? (increasingly|highly|rapidly)"]
EM_PER_500 = 2      # heuristic
UNIFORM_STD = 3.5   # heuristic: std dev of sentence length in words, needs 10+ sentences


def detect(raw):
    text = strip_markdown(raw)
    wc = len(text.split())
    out = []
    for word, rep in FILLER.items():
        for m in re.finditer(r"\b" + re.escape(word) + r"\b", text, re.I):
            out.append({"category": "filler", "severity": "high" if word in CRITICAL else "medium",
                        "item": word, "quote": context(text, m.start(), m.end()),
                        "rule": "stock vocabulary list (heuristic)",
                        "fix": f'replace "{word}" with: {rep}'})
    for ph in HEDGING:
        for m in re.finditer(re.escape(ph), text, re.I):
            out.append({"category": "hedging", "severity": "high", "item": ph,
                        "quote": context(text, m.start(), m.end()), "rule": "hedging phrase",
                        "fix": f'delete "{ph}" and start with the point itself'})
    for pat in OPENERS:
        for m in re.finditer(pat, text, re.I | re.M):
            out.append({"category": "generic_opener", "severity": "high", "item": m.group(0),
                        "quote": context(text, m.start(), m.end() + 40), "rule": "generic opener",
                        "fix": "open with the reader's problem or the answer, e.g. 'Your reports take four hours. Here is how to cut that.'"})
    em = [m for m in re.finditer("—| -- ", text)]
    per500 = len(em) / max(wc, 1) * 500
    if per500 > EM_PER_500:
        m = em[0]
        out.append({"category": "em_dash", "severity": "medium", "item": f"{len(em)} em-dashes",
                    "quote": context(text, m.start(), m.end()),
                    "rule": f"{round(per500, 1)} per 500 words, limit {EM_PER_500} (heuristic)",
                    "fix": "replace most with a period or comma; keep at most one per paragraph"})
    sents = split_sentences(text)
    if len(sents) >= 10:
        ls = [len(s.split()) for s in sents]
        mean = sum(ls) / len(ls)
        std = math.sqrt(sum((x - mean) ** 2 for x in ls) / len(ls))
        if std < UNIFORM_STD:
            out.append({"category": "uniformity", "severity": "high", "item": f"std dev {round(std, 1)}",
                        "quote": quote(sents[0]),
                        "rule": f"sentence-length std dev {round(std, 1)}, below {UNIFORM_STD} over {len(sents)} sentences (heuristic)",
                        "fix": f'break up the rhythm: cut "{quote(sents[1], 40)[1:-1]}" to a 4-6 word sentence'})
    return {"words": wc, "sentences": len(sents), "findings": out}


def main():
    ap = argparse.ArgumentParser(description="Find stock AI-writing phrases in copy.")
    ap.add_argument("file", nargs="?", help="text/markdown file, or - for stdin")
    ap.add_argument("--input")
    add_format_args(ap)
    args = ap.parse_args()
    path = args.input or args.file
    try:
        if not path:
            raise InputError("no input: pass a file path or - for stdin")
        raw, label = load_text(path)
        res = detect(raw)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    res["file"] = label
    n = len(res["findings"])
    res["per_500_words"] = round(n / max(res["words"], 1) * 500, 1)
    res["verdict"] = "PASS" if n == 0 else f"FIX {n} issues"
    if want_json(args):
        print(json.dumps(res, indent=2))
    else:
        print(f"Read {label}: {res['words']} words, {res['sentences']} sentences")
        for f in res["findings"]:
            print(f"\n[{f['severity']}] {f['category']}: {f['quote']}\n  Rule: {f['rule']}\n  Fix: {f['fix']}")
        print(f"\n{res['verdict']}")
    sys.exit(1 if n else 0)


if __name__ == "__main__":
    main()
