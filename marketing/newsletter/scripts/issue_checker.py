#!/usr/bin/env python3
"""
Newsletter issue checker.
Reads one newsletter issue (HTML or markdown) and checks it before you send: subject and preheader
length, link count and duplicate or placeholder links, plain-text cues (missing alt text, "click here"
links, thin text), image-only sections, unsubscribe link and postal address, and one clear primary
call to action.

Usage:
    python3 issue_checker.py issue.html
    python3 issue_checker.py issue.md --subject "Your subject" --preheader "Preview text"
    python3 issue_checker.py issue.html --format json

Where the subject and preheader come from:
    --subject / --preheader flags, else markdown front matter (subject:, preheader:), else HTML
    <meta name="subject"> / <meta name="preheader"> (or an element whose class or id contains
    "preheader"), else the HTML <title> for the subject. Anything not found is reported as not
    provided, never as zero.

Limits live in ../references/thresholds.json (sources named there); override on the command line.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, unreadable, JSON, or not
readable newsletter text). Standard library only, no network.
"""

import argparse
import json
import os
import re
import sys

from issue_parse import Blocked, parse_html, parse_md
from issue_rules import check, norm_url

HERE = os.path.dirname(os.path.abspath(__file__))
THRESHOLDS = os.path.join(HERE, "..", "references", "thresholds.json")


def load_limits():
    try:
        with open(THRESHOLDS, encoding="utf-8") as fh:
            data = json.load(fh)["issue"]
    except (OSError, ValueError, KeyError):
        raise Blocked("references/thresholds.json is missing or invalid; restore it from the skill folder")
    return data



# ------------------------------------------------------------------ main

def read_issue(path):
    if not os.path.isfile(path):
        raise Blocked("cannot read %s: file not found" % path)
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        raise Blocked("cannot read %s: %s" % (path, exc.strerror or exc))
    if not data.strip():
        raise Blocked("%s is empty: pass a newsletter issue (HTML or markdown)" % path)
    try:
        raw = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Blocked("%s is not UTF-8 text: pass an HTML or markdown issue" % path)
    s = raw.strip()
    if s[:1] in "{[":
        try:
            json.loads(s)
            raise Blocked("%s is JSON, not a newsletter issue: pass HTML or markdown" % path)
        except ValueError:
            pass
    return raw


def sniff_html(path, raw):
    ext = os.path.splitext(path)[1].lower()
    if ext in (".html", ".htm"):
        return True
    if ext in (".md", ".markdown", ".txt"):
        return False
    return len(re.findall(r"</?(html|body|table|div|p|td|a)\b", raw, re.I)) >= 3


def readable(text):
    toks = re.findall(r"[^\W\d_]+", text, re.U)
    if len(toks) < 20:
        return False, "%d readable words found, at least 20 needed" % len(toks)
    vowelled = sum(1 for t in toks if re.search(r"[aeiouyäöüàèéìòù]", t, re.I) or len(t) <= 2)
    if vowelled / len(toks) < 0.7:
        return False, "text does not look like readable prose"
    return True, ""


def build_result(path, iss, findings, missing, real, uniq, ctas):
    words = len(iss.text.split())
    n = len(findings)
    verdict = "PASS" if n == 0 else "FIX %d issue%s" % (n, "" if n == 1 else "s")
    order = {"hard": 0, "fix": 1}
    ranked = sorted(findings, key=lambda f: order[f["severity"]])
    actions, seen = [], set()
    for f in ranked:
        if f["id"] not in seen and len(actions) < 3:
            seen.add(f["id"])
            actions.append("%s: %s" % (f["id"], f["fix"]))
    read = {"file": path, "format": iss.kind, "words": words, "links": len(real), "unique_links": uniq,
            "images": len(iss.images), "primary_ctas": len({norm_url(c["href"]) for c in ctas}),
            "subject": iss.subject, "subject_source": iss.subject_from or None, "preheader": iss.preheader}
    return {"verdict": verdict, "exit": 0 if n == 0 else 1, "read": read, "findings": ranked,
            "not_provided": missing, "next_actions": actions}


def render_text(res):
    r = res["read"]
    out = [res["verdict"]]
    out.append("Read %s (%s): %d words, %d links (%d unique), %d images, %d primary call(s) to action." % (
        r["file"], r["format"], r["words"], r["links"], r["unique_links"], r["images"], r["primary_ctas"]))
    out.append("Subject: %s | Preheader: %s" % (
        ('"%s" (%d chars, from %s)' % (r["subject"], len(r["subject"]), r["subject_source"])) if r["subject"] is not None else "not provided",
        ('"%s" (%d chars)' % (r["preheader"], len(r["preheader"]))) if r["preheader"] is not None else "not provided"))
    if res["findings"]:
        out.append("")
        out.append("Findings:")
        for i, f in enumerate(res["findings"], 1):
            out.append("  %d. [%s] %s at %s: %s" % (i, f["severity"], f["id"], f["where"], f["quote"]))
            out.append("     rule: %s (%s)" % (f["rule"], f["basis"]))
            out.append("     fix:  %s" % f["fix"])
    if res["not_provided"]:
        out.append("")
        out.append("Not provided (not scored as zero):")
        for m in res["not_provided"]:
            out.append("  - " + m)
    if res["next_actions"]:
        out.append("")
        out.append("Next actions:")
        for i, a in enumerate(res["next_actions"], 1):
            out.append("  %d. %s" % (i, a))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Check a newsletter issue (HTML or markdown) before sending.")
    ap.add_argument("issue", nargs="?", help="path to the issue (.html, .htm, .md, .markdown, .txt)")
    ap.add_argument("--input", dest="input_flag", help="same as the positional path")
    ap.add_argument("--subject", help="subject line to check (overrides what is in the file)")
    ap.add_argument("--preheader", help="preheader text to check (overrides what is in the file)")
    ap.add_argument("--max-links", type=int, help="most unique links allowed (default from references/thresholds.json)")
    ap.add_argument("--max-ctas", type=int, help="most distinct primary calls to action allowed (default 1)")
    ap.add_argument("--subject-max", type=int, help="subject length limit in characters (default 60)")
    ap.add_argument("--format", choices=("text", "json"), default="text", help="output format (default: text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args(argv)
    fmt = "json" if args.json else args.format
    path = args.issue or args.input_flag
    try:
        if not path:
            raise Blocked("no input: pass the path to an issue (HTML or markdown)")
        lim = load_limits()
        raw = read_issue(path)
        iss = parse_html(raw) if sniff_html(path, raw) else parse_md(raw)
        ok, why = readable(iss.text)
        if not ok:
            raise Blocked("%s is not a readable newsletter issue: %s" % (path, why))
        opts = {"max_links": args.max_links if args.max_links is not None else lim["max_links"]["value"],
                "max_ctas": args.max_ctas if args.max_ctas is not None else lim["max_primary_ctas"]["value"],
                "subject_max": args.subject_max if args.subject_max is not None else lim["subject_max_chars"]["value"]}
        findings, missing, real, uniq, ctas = check(iss, lim, args.subject, args.preheader, opts)
        res = build_result(path, iss, findings, missing, real, uniq, ctas)
    except Blocked as exc:
        sys.stderr.write("BLOCKED: %s\n" % exc)
        return 2
    except RecursionError:
        sys.stderr.write("BLOCKED: %s is too deeply nested to parse\n" % path)
        return 2
    if fmt == "json":
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(render_text(res))
    return res["exit"]


if __name__ == "__main__":
    sys.exit(main())
