#!/usr/bin/env python3
"""
Name Generator — produce and score candidate brand / domain names from seed words.

Usage:
    python3 scripts/name_generator.py "data,signal,insight"
    python3 scripts/name_generator.py "data,signal" --count 200 --pattern blend
    python3 scripts/name_generator.py "data,signal" --json
"""

import argparse
import json
import re
import sys


PREFIXES = ["go", "get", "try", "use", "join", "hi", "my", "the"]
SUFFIXES = ["ly", "ify", "io", "ai", "lab", "labs", "hq", "co", "stack", "kit",
            "app", "hub", "base", "box", "loop", "core", "dash", "wave", "deck",
            "ish", "able", "wise", "spark", "flow", "grid"]

# TLD treated as suffix in the brand sound
TLD_SUFFIXES = [".io", ".ai", ".co", ".sh", ".so", ".dev", ".app", ".fyi"]

VOWELS = "aeiou"
COMMON_WORDS = {
    "data", "the", "and", "for", "you", "app", "lab", "hub", "code", "build",
    "make", "ship", "fast", "smart", "easy", "good", "best", "new", "now"
}


def vowel_drop(word):
    """Remove inner vowels but keep first letter and last consonant if vowel-final."""
    if len(word) < 3:
        return [word]
    out = [word[0]]
    for ch in word[1:]:
        if ch.lower() not in VOWELS or len(out) < 2:
            out.append(ch)
    return ["".join(out)]


def prefix_suffix(word):
    candidates = []
    for p in PREFIXES:
        candidates.append(p + word)
    for s in SUFFIXES:
        candidates.append(word + s)
    return candidates


def blend(word_a, word_b):
    if len(word_a) < 2 or len(word_b) < 2:
        return []
    a_half = word_a[: max(2, len(word_a) // 2 + 1)]
    b_half_start = word_b[max(1, len(word_b) // 3) :]
    b_half_end = word_b[: max(2, len(word_b) // 2)]
    return [
        a_half + word_b,
        word_a + b_half_start,
        a_half + b_half_start,
        word_b + word_a[: max(2, len(word_a) // 3)],
        b_half_end + a_half,
    ]


def tld_suffix(word):
    return [word + t for t in TLD_SUFFIXES]


def repeat(word):
    return [word + word, word[: max(2, len(word) // 2)] + word]


def pronounceability(name):
    """Score 0-1: ratio of consonant-vowel transitions to total length."""
    s = re.sub(r"[^a-z]", "", name.lower())
    if len(s) < 2:
        return 0.0
    transitions = 0
    for i in range(1, len(s)):
        prev_v = s[i - 1] in VOWELS
        cur_v = s[i] in VOWELS
        if prev_v != cur_v:
            transitions += 1
    return min(transitions / (len(s) - 1), 1.0)


def length_score(name):
    """Score 0-1: 5-10 chars peak, drops off outside that band."""
    base = re.sub(r"\.\w+$", "", name)
    n = len(base)
    if 5 <= n <= 10:
        return 1.0
    if n < 5:
        return n / 5
    return max(0.0, 1.0 - (n - 10) / 10)


def score_name(name):
    """Heuristic 0-100 (internal, not a benchmark): 50% length fit, 50% pronounceability.

    Length peaks at 5-10 letters; pronounceability is the share of consonant/vowel
    alternations. Hyphens, digits, common words and 1-2 letter names are penalised.
    """
    base = re.sub(r"\.\w+$", "", name).lower()
    score = 50 * length_score(name) + 50 * pronounceability(name)
    if "-" in name or any(c.isdigit() for c in name):
        score -= 20
    if base in COMMON_WORDS:
        score -= 15
    if len(base) < 3:
        score -= 30
    return max(0, min(99, round(score)))


def gate_failures(name):
    """Elimination-filter gates (references/naming_framework.md) a name fails, with the fix."""
    base = re.sub(r"\.\w+$", "", name).lower()
    out = []
    if len(base) > 12:
        out.append(f"{len(base)} letters, over the 12-letter limit: shorten to 12 or fewer")
    if "-" in name or any(c.isdigit() for c in name):
        out.append("hyphen or digit: drop it; both are friction over the phone")
    if len(base) < 3:
        out.append("under 3 letters: add a suffix or a second seed")
    run = re.search(r"[^aeiou]{4,}", base)
    if run:
        out.append(f"hard to say: '{run.group(0)}' is a run of 4+ consonants; keep a vowel in it")
    if base in COMMON_WORDS:
        out.append("common word: add a distinctive prefix or suffix")
    return out


def generate(seeds, pattern_filter="all", count=100):
    seeds = [s.strip().lower() for s in seeds if s.strip()]
    origin = {}  # name -> pattern that produced it first

    def add(names, pattern):
        for c in names:
            origin.setdefault(c, pattern)

    for seed in seeds:
        if pattern_filter in ("all", "vowel_drop"):
            add(vowel_drop(seed), "vowel_drop")
        if pattern_filter in ("all", "prefix_suffix"):
            add(prefix_suffix(seed), "prefix_suffix")
        if pattern_filter in ("all", "tld_suffix"):
            add(tld_suffix(seed), "tld_suffix")
        if pattern_filter in ("all", "repeat"):
            add(repeat(seed), "repeat")
    if pattern_filter in ("all", "blend"):
        for a in seeds:
            for b in seeds:
                if a != b:
                    add(blend(a, b), "blend")
    candidates = origin

    scored = []
    for name in candidates:
        fails = gate_failures(name)
        scored.append({
            "name": name,
            "score": score_name(name),
            "pattern": origin[name],
            "passes_filter": not fails,
            "problems": fails,
        })
    scored.sort(key=lambda r: (-r["passes_filter"], -r["score"], r["name"]))
    return scored[:count]


def parse_seeds(raw):
    """Return (seeds, rejected) from a comma/newline separated string."""
    seeds, rejected = [], []
    for part in re.split(r"[,\n]", raw):
        w = part.strip().lower()
        if not w:
            continue
        if re.fullmatch(r"[a-z]{2,}", w):
            if w not in seeds:
                seeds.append(w)
        else:
            rejected.append(part.strip())
    return seeds, rejected


def render_human(report):
    lines = [f"Read {len(report['seeds'])} seed word(s): {', '.join(report['seeds'])}"]
    if report["rejected_seeds"]:
        lines.append("Skipped (letters only, 2+ needed): " + ", ".join(repr(r) for r in report["rejected_seeds"]))
    keep = [r for r in report["candidates"] if r["passes_filter"]]
    lines.append(f"Generated {report['generated']} candidates; {report['passed']} pass the elimination filter; showing {len(report['candidates'])}")
    lines.append("")
    lines.append(f"{'Score':<7}{'Pattern':<16}{'Filter':<8}Name")
    lines.append("-" * 60)
    for r in report["candidates"]:
        lines.append(f"{r['score']:<7}{r['pattern']:<16}{'ok' if r['passes_filter'] else 'FAIL':<8}{r['name']}")
    bad = [r for r in report["candidates"] if not r["passes_filter"]][:5]
    if bad:
        lines.append("")
        lines.append("Fixes for rejected names:")
        for r in bad:
            lines.append(f"  {r['name']}: {'; '.join(r['problems'])}")
    lines.append("")
    lines.append("Score is an internal heuristic (length + consonant/vowel rhythm), not availability.")
    lines.append("Next: check the top 10 in a registrar and your trademark office; read each aloud.")
    lines.append(report["verdict"])
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Generate brand/domain name candidates from seed words. Exit 0 = candidates found, 1 = none pass the filter, 2 = unusable input.")
    parser.add_argument("seeds", nargs="?", help="Comma-separated seed words, e.g. 'data,signal,insight'")
    parser.add_argument("--input", help="File with seed words, comma or newline separated")
    parser.add_argument("--count", type=int, default=100, help="Max candidates to return (default 100)")
    parser.add_argument(
        "--pattern",
        choices=["all", "vowel_drop", "prefix_suffix", "blend", "tld_suffix", "repeat"],
        default="all",
        help="Restrict to one naming pattern",
    )
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    def _one_line(message):
        print(f"ERROR: {message}", file=sys.stderr)
        sys.exit(2)

    parser.error = _one_line
    args = parser.parse_args()

    def bail(msg):
        print(f"ERROR: {msg}", file=sys.stderr)
        return 2

    if args.count < 1:
        return bail("--count must be 1 or more")
    raw = ""
    if args.input:
        try:
            with open(args.input, encoding="utf-8") as fh:
                raw = fh.read()
        except (OSError, UnicodeDecodeError) as exc:
            return bail(f"cannot read {args.input}: {exc}")
    if args.seeds:
        raw += "," + args.seeds
    seeds, rejected = parse_seeds(raw)
    if not seeds:
        return bail("no usable seed words (need letters-only words of 2+ letters)"
                    + (f"; rejected: {', '.join(rejected)}" if rejected else ""))

    results = generate(seeds, args.pattern, 10**9)
    passed = sum(1 for r in results if r["passes_filter"])
    generated = len(results)
    results = results[: args.count]
    if passed:
        verdict = f"PASS {passed} of {generated} candidates survive the filter"
    else:
        verdict = (f"FIX no candidate survives the filter ({generated} generated): "
                   "use shorter seeds (3-8 letters) or a different pattern")
    report = {"seeds": seeds, "rejected_seeds": rejected, "generated": generated,
              "passed": passed, "candidates": results, "verdict": verdict}

    if args.json or args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_human(report))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
