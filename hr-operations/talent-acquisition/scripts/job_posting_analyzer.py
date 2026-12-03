#!/usr/bin/env python3
"""Job Posting Analyzer - audit a job description for exclusionary wording,
masculine-coded words, jargon, inflated requirements and missing sections.

Every finding quotes the line it came from, names the rule and gives a rewrite.
No composite score or grade is produced (a single number cannot tell a good
posting from a bad one reliably).

Usage:
    python3 job_posting_analyzer.py job_description.md
    python3 job_posting_analyzer.py --input job_description.md --format json
    cat jd.md | python3 job_posting_analyzer.py -

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import os
import re
import sys

MIN_WORDS = 40  # below this the text is not a job description

# phrase -> replacement (internal heuristic lists; they prompt a human review)
EXCLUSIONARY = {
    "native english speaker": "fluent English (state the level the role needs)",
    "young and dynamic": "motivated",
    "digital native": "comfortable with digital tools",
    "culture fit": "values alignment (name the values)",
    "man enough": "capable",
    "manpower": "staffing",
    "chairman": "chair",
    "he/his": "they/their",
    "she/her": "they/their",
    "able-bodied": "(state the essential physical requirements, or delete)",
    "clean-shaven": "(delete: appearance is not a job requirement)",
    "must be available 24/7": "(state the real on-call rota, e.g. 1 week in 6)",
}

MASCULINE_CODED = {
    "aggressive": "proactive",
    "assertive": "clear and direct",
    "competitive": "motivated by results",
    "dominant": "leading",
    "fearless": "willing to try new things",
    "headstrong": "persistent",
    "hero": "contributor",
    "hustle": "work with urgency",
    "ninja": "expert",
    "outspoken": "open",
    "rockstar": "expert",
    "rock star": "expert",
    "superior": "excellent",
    "warrior": "advocate",
    "boast": "share",
}

JARGON = {
    "synergy": "collaboration",
    "leverage": "use",
    "paradigm": "model",
    "disrupt": "change",
    "bleeding edge": "modern",
    "move the needle": "make a measurable difference",
    "circle back": "follow up",
    "deep dive": "detailed review",
    "low-hanging fruit": "quick wins",
    "thought leader": "recognised expert",
    "game changer": "(say what changes, with a number)",
    "best-in-class": "(say what it is better than, or delete)",
    "world-class": "(say what it is better than, or delete)",
    "fast-paced environment": "(describe the actual workload and deadlines)",
    "wear many hats": "(list the 2-3 areas you mean)",
    "self-starter": "works without close supervision (give an example)",
    "hit the ground running": "(state the onboarding plan)",
    "guru": "expert",
    "wizard": "expert",
}

SECTIONS = {
    "responsibilities": (r"responsibilit|what you.?ll do|the role|your role|day.to.day|what you will do",
                         "## Responsibilities\n- [Verb] [deliverable] [impact]"),
    "requirements": (r"requirement|qualification|must have|what you.?ll bring|who you are|what you will bring",
                     "## Requirements\n**Must have:**\n- [skill]\n**Nice to have:**\n- [skill]"),
}
PAY_RE = re.compile(r"(\$|€|£|usd|eur|gbp|chf)\s?\d|\d[\d,.]*\s?(k\b|usd|eur|gbp|chf)|salary|pay range|compensation", re.I)


def fail(msg):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(2)


def read_text(path):
    if path == "-":
        data = sys.stdin.read()
    else:
        if not os.path.isfile(path):
            fail(f"file not found: {path}")
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = f.read()
        except (UnicodeDecodeError, OSError) as e:
            fail(f"cannot read {path} as UTF-8 text ({e.__class__.__name__})")
    return data


def validate(text):
    words = text.split()
    if not text.strip():
        fail("input is empty")
    if len(words) < MIN_WORDS:
        fail(f"only {len(words)} words; a job description needs at least {MIN_WORDS}")
    stripped = text.strip()
    if stripped[0] in "{[":
        try:
            json.loads(stripped)
            fail("input is JSON, not a job description")
        except ValueError:
            pass
    letters = sum(c.isalpha() for c in text)
    if letters < 0.5 * len(text.replace("\n", "").replace(" ", "")):
        fail("input is mostly non-letters; not a job description")
    if sum(1 for w in words if re.search(r"[aeiouAEIOU]", w)) < 0.6 * len(words):
        fail("input does not look like natural-language text")


def is_heading(line):
    s = line.strip()
    if not s:
        return False
    if s.startswith("#"):
        return True
    if re.fullmatch(r"\*\*[^*]+\*\*:?", s) or (s.endswith(":") and len(s) <= 60 and not re.match(r"[-*]\s", s)):
        return True
    return False


def is_bullet(line):
    return bool(re.match(r"\s*([-*•]|\d+[.)])\s+", line))


def flesch(text):
    words = text.split()
    sentences = max(1, len([s for s in re.split(r"[.!?]+(?:\s|$)", text) if s.strip()]))
    syl = 0
    for w in words:
        w = w.lower().strip(".,!?;:'\"()-*#")
        syl += max(1, len(re.findall(r"[aeiouy]+", w)))
    return round(206.835 - 1.015 * len(words) / sentences - 84.6 * syl / len(words), 1)


def analyze(text):
    lines = text.splitlines()
    findings = []

    def add(rule, line_no, quote, threshold, fix, rewrite=None):
        f = {"rule": rule, "line": line_no, "quote": quote.strip(), "threshold": threshold, "fix": fix}
        if rewrite:
            f["rewrite"] = rewrite.strip()
        findings.append(f)

    for table, rule, label in ((EXCLUSIONARY, "exclusionary-phrase", "exclusionary wording"),
                               (MASCULINE_CODED, "masculine-coded-word", "masculine-coded wording (heuristic list)"),
                               (JARGON, "jargon", "buzzword (heuristic list)")):
        for i, line in enumerate(lines, 1):
            for term, rep in table.items():
                pat = re.compile(r"(?<![\w])" + re.escape(term) + r"\w*(?![\w])" if table is not EXCLUSIONARY
                                 else re.escape(term), re.I)
                m = pat.search(line)
                if m:
                    rewrite = pat.sub(rep, line) if not rep.startswith("(") else None
                    add(rule, i, line, f"any use of '{term}' is flagged as {label}",
                        f"Replace '{m.group(0)}' with: {rep}", rewrite)

    # requirements: header-delimited bullet counts
    in_must, must = False, []
    for i, line in enumerate(lines, 1):
        if is_heading(line):
            low = line.lower()
            in_must = bool(re.search(r"requirement|qualification|must have|what you.?ll bring|who you are", low)) \
                and not re.search(r"nice|preferred|bonus", low)
        elif in_must and is_bullet(line):
            must.append((i, line))
    if len(must) > 7:
        add("too-many-must-haves", must[7][0], must[7][1],
            f"more than 7 must-have bullets (heuristic); found {len(must)}",
            f"Keep the 5-7 that the person fails without; move the other {len(must) - 7} under a 'Nice to have' heading.")

    for i, line in enumerate(lines, 1):
        for m in re.finditer(r"(\d+)\s*\+?\s*(?:years?|yrs?)", line, re.I):
            if int(m.group(1)) >= 8:
                add("years-inflation", i, line, "8+ years named as a requirement (heuristic)",
                    f"Replace '{m.group(0)}' with the outcome needed, e.g. 'has led a production migration end to end'.",
                    line.replace(m.group(0), "proven experience delivering [named outcome]"))

    low = text.lower()
    for name, (pat, snippet) in SECTIONS.items():
        if not any(is_heading(l) and re.search(pat, l.lower()) for l in lines):
            add("missing-section", 0, f"(no '{name}' heading)", f"posting should have a {name} section",
                f"Add a heading, e.g.:\n{snippet}")
    if not PAY_RE.search(text):
        add("no-pay-information", 0, "(no salary or pay range found)", "a pay range is expected on the posting",
            "Add: '## Compensation\\n- Base: [min]-[max] [currency] per year'")

    fre = flesch(text)
    if fre < 30:
        long_sentences = sorted(re.split(r"(?<=[.!?])\s+", text), key=lambda s: -len(s.split()))[:1]
        add("hard-to-read", 0, long_sentences[0][:160], f"Flesch Reading Ease {fre} < 30 (heuristic)",
            "Split sentences over 25 words and replace long words with short ones.")
    wc = len(text.split())
    if wc > 1000:
        add("too-long", 0, f"({wc} words)", "over 1000 words (heuristic)", "Cut to the 300-800 words candidates read.")

    stats = {
        "words": wc,
        "lines": len(lines),
        "bullets": sum(1 for l in lines if is_bullet(l)),
        "must_have_bullets": len(must),
        "flesch_reading_ease": fre,
    }
    return stats, findings


def next_actions(findings):
    order = ["exclusionary-phrase", "missing-section", "no-pay-information", "too-many-must-haves",
             "years-inflation", "masculine-coded-word", "jargon", "hard-to-read", "too-long"]
    seen, out = set(), []
    for rule in order:
        n = sum(1 for f in findings if f["rule"] == rule)
        if n and rule not in seen:
            seen.add(rule)
            out.append(f"Fix the {n} '{rule}' finding(s) first." if not out else f"Then the {n} '{rule}' finding(s).")
        if len(out) == 3:
            break
    return out


def render(path, stats, findings):
    out = [f"Job posting audit: {path}",
           f"Read: {stats['words']} words, {stats['lines']} lines, {stats['bullets']} bullets "
           f"({stats['must_have_bullets']} under requirements), Flesch {stats['flesch_reading_ease']}", ""]
    if not findings:
        out.append("PASS: no findings")
        return "\n".join(out)
    out.append(f"FIX {len(findings)} issues")
    out.append("")
    for n, f in enumerate(findings, 1):
        where = f"line {f['line']}" if f["line"] else "whole posting"
        out.append(f"{n}. [{f['rule']}] {where}: \"{f['quote'][:140]}\"")
        out.append(f"   Rule: {f['threshold']}")
        out.append(f"   Fix: {f['fix']}")
        if f.get("rewrite"):
            out.append(f"   Rewrite: {f['rewrite'][:200]}")
    out.append("")
    out.append("Next actions:")
    for a in next_actions(findings):
        out.append(f"  - {a}")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Audit a job description for bias, jargon, inflated requirements and missing sections.")
    p.add_argument("input", nargs="?", help="job description file (text/markdown), or - for stdin")
    p.add_argument("--input", "--file", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        p.error("an input file is required")
    text = read_text(path)
    validate(text)
    stats, findings = analyze(text)
    if a.json or a.format == "json":
        print(json.dumps({"input": path, "verdict": "FIX" if findings else "PASS", "read": stats,
                          "findings": findings, "next_actions": next_actions(findings)}, indent=2))
    else:
        print(render(path, stats, findings))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
