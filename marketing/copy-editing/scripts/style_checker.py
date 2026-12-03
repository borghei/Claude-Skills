#!/usr/bin/env python3
"""Style consistency checker for copy.

Checks one or more files for mixed conventions: Oxford comma, heading case,
contractions, small-number style, bullet punctuation, quote marks and dashes.
Mixed usage is reported with quoted examples and the edit to make. With several
files it also flags files whose dominant style differs from the first file.

Usage:
    python3 scripts/style_checker.py article.md
    python3 scripts/style_checker.py doc1.md doc2.md --format json
    python3 scripts/style_checker.py --file article.md        # legacy form

Exit codes: 0 consistent, 1 inconsistencies, 2 unusable input (any file missing or not prose).
"""
import argparse
import json
import re
import sys

from copy_common import InputError, add_format_args, context, load_text, quote, want_json

SMALL = {"one", "two", "three", "four", "five", "six", "seven", "eight", "nine"}
MINOR = {"a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by", "vs"}


def prose(raw):
    t = re.sub(r"```.*?```", "", raw, flags=re.S)
    t = re.sub(r"^---\n.*?\n---\n", "", t, flags=re.S)
    t = re.sub(r"`[^`]*`", "", t)
    t = re.sub(r"^\s*\|.*\|\s*$", "", t, flags=re.M)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    return t


def ex(text, m, pad=25):
    return quote(context(text, m.start(), m.end(), pad), 120)


def check_oxford(t):
    w = list(re.finditer(r"\b\w+, \w+, and \w+", t))
    wo = [m for m in re.finditer(r"\b\w+, \w+ and \w+", t)]
    if w and wo:
        m = wo[0]
        fix = re.sub(r"(\w+) and (\w+)$", r"\1, and \2", m.group(0)) if w else m.group(0)
        return {"style": None, "examples": [ex(t, m)], "detail": f"{len(w)} with Oxford comma, {len(wo)} without",
                "fix": f'rewrite as "{fix}" (majority style: Oxford comma)' if len(w) >= len(wo) else "add the comma in the majority-style lists"}
    return {"style": "oxford" if w else "no-oxford" if wo else "n/a"}


def check_heading_case(t):
    heads = re.findall(r"^#{1,6}\s+(.+)$", t, re.M)
    title = sent = 0
    ex_t = ex_s = None
    for h in heads:
        ws = h.split()
        if len(ws) < 3:
            continue
        rest = [x for x in ws[1:] if x.lower() not in MINOR and x[0].isalpha()]
        if not rest:
            continue
        if sum(x[0].isupper() for x in rest) > len(rest) * 0.5:
            title += 1
            ex_t = ex_t or h
        else:
            sent += 1
            ex_s = ex_s or h
    if title and sent:
        minority, mex = (ex_t, "sentence case") if sent >= title else (ex_s, "Title Case")
        target = ex_s if sent >= title else ex_t
        return {"style": None, "examples": [quote(ex_t), quote(ex_s)],
                "detail": f"{title} Title Case headings, {sent} sentence case",
                "fix": f"convert {quote(minority)} to {mex} (match the majority)"}
    return {"style": "title" if title else "sentence" if sent else "n/a"}


def check_contractions(t):
    con = list(re.finditer(r"\b\w+n't\b|\b(?:it|that|there|he|she|what|let)'s\b|\b\w+'(?:re|ve|ll|d|m)\b", t, re.I))
    full = list(re.finditer(r"\b(?:do|does|did|is|are|was|were|will|would|could|should|have|has) not\b|\bcannot\b|\b(?:it|that|there|he|she) is\b|\b(?:we|they|you) are\b", t, re.I))
    if con and full:
        m = full[0]
        return {"style": None, "examples": [ex(t, con[0]), ex(t, m)],
                "detail": f"{len(con)} contractions, {len(full)} full forms",
                "fix": "use contractions throughout (e.g. 'do not' -> \"don't\")" if len(con) >= len(full) else "spell out the contractions (e.g. \"don't\" -> 'do not')"}
    return {"style": "contractions" if con else "full" if full else "n/a"}


def check_numbers(t):
    body = re.sub(r"^#{1,6}.*$", "", t, flags=re.M)
    body = re.sub(r"^\s*\d+[.)]\s", "", body, flags=re.M)
    spelled = list(re.finditer(r"\b(" + "|".join(SMALL) + r")\b(?!\s*(?:-|of a kind))", body, re.I))
    digits = [m for m in re.finditer(r"(?<![\w$.,/:-])[1-9](?![\w%.,:/-]|\s*(?:%|x\b|am\b|pm\b))", body)
              if not re.match(r"\s*(?:[A-Za-z]*\d|\.\d)", body[m.end():m.end() + 2])]
    if spelled and digits:
        m = digits[0]
        word = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"][int(m.group(0))]
        return {"style": None, "examples": [ex(body, spelled[0]), ex(body, m)],
                "detail": f"{len(spelled)} spelled-out and {len(digits)} digit uses of 1-9",
                "fix": f'pick one rule (spell out 1-9, digits for 10+): change "{m.group(0)}" to "{word}" or the reverse'}
    return {"style": "spelled" if spelled else "digits" if digits else "n/a"}


def check_lists(t):
    items = re.findall(r"^\s*[-*]\s+(.+?)\s*$", t, re.M)
    if len(items) < 3:
        return {"style": "n/a"}
    per = [i for i in items if i.endswith(".")]
    non = [i for i in items if not i.endswith(".")]
    if per and non:
        bad = non[0] if len(non) <= len(per) else per[0]
        fixed = bad + "." if len(non) <= len(per) else bad.rstrip(".")
        return {"style": None, "examples": [quote(bad)], "detail": f"{len(per)} items end with a period, {len(non)} do not",
                "fix": f'change to {quote(fixed)} (match the majority)'}
    return {"style": "periods" if per else "no-periods"}


def check_quotes(t):
    curly = list(re.finditer("[“”‘’]", t))
    straight = list(re.finditer("[\"']", t))
    if curly and straight:
        m = straight[0] if len(straight) <= len(curly) else curly[0]
        return {"style": None, "examples": [ex(t, m)], "detail": f"{len(curly)} curly and {len(straight)} straight quote/apostrophe marks",
                "fix": "convert all to curly quotes" if len(curly) >= len(straight) else "convert all to straight quotes"}
    return {"style": "curly" if curly else "straight" if straight else "n/a"}


def check_dashes(t):
    em = list(re.finditer("—", t))
    dbl = list(re.finditer(r"(?<!-)--(?!-)", t))
    spaced = [m for m in em if t[max(0, m.start() - 1): m.start()] == " " and t[m.end(): m.end() + 1] == " "]
    tight = [m for m in em if m not in spaced]
    issues, exs, fixes = [], [], []
    if em and dbl:
        issues.append(f"{len(em)} em dashes and {len(dbl)} double hyphens")
        exs.append(ex(t, dbl[0]))
        fixes.append("replace '--' with an em dash")
    if spaced and tight:
        issues.append(f"{len(spaced)} spaced and {len(tight)} unspaced em dashes")
        exs.append(ex(t, tight[0]))
        fixes.append("use one spacing style for em dashes")
    if issues:
        return {"style": None, "examples": exs, "detail": "; ".join(issues), "fix": "; ".join(fixes)}
    return {"style": "em" if em else "double" if dbl else "n/a"}


CHECKS = [("oxford_comma", check_oxford), ("heading_case", check_heading_case),
          ("contractions", check_contractions), ("number_format", check_numbers),
          ("list_punctuation", check_lists), ("quote_style", check_quotes), ("dash_usage", check_dashes)]


def analyze(raw, label):
    t = prose(raw)
    checks = {n: f(t) for n, f in CHECKS}
    findings = [{"rule": n, "file": label, "detail": c["detail"], "quote": c["examples"], "fix": c["fix"]}
                for n, c in checks.items() if c.get("style", "x") is None]
    return {"file": label, "words": len(raw.split()), "checks": checks, "findings": findings}


def main():
    ap = argparse.ArgumentParser(description="Check style consistency in one or more copy files.")
    ap.add_argument("files", nargs="*", help="text/markdown files, or - for stdin")
    ap.add_argument("--input", help="same as one positional file")
    ap.add_argument("--file", help="legacy: single file")
    ap.add_argument("--files", nargs="+", dest="files_legacy", help="legacy: several files")
    add_format_args(ap)
    args = ap.parse_args()
    paths = list(args.files) + ([args.input] if args.input else []) + ([args.file] if args.file else []) + (args.files_legacy or [])
    try:
        if not paths:
            raise InputError("no input: pass one or more file paths")
        results = []
        for p in paths:
            raw, label = load_text(p)
            results.append(analyze(raw, label))
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)

    cross = []
    if len(results) > 1:
        base = results[0]
        for r in results[1:]:
            for n, _ in CHECKS:
                a, b = base["checks"][n].get("style"), r["checks"][n].get("style")
                if a and b and "n/a" not in (a, b) and a != b:
                    cross.append({"rule": n, "file": r["file"], "detail": f"{r['file']} uses '{b}', {base['file']} uses '{a}'",
                                  "quote": [], "fix": f"edit {r['file']} to '{a}' style, or document the exception"})
    total = sum(len(r["findings"]) for r in results) + len(cross)
    verdict = "PASS" if total == 0 else f"FIX {total} issues"
    if want_json(args):
        print(json.dumps({"files": results, "cross_file": cross, "verdict": verdict}, indent=2))
    else:
        for r in results:
            print(f"Read {r['file']}: {r['words']} words")
            for f in r["findings"]:
                print(f"  [{f['rule']}] {f['detail']}")
                for q in f["quote"]:
                    print(f"    e.g. {q}")
                print(f"    Fix: {f['fix']}")
        for f in cross:
            print(f"  [cross-file {f['rule']}] {f['detail']}\n    Fix: {f['fix']}")
        print(f"\n{verdict}")
    sys.exit(1 if total else 0)


if __name__ == "__main__":
    main()
