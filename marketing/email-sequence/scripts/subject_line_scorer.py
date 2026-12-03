#!/usr/bin/env python3
"""
Email Sequence Subject Line Checker

Checks lifecycle-email subject lines (welcome, nurture, trial, re-engagement)
for problems that cost opens or trust, and rewrites each one from the user's
own words. No score: a subject either has findings or it does not.

Rules (severity):
  unrendered-merge-tag  hard   {{first_name}}, {company}, *|FNAME|*, %%NAME%%
  unfilled-placeholder  hard   template text such as [Product], [First Name], [Result]
  fake-reply-prefix     hard   "Re:" / "Fwd:" on a first send
  unreadable            hard   most words are keyboard mash or have no vowels
  generic               fix    nothing specific: no number, name, date or 2+ content words
  too-long              fix    over 50 characters (heuristic)
  spam-phrase           fix    "act now", "urgent", "100% free" ... (heuristic list)
  all-caps              fix    shouted words that are not known acronyms
  punctuation           fix    "!!", "?!", "..." or two or more "!"

Usage:
    python3 subject_line_scorer.py "Your trial ends tomorrow"
    python3 subject_line_scorer.py --file subjects.txt --format json
    python3 subject_line_scorer.py "Quick question" --about "your March export"

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MOBILE_VISIBLE = 35  # heuristic: many phone inboxes show roughly 30-40 characters
DESKTOP_MAX = 50     # heuristic: keep the whole subject readable on desktop clients
HEURISTIC = "internal heuristic"

MERGE_TAG_RE = re.compile(
    r"\{\{[^{}]*\}\}"                      # {{first_name}}, {{ company | default }}
    r"|\{[A-Za-z_][\w .|:-]{0,30}\}"       # {first_name}
    r"|\*\|[A-Z0-9_]+\|\*"                 # *|FNAME|*
    r"|%%?[A-Za-z_]+%%?"                   # %%FIRSTNAME%% / %FIRSTNAME%
)
PLACEHOLDER_WORDS = (
    "name", "first name", "firstname", "last name", "company", "product", "result", "timeframe",
    "role", "topic", "resource name", "number", "feature", "date", "city", "title", "industry",
    "their challenge", "audience", "asset", "status", "company name", "x",
)
BRACKET_RE = re.compile(r"\[([^\]]{1,30})\]")

FAKE_PREFIX_RE = re.compile(r"^\s*(re|fwd?|fw)\s*:\s*", re.IGNORECASE)

# Heuristic list: content filters weigh many signals; no single phrase is decisive.
SPAM_PHRASES = [
    "100% free", "act now", "limited time", "once in a lifetime", "click here", "buy now",
    "order now", "no obligation", "risk-free", "risk free", "make money", "earn extra",
    "guaranteed", "guarantee", "urgent", "winner", "congratulations", "miracle", "cash",
]
FREE_RE = re.compile(r"\bfree\b(?!\s+(trial|plan|account|tier|version|template|guide|workshop|webinar))", re.IGNORECASE)

ACRONYMS = {
    "API", "CEO", "CTO", "CFO", "CMO", "COO", "CRM", "ERP", "SDK", "SEO", "ROI", "KPI", "OKR",
    "B2B", "B2C", "USA", "FAQ", "PDF", "CSV", "AWS", "GDPR", "HIPAA", "SOC", "ISO", "SQL",
    "URL", "ETA", "RSVP", "NYC", "SMS", "MRR", "ARR", "NPS", "UX", "UI", "AI", "ML", "HR",
}

STOP = {
    "a", "an", "the", "to", "for", "of", "on", "in", "at", "by", "with", "and", "or", "your",
    "you", "our", "we", "us", "i", "my", "me", "is", "are", "be", "it", "this", "that", "from",
    "about", "just", "here", "there", "has", "have", "its", "so", "all", "any", "some", "now",
    "can", "will", "do", "what", "how", "why", "did", "was", "get", "got", "re",
}
GENERIC = {
    "hello", "hi", "hey", "quick", "question", "questions", "checking", "check", "following",
    "follow", "up", "touching", "base", "update", "updates", "news", "newsletter", "info",
    "information", "important", "note", "reminder", "thing", "things", "stuff", "something",
    "welcome", "thanks", "thank", "greetings", "hope", "well", "regarding", "fyi", "message",
    "email", "wanted", "reach", "reaching", "out", "touch", "connect", "circling", "back",
    "bump", "offer", "opportunity", "introduction", "intro", "new", "great", "exciting",
}
TIME_WORDS = re.compile(
    r"\b(today|tomorrow|tonight|yesterday|monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|week|weeks|month|months|hours?|days?|minutes?|deadline|ends|ending|expires?|expiring"
    r"|january|february|march|april|may|june|july|august|september|october|november|december)\b",
    re.IGNORECASE,
)
FILLER_RE = re.compile(
    r"\b((?:we|i) (?:just )?wanted to (?:let you know|tell you|share)(?: that)?|(?:we|i) wanted to"
    r"|let you know(?: that)?|(?:we are|we're|i am|i'm) (?:really |so )?(?:excited|thrilled|happy) "
    r"(?:to (?:announce|share)(?: that)?|about)|just|really|very|actually|basically|simply|in order)\b\s*",
    re.IGNORECASE,
)
QUESTION_NOUNS = {"question", "questions", "note", "update", "idea", "thought", "thoughts", "news"}
KEYBOARD_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
KEYBOARD_RUNS = tuple(r[i:i + 4] for r in KEYBOARD_ROWS for i in range(len(r) - 3))


class InputError(Exception):
    """Unusable input: reported as one line, exit 2."""


# --------------------------------------------------------------------------- helpers

def tidy(text: str, capitalize: bool = True) -> str:
    """Collapse spaces and stray punctuation left behind by a removal."""
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([,.:;!?])", r"\1", text)
    text = re.sub(r"([,:;])\1+", r"\1", text)
    text = re.sub(r"^[\s,.:;\-|]+|[\s,:;\-|]+$", "", text)
    if capitalize and text and text[0].islower():
        text = text[0].upper() + text[1:]
    return text


def words_of(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9'&.-]*", text)


def is_gibberish(token: str) -> bool:
    w = re.sub(r"[^a-z]", "", token.lower())
    if len(w) < 3 or token.upper() in ACRONYMS or (token.isupper() and len(token) <= 5):
        return False
    if not re.search(r"[aeiouy]", w):
        return True
    if w.startswith(KEYBOARD_RUNS):
        return True
    if re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", w) or re.search(r"(.)\1{3,}", w):
        return True
    return False


def placeholders(subject: str) -> list[str]:
    found = []
    for m in BRACKET_RE.finditer(subject):
        inner = m.group(1).strip().lower()
        if inner in PLACEHOLDER_WORDS or "name" in inner:
            found.append(m.group(0))
    return found


def finding(rule, severity, quote, threshold, fix, rewrite=None, source=HEURISTIC):
    return {"rule": rule, "severity": severity, "quote": quote, "threshold": threshold,
            "source": source, "fix": fix, "rewrite": rewrite}


# --------------------------------------------------------------------------- the check

def check_subject(subject: str, about: str | None = None, allow_send_time_tags: bool = False) -> dict:
    """Check one subject line. Returns findings plus one combined rewrite."""
    original = subject.strip()
    findings: list[dict] = []
    work = original  # rewrite built step by step from the user's own words

    # 1. merge tags / template placeholders
    brackets = placeholders(original)
    tags = [] if allow_send_time_tags else [m.group(0) for m in MERGE_TAG_RE.finditer(original)]
    if tags:
        for t in tags:
            work = work.replace(t, "")
        work = tidy(work)
        findings.append(finding(
            "unrendered-merge-tag", "hard", ", ".join(tags), "no merge-tag text may reach the inbox",
            "If this is the sent subject, the tag did not render. Give the tag a fallback in your ESP "
            "(e.g. {{ first_name | default: 'there' }}) or drop it"
            + (", as in the suggested subject." if (work and not brackets) else "."),
            None if brackets else (work or None), "rendering check"))
    if brackets:
        findings.append(finding(
            "unfilled-placeholder", "hard", ", ".join(brackets), "no template placeholder text may ship",
            "Replace " + ", ".join(brackets) + " with the real value (product name, number, date). "
            "No rewrite: only you know the value.", None, "rendering check"))

    # 2. fake reply/forward prefix
    if FAKE_PREFIX_RE.match(work):
        prefix = FAKE_PREFIX_RE.match(work).group(0).strip()
        work = tidy(FAKE_PREFIX_RE.sub("", work, count=1))
        findings.append(finding(
            "fake-reply-prefix", "hard", prefix, "no Re:/Fwd: on a message that is not a reply",
            "Drop the prefix. A subject that misrepresents the message can count as a deceptive subject line "
            "in US commercial email.", work, "CAN-SPAM Act, 15 U.S.C. 7704(a)(2), 2003"))

    tokens = [t for t in words_of(work) if re.search(r"[A-Za-z]", t)]
    if not tokens:
        if not findings:
            findings.append(finding(
                "unreadable", "hard", original, "at least one readable word",
                "Write what the email delivers in 4-7 words, e.g. 'Your <product> setup guide is inside'."))
        return _result(original, findings, work or None)

    # 3. unreadable
    junk = [t for t in tokens if is_gibberish(t)]
    if junk and len(junk) * 2 >= len(tokens):
        findings.append(finding(
            "unreadable", "hard", " ".join(junk), "half or more of the words must be readable",
            "No rewrite possible: these words carry no meaning. Write what the email delivers in 4-7 "
            "words, e.g. 'Your <product> setup guide is inside'.", None))
        return _result(original, findings, None)

    # 4. spam phrases (heuristic)
    lower = work.lower()
    hits = [p for p in SPAM_PHRASES if re.search(r"(?<![A-Za-z])" + re.escape(p) + r"(?![A-Za-z])", lower)]
    if FREE_RE.search(work) and not any("free" in h for h in hits):
        hits.append("free")
    if hits:
        for p in hits:
            work = re.sub(r"(?<![A-Za-z])" + re.escape(p) + r"(?![A-Za-z])", "", work, flags=re.IGNORECASE)
        work = tidy(work)
        findings.append(finding(
            "spam-phrase", "fix", ", ".join(hits), "none of the listed phrases",
            "Cut the phrase and say the concrete thing instead (what ends, when, what they get).",
            work or None))

    # 5. ALL CAPS
    caps = [t for t in words_of(work) if len(re.sub(r"[^A-Z]", "", t)) >= 3 and t.isupper()
            and t.upper() not in ACRONYMS and not re.fullmatch(r"Q[1-4]", t)]
    if caps:
        first = words_of(work)[0] if words_of(work) else ""
        for c in caps:
            work = re.sub(r"\b" + re.escape(c) + r"\b", c.capitalize() if c == first else c.lower(), work)
        findings.append(finding(
            "all-caps", "fix", ", ".join(caps), "no shouted words except known acronyms",
            "Use sentence case.", work))

    # 6. punctuation
    if re.search(r"[!?]{2,}|\.{3,}|…", work) or work.count("!") >= 2:
        quote = ", ".join(sorted(set(re.findall(r"[!?]{2,}|\.{3,}|…|!", work))))
        work = re.sub(r"\?[!?]+|[!?]+\?", "?", work)
        work = re.sub(r"!+|\.{3,}|…", "", work)
        work = tidy(work)
        findings.append(finding(
            "punctuation", "fix", quote, "no repeated ! ? or ellipsis; at most one !",
            "Drop the extra punctuation.", work))

    # 7. length
    if len(work) > DESKTOP_MAX:
        shorter = tidy(FILLER_RE.sub("", work))
        if len(shorter) > DESKTOP_MAX:
            cut = shorter[:DESKTOP_MAX + 1].rsplit(" ", 1)[0]
            shorter = tidy(cut, capitalize=False)
        findings.append(finding(
            "too-long", "fix", f"{len(work)} chars", f"<= {DESKTOP_MAX} chars; phones show about "
            f"{MOBILE_VISIBLE}", f"Front-load the point. Phones show only: \"{work[:MOBILE_VISIBLE]}\". "
            "Check the shortened version still says what you mean.", shorter))
        work = shorter

    # 8. generic
    content = [t.lower() for t in words_of(work) if t.lower().strip(".'") not in STOP]
    specific_words = [t for t in content if t.strip(".'") not in GENERIC]
    toks = words_of(work)
    has_digit = bool(re.search(r"\d", work))
    has_proper = any(t[0].isupper() and i > 0 and not words_of(work)[i - 1].endswith(":")
                     for i, t in enumerate(toks)) or any(t.upper() in ACRONYMS for t in toks)
    has_time = bool(TIME_WORDS.search(work))
    if not (has_digit or has_proper or has_time or len(specific_words) >= 2):
        core = tidy(re.sub(r"[.!?]+$", "", work)) or original
        detail = about.strip() if about else "<the one thing this email covers>"
        last = (words_of(core)[-1].lower() if words_of(core) else "")
        if last in QUESTION_NOUNS:
            rewrite = f"{core} about {detail}"
        elif not specific_words:
            rewrite = tidy(detail)
        else:
            rewrite = f"{core}: {detail}"
        if about and len(rewrite) > DESKTOP_MAX:
            rewrite = tidy(about)
        findings.append(finding(
            "generic", "fix", work or original,
            "one specific element: a number, a name, a date or two content words",
            "Name the one thing this email is about"
            + ("." if about else " (pass --about \"...\" to fill it in)."), rewrite))
        work = rewrite

    if placeholders(work):
        work = None  # only the user can fill the placeholder
    return _result(original, findings, work if findings else None)


def _result(subject: str, findings: list[dict], rewrite: str | None) -> dict:
    return {
        "subject": subject,
        "chars": len(subject),
        "words": len(subject.split()),
        "mobile_preview": subject[:MOBILE_VISIBLE] + ("..." if len(subject) > MOBILE_VISIBLE else ""),
        "status": "fix" if findings else "pass",
        "findings": findings,
        "suggested_subject": rewrite,
    }


# --------------------------------------------------------------------------- I/O

def load_subjects(args) -> tuple[list[str], str]:
    if args.file:
        p = Path(args.file)
        try:
            raw = p.read_text(encoding="utf-8")
        except FileNotFoundError:
            raise InputError(f"file not found: {args.file}")
        except (OSError, UnicodeDecodeError) as e:
            raise InputError(f"cannot read {args.file}: {e.__class__.__name__}")
        stripped = raw.strip()
        if stripped[:1] in "{[":
            try:
                json.loads(stripped)
                raise InputError(f"{args.file} is JSON; expected plain text with one subject per line")
            except json.JSONDecodeError:
                pass
        subjects = [l.strip() for l in raw.splitlines() if l.strip() and not l.lstrip().startswith("#")]
        if not subjects:
            raise InputError(f"{args.file} has no subject lines (one per line, # for comments)")
        too_long = [s for s in subjects if len(s) > 200]
        if too_long:
            raise InputError(f"{args.file} line of {len(too_long[0])} chars is not a subject line")
        return subjects, args.file
    if args.subject is not None:
        if not args.subject.strip():
            raise InputError("subject is empty")
        return [args.subject], "argument"
    raise InputError("give a subject line or --file FILE (see --help)")


def render_text(results: list[dict], source: str) -> str:
    flagged = [r for r in results if r["findings"]]
    n = sum(len(r["findings"]) for r in results)
    out = ["PASS" if not n else f"FIX {n} issue{'s' if n != 1 else ''} in {len(flagged)} of {len(results)} subject{'s' if len(results) != 1 else ''}"]
    out.append(f"Read {len(results)} subject line(s) from {source}. No score: findings only.")
    for i, r in enumerate(results, 1):
        out.append("")
        out.append(f"{i}. \"{r['subject']}\" ({r['chars']} chars, {r['words']} words)")
        if not r["findings"]:
            out.append("   OK. No findings.")
            continue
        for f in r["findings"]:
            out.append(f"   [{f['severity']}] {f['rule']}: \"{f['quote']}\" (rule: {f['threshold']}; {f['source']})")
            out.append(f"      Fix: {f['fix']}")
        if r["suggested_subject"]:
            out.append(f"   Suggested subject: \"{r['suggested_subject']}\"")
    if n:
        out.append("")
        out.append("Next actions:")
        ranked = sorted(flagged, key=lambda r: (-sum(f["severity"] == "hard" for f in r["findings"]), -len(r["findings"])))
        for r in ranked[:3]:
            new = r["suggested_subject"] or "write a new subject (see fix)"
            out.append(f"  - Replace \"{r['subject']}\" with \"{new}\"")
    return "\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check lifecycle email subject lines and rewrite them from your own words.")
    parser.add_argument("subject", nargs="?", help="subject line to check")
    parser.add_argument("--file", "-f", help="text file, one subject per line (# comments allowed)")
    parser.add_argument("--about", help="what the email is about, used to fix generic subjects")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format

    try:
        subjects, source = load_subjects(args)
    except InputError as e:
        if fmt == "json":
            print(json.dumps({"verdict": "BLOCKED", "error": str(e)}))
        else:
            print(f"BLOCKED: {e}")
        return 2

    results = [check_subject(s, about=args.about) for s in subjects]
    n = sum(len(r["findings"]) for r in results)
    if fmt == "json":
        print(json.dumps({
            "verdict": "PASS" if not n else "FIX",
            "read": {"source": source, "subjects": len(results)},
            "issues": n,
            "results": results,
        }, indent=2))
    else:
        print(render_text(results, source))
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
