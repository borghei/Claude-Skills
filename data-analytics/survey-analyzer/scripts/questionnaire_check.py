#!/usr/bin/env python3
"""
questionnaire_check.py - check a survey questionnaire before it goes out.

Reads a questions JSON (id, text, type likert|single|multi|numeric|open, scale, options) and flags
leading wording, double-barrelled questions, unbalanced or unlabelled scales, choice questions with
no "none / not applicable" option, and numeric answer ranges that overlap or leave gaps. Each
finding quotes the question, names the rule and gives a rewrite or exact change.

Usage:
    python3 questionnaire_check.py questions.json
    python3 questionnaire_check.py questions.json --rules my_rules.json --format json

Exit codes: 0 clean, 1 findings to act on, 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import survey_core as core
from survey_core import Finding, TYPES

RULES_PATH = Path(__file__).resolve().parent.parent / "references" / "question-rules.json"
H = "internal heuristic"
NUM = r"(\d+(?:\.\d+)?)"
TAIL = r"(?:\s*[a-z%/ ]*)?"
STEMS = ("with", "about", "of", "for", "on", "in", "regarding", "at", "to")


def load_rules(path: Optional[str]) -> Dict[str, Any]:
    rules = core.load_json(str(path or RULES_PATH), "rules JSON")
    if not isinstance(rules, dict):
        raise core.InputError(f"{path} must be a JSON object of rule lists")
    for key in ("leading_phrases", "loaded_words", "double_barrel_exclusions", "neutral_words", "negative_words",
                "positive_words", "escape_words"):
        if not isinstance(rules.get(key), list) or not all(isinstance(x, str) for x in rules[key]):
            raise core.InputError(f"rules file is missing a list of strings for '{key}'")
    return rules


def has(text: str, words: List[str]) -> Optional[str]:
    return next((w for w in words if re.search(r"(?<![\w'])" + re.escape(w.lower()) + r"(?![\w])", text.lower())), None)


def polarity(label: str, r: Dict[str, Any]) -> int:
    if has(label, r["neutral_words"]) and not has(label, r["negative_words"] + r["positive_words"]) or has(label, ["neither"]):
        return 0
    if has(label, r["negative_words"]):
        return -1
    return 1 if has(label, r["positive_words"]) else 0


def parse_range(opt: str) -> Optional[Tuple[Optional[float], Optional[float]]]:
    s = opt.lower().replace(",", "").replace("$", "").replace("€", "").replace("£", "").replace("–", "-").replace("—", "-").strip()
    pats = [(rf"(?:under|below|less than|fewer than|<)\s*{NUM}{TAIL}", lambda a: (None, a[0] - 1)),
            (rf"up to\s*{NUM}{TAIL}", lambda a: (None, a[0])),
            (rf"(?:over|above|more than|greater than|>)\s*{NUM}{TAIL}", lambda a: (a[0] + 1, None)),
            (rf"{NUM}\s*(?:\+|plus|or more|and over|and above|or older){TAIL}", lambda a: (a[0], None)),
            (rf"{NUM}\s*(?:-|to)\s*{NUM}{TAIL}", lambda a: (a[0], a[1]))]
    for pat, fn in pats:
        m = re.fullmatch(pat, s)
        if m:
            return fn([float(g) for g in m.groups()])
    return None


def check_ranges(qid: str, opts: List[str]) -> List[Finding]:
    parsed = [(o, parse_range(o)) for o in opts]
    ranges = sorted(((o, r) for o, r in parsed if r), key=lambda x: (x[1][0] is not None, x[1][0] or 0))
    if len(ranges) < 2 or len(ranges) < 0.6 * len(opts):
        return []
    out: List[Finding] = []
    top_o, (_, top_hi) = ranges[0]
    for o, (lo, hi) in ranges[1:]:
        if lo is not None and top_hi is not None and lo <= top_hi:
            out.append(Finding("overlapping-ranges", qid, f'options "{top_o}" and "{o}" both include {lo:g}',
                               f"answer ranges must not share a value ({H})", f'Change one boundary so the ranges meet once, e.g. make "{top_o}" end at {lo - 1:g}.', 2))
        elif lo is not None and top_hi is not None and lo > top_hi + 1 and float(lo).is_integer() and float(top_hi).is_integer():
            out.append(Finding("range-gap", qid, f'no option covers {top_hi + 1:g}' + (f' to {lo - 1:g}' if lo - 1 > top_hi + 1 else '') + f' (between "{top_o}" and "{o}")',
                               f"answer ranges must cover every possible value ({H})", f'Extend "{top_o}" to end at {lo - 1:g}, or start "{o}" at {top_hi + 1:g}.', 2))
        if hi is None or (top_hi is not None and hi > top_hi):
            top_o, top_hi = o, hi
    if ranges[-1][1][1] is not None and top_hi is not None:
        out.append(Finding("range-gap", qid, f'the highest option "{ranges[-1][0]}" stops at {top_hi:g}; larger values have no option',
                           f"a numeric banded question needs an open top band ({H})", f'Add an open top band after it, e.g. "{top_hi + 1:g}+".', 3))
    return out


def rewrite_leading(text: str, phrase: str, loaded: Optional[str]) -> str:
    agree = ("don't you agree", "do you agree that", "wouldn't you agree", "you would agree", "isn't it true", "don't you think")
    rest = re.split(r"\bthat\b", text, maxsplit=1, flags=re.I)
    statement = rest[1].strip(" ?") if len(rest) > 1 else ""
    if loaded and statement:
        m = re.match(rf"(.+?)\s+(?:is|are|was|were)\s+(?:\w+\s+)?{re.escape(loaded)}\b", statement, flags=re.I)
        if m:
            return f"How would you rate {m.group(1)}?"
    if loaded:
        return re.sub(r"\s{2,}", " ", re.sub(rf"\b{re.escape(loaded)}\b", "", text, flags=re.I)).replace(" ?", "?").strip()
    if phrase in agree and statement:
        return f"To what extent do you agree or disagree: {statement}?"
    return 'Ask without the push, e.g. "How would you rate <the thing>?" on a scale from negative to positive'


def split_barrel(text: str) -> Optional[str]:
    m = re.search(r"^(.*?)\s+(?:and/or|and|or|&)\s+(.*?)\s*\?*$", text.strip(), flags=re.I)
    if not m:
        return None
    left, right = m.group(1), m.group(2)
    words = left.split()
    idx = max((i for i, w in enumerate(words) if w.lower() in STEMS), default=-1)
    if idx >= 0 and idx < len(words) - 1:
        stem, a = " ".join(words[: idx + 1]), " ".join(words[idx + 1:])
        return f'"{stem} {a}?" and "{stem} {right}?" (check the wording)'
    return f'"{left}?" and "{right[0].upper() + right[1:]}?" (check the wording)'


def check_question(q: Dict[str, Any], r: Dict[str, Any]) -> Tuple[List[Finding], Optional[str]]:
    qid, text, typ = q["_id"], q.get("text"), q.get("type")
    f: List[Finding] = []
    if not isinstance(text, str) or not text.strip():
        return [Finding("question-incomplete", qid, "no question text", "every question needs its wording", "Add a 'text' field.", 1)], None
    if typ not in TYPES:
        f.append(Finding("unknown-type", qid, f'type {typ!r} on "{text[:60]}"', f"type must be one of {', '.join(TYPES)}", f"Set type to one of {', '.join(TYPES)}.", 2))
    rewrite = None
    phrase, loaded = has(text, r["leading_phrases"]), has(text, r["loaded_words"])
    if phrase or loaded:
        rewrite = rewrite_leading(text, phrase or "", loaded)
        f.append(Finding("leading-question", qid, f'"{text}" uses "{loaded or phrase}"', f"wording that signals the preferred answer biases responses ({H})", f'Reword neutrally: "{rewrite}"', 1))
    if typ in ("likert", "single", "numeric") and not has(text, r["double_barrel_exclusions"]):
        conn = re.search(r"\b(and/or|and|or)\b|&|(?<=\w)/(?=\w)", text)
        if conn and not re.match(r"(?i)\s*(which|what|how many)\b.*\bor\b", text):
            suggestion = split_barrel(text)
            f.append(Finding("double-barrelled", qid, f'"{text}" joins two things with "{conn.group(0)}" but takes one answer',
                             f"one question should ask about one thing, or the answer cannot be read ({H}; possible, check by eye)",
                             "Split into " + suggestion if suggestion else "Ask the two parts as separate questions.", 1))
            rewrite = rewrite or suggestion
    labels = (q["scale_norm"] or {}).get("labels") if typ == "likert" else (q.get("options") if typ == "single" else None)
    if typ == "likert":
        sc = q["scale_norm"]
        if not sc:
            f.append(Finding("scale-missing", qid, f'likert question "{text[:60]}" has no usable scale', "a rating question needs a scale (an integer, or min, max and labels)", 'Add "scale": {"min": 1, "max": 5, "labels": [...]}.', 2))
        else:
            pts = sc["max"] - sc["min"] + 1
            if not r.get("min_scale_points", 3) <= pts <= r.get("max_scale_points", 11):
                f.append(Finding("scale-length", qid, f"{pts}-point scale", f"rating scales of {r.get('min_scale_points', 3)} to {r.get('max_scale_points', 11)} points are workable; others lose or blur information ({H}; configurable in rules)", "Use 5 or 7 points unless you have a reason.", 4))
            if not labels:
                f.append(Finding("scale-unlabelled", qid, f"{pts}-point scale with no labels on the points", f"unlabelled points are read differently by different people ({H})", f"Add a 'labels' list of {pts} words, from negative to positive.", 3))
            elif len(labels) != pts:
                f.append(Finding("scale-labels-mismatch", qid, f"{len(labels)} labels for a {pts}-point scale", "one label per scale point", f"Provide exactly {pts} labels.", 2))
    if labels and all(isinstance(x, str) for x in labels) and (typ == "likert" or len(labels) >= 3):
        pols = [polarity(x, r) for x in labels]
        if pols.count(1) != pols.count(-1) and (pols.count(1) or pols.count(-1)):
            f.append(Finding("unbalanced-scale", qid, f'{pols.count(1)} positive vs {pols.count(-1)} negative options: ' + ", ".join(f'"{x}"' for x in labels),
                             f"a scale needs as many positive as negative points around the midpoint ({H})", "Add the missing opposite points, e.g. a mirrored pair for each side, or replace with an agree/disagree or satisfied/dissatisfied scale.", 2))
    opts = q.get("options") if isinstance(q.get("options"), list) else None
    if typ in ("single", "multi") and opts and all(isinstance(o, str) for o in opts):
        low = {o.strip().lower() for o in opts}
        ranged = sum(1 for o in opts if parse_range(o)) >= 0.6 * len(opts)
        if not has(" | ".join(opts), r["escape_words"]) and low != {"yes", "no"} and not ranged:
            add = "None of these" if typ == "multi" else "Not applicable"
            f.append(Finding("missing-escape", qid, f'options {", ".join(repr(o) for o in opts[:4])}{" ..." if len(opts) > 4 else ""} include no none / not applicable / other',
                             f"respondents who fit no option must not be forced to pick one ({H})", f'Add "{add}" (and "Other (please specify)" if the list is not exhaustive).', 3))
        if opts:
            f += check_ranges(qid, opts)
    return f, rewrite


def main() -> int:
    p = argparse.ArgumentParser(description="Check a survey questionnaire (questions JSON) for leading or double-barrelled "
                                "questions, unbalanced scales, missing none/N-A options and overlapping numeric ranges.",
                                epilog="Exit codes: 0 clean, 1 findings to act on, 2 unusable input.")
    p.add_argument("input", help="questions JSON: a list, or {\"questions\": [...]}")
    p.add_argument("--rules", help="word lists and limits JSON (default: references/question-rules.json)")
    p.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    a = p.parse_args()
    rules = load_rules(a.rules)
    qs = core.load_questions(a.input)
    findings: List[Finding] = []
    rewrites: List[str] = []
    ids = Counter()
    for q in qs:
        q["_id"] = str(q.get("id") or f"Q{q['_index']}")
        ids[q["_id"]] += 1
        fs, rw = check_question(q, rules)
        findings += fs
        if rw and any(x.code in ("leading-question", "double-barrelled") for x in fs):
            rewrites.append(f"{q['_id']}: {rw}")
    findings += [Finding("duplicate-id", i, f"id '{i}' is used by {n} questions", "ids must be unique so answers map to one question", "Rename so each id is unique.", 2) for i, n in ids.items() if n > 1]
    read = [f"Read {a.input}: {len(qs)} questions ({', '.join(f'{k} {v}' for k, v in Counter(str(q.get('type')) for q in qs).items())}); "
            f"rules from {a.rules or 'references/question-rules.json'}"]
    report = core.build_report("questionnaire_check", read, findings, [], {"questions": len(qs)},
                               ("Suggested rewrites (paste-ready, check the wording)", rewrites) if rewrites else None)
    return core.emit(report, a.format)


if __name__ == "__main__":
    core.run(main)
