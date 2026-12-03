#!/usr/bin/env python3
"""
subject_line_scorer.py - check cold email subject lines and rewrite the ones that fail.

Judges what actually decides whether a cold subject gets opened or filtered:
  merge-tag     an unrendered personalisation token ({{first_name}}, [Company], *|FNAME|*)  HARD
  nonsense      words that are not words (keyboard runs, no vowels, placeholder text)       HARD
  fake-reply    "Re:" / "Fwd:" on a first touch (deceptive subject, CAN-SPAM)               HARD
  generic       nothing in the subject ties it to this prospect (name, company, number, trigger)
  mobile-length longer than 40 characters (mobile inbox previews cut around there; heuristic)
  spam-words    phrases from a heuristic spam-trigger list
  all-caps      shouting words that are not acronyms
  punctuation   "!", "??", "...", emoji, "$" amounts, "% off"

There is no 0-100 score: every finding quotes the subject, names the rule and threshold, and gives a
rewritten subject built from the user's own words. Pass --first-name / --company / --context so the
rewrite can use real prospect facts instead of a slot.

Usage:
    python3 subject_line_scorer.py "quick question"
    python3 subject_line_scorer.py "{{first_name}}, quick question" --first-name Sarah
    python3 subject_line_scorer.py --file subjects.txt --company "Acme Corp" --format json
    python3 subject_line_scorer.py --file subjects.txt --context-file prospect_notes.txt

Exit codes: 0 every subject is clean, 1 findings, 2 unusable input (no subject, unreadable file).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

MOBILE_MAX_CHARS = 40  # heuristic: mobile inbox list views show roughly 30-40 subject characters

# Heuristic list. Mailbox providers do not publish trigger words; content weighs far less than
# authentication and complaint rate. These phrases read as promotional to people and filters alike.
SPAM_PHRASES = [
    "act now", "limited time", "click here", "buy now", "order now", "risk-free", "risk free",
    "no obligation", "once in a lifetime", "exclusive deal", "congratulations", "you have been selected",
    "100%", "free", "guarantee", "guaranteed", "urgent", "winner", "cash", "bonus", "miracle",
    "amazing", "incredible", "lowest price", "best price", "discount", "cheap", "bargain",
    "earn money", "double your", "increase your revenue", "boost your sales",
]

# Subjects made only of these words could be sent to anyone (heuristic).
GENERIC_WORDS = set("""
a an the and or of to for in on at with about re fw fwd your you yours my our we us i me it this that
quick question questions q hi hello hey there following follow up checking check in touching base
circling back reaching out reach introduction intro meeting meet request chat call talk connect
connecting partnership opportunity opportunities collaboration idea ideas thought thoughts proposal
update important help can could would should we're let's lets time minute minutes min mins short brief
business company team growth grow revenue sales results value solution solutions service services
offer new important just one thing another last note closing loop
""".split())

ACRONYMS = {
    "CEO", "CTO", "CFO", "CMO", "CRO", "COO", "CIO", "CISO", "VP", "SVP", "EVP", "API", "SAAS", "B2B",
    "B2C", "AI", "ML", "ROI", "KPI", "KPIS", "CRM", "ERP", "SDK", "PM", "SDR", "SDRS", "BDR", "BDRS",
    "GTM", "SEO", "SEM", "PPC", "CPC", "CPM", "CPA", "CAC", "LTV", "NPS", "MRR", "ARR", "HR", "PR", "QBR",
    "RFP", "SSO", "MFA", "SOC", "ISO", "GDPR", "HIPAA", "AWS", "GCP", "SQL", "UX", "UI", "IT", "OKR", "OKRS",
    "LLM", "LLMS", "EU", "US", "UK", "USA", "NYC", "SF", "LA", "Q1", "Q2", "Q3", "Q4", "H1", "H2", "FY",
}
LOWER_ACRONYMS = {a.lower() for a in ACRONYMS} | {"html", "css", "pdf", "crm", "hmm", "thx"}

PLACEHOLDER_WORDS = {"lorem", "ipsum", "dolor", "asdf", "foo", "bar", "baz", "xxx", "xxxx", "tbd",
                     "todo", "placeholder", "test", "testing", "subject", "sample", "dummy"}
KEYBOARD_ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
KEYBOARD_RUNS = {row[i:i + 4] for row in KEYBOARD_ROWS for i in range(len(row) - 3)} - {"erty"}
KEYBOARD_RUNS |= {r[::-1] for r in KEYBOARD_RUNS}

MERGE_TAG_RE = re.compile(
    r"\{\{[^{}]*\}\}|\{[A-Za-z_][\w .-]*\}|\[\s*(?:first[ _-]?name|last[ _-]?name|name|company|"
    r"company[ _-]?name|title|role|city|industry|prospect|first|account)\s*\]|\*\|[A-Z0-9_]+\|\*|"
    r"%[A-Z_]{3,}%|<<\s*[\w ]+\s*>>|#\{[^}]*\}",
    re.IGNORECASE,
)
FAKE_REPLY_RE = re.compile(r"^\s*(re|fw|fwd)\s*:\s*", re.IGNORECASE)
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐⬆↔-⇿]")
WORD_RE = re.compile(r"[A-Za-z][A-Za-z'’-]*")

NAME_TAGS = re.compile(r"first|fname|name", re.IGNORECASE)
COMPANY_TAGS = re.compile(r"company|account|org", re.IGNORECASE)

SENTENCE_STARTERS = set("""
the this that these those they she he it its we i our their his her there here after before since when
while recently last next also yesterday today congrats congratulations saw noticed read loved great nice
as if but so because although though once
""".split())

FILLER = {"just", "really", "very", "quick", "the", "a", "an", "that", "about", "some", "little"}
SOURCES = {
    "merge-tag": "rule: an unrendered token shows the recipient it is a mail merge",
    "nonsense": "rule: every word must be a readable word",
    "fake-reply": "CAN-SPAM Act 2003, 15 U.S.C. 7704(a)(2): no deceptive subject lines",
    "generic": "heuristic: needs one prospect-specific element (name, company, number, trigger)",
    "mobile-length": f"heuristic: mobile inbox previews show roughly 30-{MOBILE_MAX_CHARS} characters",
    "spam-words": "heuristic: promotional phrases; providers do not publish trigger lists",
    "all-caps": "heuristic: shouting words read as promotional",
    "punctuation": "heuristic: '!', '??', '...', emoji and price tokens read as promotional",
}
HARD = {"merge-tag", "nonsense", "fake-reply"}


# --------------------------------------------------------------------------- context

class Context:
    """Prospect facts the user supplied; used to judge specificity and to build rewrites."""

    def __init__(self, first_name: str | None = None, company: str | None = None, text: str = ""):
        self.first_name = (first_name or "").strip() or None
        self.company = (company or "").strip() or None
        self.text = text or ""
        self.terms = self._terms()

    def _terms(self) -> list[str]:
        terms = [t for t in (self.company, self.first_name) if t]
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", self.text):
            words = sentence.split()
            run: list[str] = []
            for i, raw in enumerate(words):
                w = raw.strip(".,;:!?()\"'")
                is_cap = bool(w) and w[0].isupper() and w.lower() not in GENERIC_WORDS \
                    and (i > 0 or w.lower() not in SENTENCE_STARTERS)
                if is_cap or (run and w[:1].isdigit()):
                    run.append(w)
                else:
                    if run:
                        terms.append(" ".join(run))
                    run = []
            if run:
                terms.append(" ".join(run))
        for m in re.finditer(r"\b\d[\d,.%]*\s+[A-Za-z]+", self.text):
            terms.append(m.group(0))
        seen, out = set(), []
        for t in terms:
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        return out

    def best_term(self) -> str | None:
        return self.terms[0] if self.terms else None

    def as_dict(self) -> dict:
        return {"first_name": self.first_name, "company": self.company,
                "context_terms": self.terms[:5]}


# --------------------------------------------------------------------------- word tests

def gibberish_reason(word: str) -> str | None:
    """Why a lowercase word is not a word, or None."""
    w = word.lower().strip("'’-")
    if not w or any(ch.isdigit() for ch in w):
        return None
    if w in PLACEHOLDER_WORDS:
        return "placeholder text"
    if word.isupper() or word[:1].isupper():
        return None  # acronyms and proper nouns are judged elsewhere
    if w in LOWER_ACRONYMS:
        return None
    if any(run in w for run in KEYBOARD_RUNS):
        return "keyboard run"
    if len(w) >= 3 and not re.search(r"[aeiouy]", w):
        return "no vowels"
    if re.search(r"q(?!u)", w):
        return "letter pattern not found in English"
    if re.search(r"[^aeiouy]{6,}", w):
        return "letter pattern not found in English"
    return None


def specific_tokens(subject: str, ctx: Context) -> list[str]:
    """Elements that tie the subject to one prospect."""
    found: list[str] = []
    low = subject.lower()
    for fact in (ctx.first_name, ctx.company):
        if fact and fact.lower() in low:
            found.append(fact)
    if re.search(r"\d", MERGE_TAG_RE.sub("", subject)):
        found.extend(re.findall(r"\S*\d\S*", MERGE_TAG_RE.sub("", subject)))
    ctx_words = {w.lower() for t in ctx.terms for w in t.split() if len(w) >= 4}
    if ctx.text:
        ctx_words |= {w.lower() for w in WORD_RE.findall(ctx.text)
                      if len(w) >= 5 and w.lower() not in GENERIC_WORDS}
    words = WORD_RE.findall(MERGE_TAG_RE.sub("", subject))
    spam_words = {w for p in SPAM_PHRASES
                  if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", subject, re.IGNORECASE)
                  for w in p.split()}
    capitalised = [w for w in words if w[:1].isupper()]
    title_case = len(words) >= 3 and len(capitalised) / len(words) >= 0.6
    for i, w in enumerate(words):
        if w.lower() in spam_words or (title_case and w.lower() not in ctx_words):
            continue
        lw = w.lower().strip("'’")
        if lw in ctx_words:
            found.append(w)
        elif w[:1].isupper() and lw not in GENERIC_WORDS and not gibberish_reason(w.lower()) \
                and lw not in PLACEHOLDER_WORDS and not (w.isupper() and w.upper() not in ACRONYMS):
            # a capitalised first word only counts if the rest is not just sentence case of generic words
            if i > 0 or len(words) == 1 or lw not in GENERIC_WORDS:
                found.append(w)
    return list(dict.fromkeys(found))


# --------------------------------------------------------------------------- rewrite

def _tidy(s: str) -> str:
    s = re.sub(r"\s+([,.:;?!])", r"\1", s)
    s = re.sub(r"([,:;])\s*([,:;])+", r"\1", s)
    s = re.sub(r"\s{2,}", " ", s).strip()
    s = re.sub(r"^[\s,.:;+&-]+|[\s,:;+&-]+$", "", s)
    s = re.sub(r"\b(a)\s+([aeiou])", r"an \2", s, flags=re.IGNORECASE)
    return s.strip()


def _render_tag(tag: str, ctx: Context) -> str:
    inner = tag.lower()
    if COMPANY_TAGS.search(inner) and ctx.company:
        return ctx.company
    if NAME_TAGS.search(inner) and ctx.first_name:
        return ctx.first_name
    return ""


def apply_fix(subject: str, rule: str, ctx: Context) -> str:
    s = subject
    if rule == "fake-reply":
        s = FAKE_REPLY_RE.sub("", s)
    elif rule == "merge-tag":
        s = MERGE_TAG_RE.sub(lambda m: _render_tag(m.group(0), ctx), s)
    elif rule == "spam-words":
        for phrase in sorted(SPAM_PHRASES, key=len, reverse=True):
            s = re.sub(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", "", s, flags=re.IGNORECASE)
    elif rule == "all-caps":
        keep = {ctx.first_name, ctx.company}

        def lower(m: re.Match) -> str:
            w = m.group(0)
            return w if w.upper() in ACRONYMS or w in keep else w.lower()
        s = re.sub(r"\b[A-Z][A-Z'’]{2,}\b", lower, s)
        if s.isupper():
            s = s.lower()
    elif rule == "punctuation":
        s = EMOJI_RE.sub("", s)
        s = re.sub(r"!+", "", s)
        s = re.sub(r"\?{2,}|\?!|!\?", "?", s)
        s = re.sub(r"\.{3,}|…", "", s)
        s = re.sub(r"\$\s?\d[\d,.]*[kKmM]?", "", s)
        s = re.sub(r"\d+\s*%\s*(off|discount|savings)", "", s, flags=re.IGNORECASE)
    elif rule == "nonsense":
        words = s.split()
        s = " ".join(w for w in words if not gibberish_reason(re.sub(r"[^\w'’-]", "", w) or "x"))
    elif rule == "generic":
        term = ctx.company or ctx.best_term() or ctx.first_name
        if term and term.lower() not in s.lower():
            s = f"{term}: {s}" if s else term
    elif rule == "mobile-length":
        words = s.split()
        protected = {t.lower() for t in specific_tokens(s, ctx)}
        while len(" ".join(words)) > MOBILE_MAX_CHARS:
            idx = next((i for i, w in enumerate(words) if w.lower().strip(",.:") in FILLER), None)
            if idx is None:
                idx = next((i for i in range(len(words) - 1, -1, -1)
                            if words[i].lower().strip(",.:?") not in protected), len(words) - 1)
            words.pop(idx)
            if not words:
                break
        s = " ".join(words)
    return _tidy(s)


# --------------------------------------------------------------------------- check

def check_subject(subject: str, ctx: Context | None = None) -> dict:
    """Return findings for one subject. Each finding has rule, severity, quote, threshold, fix."""
    ctx = ctx or Context()
    subject = subject.strip()
    words = subject.split()
    findings: list[dict] = []

    def add(rule: str, quote: str, detail: str) -> None:
        findings.append({"rule": rule, "severity": "hard" if rule in HARD else "fix",
                         "quote": quote, "detail": detail, "source": SOURCES[rule]})

    if FAKE_REPLY_RE.match(subject):
        add("fake-reply", FAKE_REPLY_RE.match(subject).group(0).strip(),
            "first-touch subject pretends to be a reply or forward")

    tags = MERGE_TAG_RE.findall(subject)
    if tags:
        add("merge-tag", ", ".join(tags), "unrendered personalisation token would reach the inbox as-is")

    bad = []
    for w in WORD_RE.findall(MERGE_TAG_RE.sub(" ", subject)):
        reason = gibberish_reason(w)
        if reason:
            bad.append(f"{w} ({reason})")
    if bad:
        add("nonsense", ", ".join(bad), "not readable words")

    spam = [p for p in SPAM_PHRASES
            if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", subject, re.IGNORECASE)]
    spam = [p for p in spam if not any(p != q and p in q for q in spam)]
    if spam:
        add("spam-words", ", ".join(spam), "promotional phrases in a 1:1 cold subject")

    caps = [w for w in re.findall(r"\b[A-Z][A-Z'’]{2,}\b", subject) if w.upper() not in ACRONYMS]
    letters = re.sub(r"[^A-Za-z]", "", MERGE_TAG_RE.sub("", subject))
    if caps or (len(letters) >= 4 and letters.isupper()):
        add("all-caps", ", ".join(caps) or subject, "words in capitals that are not acronyms")

    punct = []
    if "!" in subject:
        punct.append("!")
    if re.search(r"\?{2,}|\?!|!\?", subject):
        punct.append("??")
    if re.search(r"\.{3,}|…", subject):
        punct.append("...")
    if EMOJI_RE.search(subject):
        punct.append("emoji")
    if re.search(r"\$\s?\d", subject):
        punct.append("$ amount")
    if re.search(r"\d+\s*%\s*(off|discount|savings)", subject, re.IGNORECASE):
        punct.append("% off")
    if punct:
        add("punctuation", ", ".join(punct), "promotional punctuation")

    if len(subject) > MOBILE_MAX_CHARS:
        add("mobile-length", subject, f"{len(subject)} characters, limit {MOBILE_MAX_CHARS}")

    specific = specific_tokens(subject, ctx)
    if not specific and not tags:
        detail = "no name, company, number or trigger; could go to anyone"
        if len(words) >= 3 and sum(w[:1].isupper() for w in words) / len(words) >= 0.6:
            detail += " (Title Case hides which words are names)"
        add("generic", subject, detail)

    # Fixes are applied cumulatively in this order, so each finding's rewrite builds on the previous one.
    order = ["fake-reply", "merge-tag", "nonsense", "spam-words", "all-caps", "punctuation", "generic",
             "mobile-length"]
    findings.sort(key=lambda f: order.index(f["rule"]))
    suggested = subject
    for f in findings:
        rewrite = apply_fix(suggested, f["rule"], ctx)
        f["fix"] = rewrite if rewrite and rewrite != suggested else None
        f["fix_note"] = _fix_note(f["rule"], ctx, f["fix"])
        if f["fix"] is None and suggested and suggested != subject and f["rule"] not in _shallow_rules(suggested, ctx):
            f["fix_note"] = f"Resolved by the rewrites above: \"{suggested}\"."
        suggested = rewrite
    if findings and suggested and not specific_tokens(suggested, ctx) and "generic" not in {f["rule"] for f in findings}:
        suggested = apply_fix(suggested, "generic", ctx)
    if findings and len(suggested) > MOBILE_MAX_CHARS:
        suggested = apply_fix(suggested, "mobile-length", ctx)
    residual = []
    if findings:
        if suggested:
            recheck = _shallow_rules(suggested, ctx)
            residual = sorted(recheck)
        else:
            residual = ["empty"]

    return {
        "subject": subject,
        "chars": len(subject),
        "words": len(words),
        "specific_elements": specific,
        "status": "PASS" if not findings else "FIX",
        "findings": findings,
        "suggested": suggested if findings else None,
        "suggested_still_needs": residual,
    }


def _shallow_rules(subject: str, ctx: Context) -> set[str]:
    """Rules still triggered by a rewrite (no recursion into rewriting)."""
    rules = set()
    if MERGE_TAG_RE.search(subject):
        rules.add("merge-tag")
    if any(gibberish_reason(w) for w in WORD_RE.findall(subject)):
        rules.add("nonsense")
    if not specific_tokens(subject, ctx):
        rules.add("generic")
    if len(subject) > MOBILE_MAX_CHARS:
        rules.add("mobile-length")
    return rules


def _fix_note(rule: str, ctx: Context, rewrite: str | None) -> str:
    if rule == "merge-tag" and not (ctx.first_name or ctx.company):
        return "Render the token in your sending tool or delete it; pass --first-name/--company to fill it here."
    if rule == "generic" and not (ctx.company or ctx.terms or ctx.first_name):
        return ("Add one fact about this prospect (company, trigger, number). "
                "Pass --company or --context so the rewrite can use it.")
    if rule == "nonsense":
        return "Delete the non-words and write about the prospect's situation."
    if rewrite is None:
        return "Rewrite by hand; nothing in your text can be reused automatically."
    return ""


# --------------------------------------------------------------------------- output

def build_report(subjects: list[str], ctx: Context, source: str) -> dict:
    results = [check_subject(s, ctx) for s in subjects]
    n_find = sum(len(r["findings"]) for r in results)
    n_hard = sum(1 for r in results for f in r["findings"] if f["severity"] == "hard")
    failing = sum(1 for r in results if r["findings"])
    verdict = (f"PASS: {len(results)} subject(s), no findings" if not n_find else
               f"FIX {n_find} issue(s) in {failing} of {len(results)} subject(s) ({n_hard} hard)")
    actions = []
    ranked = sorted(((f, r) for r in results for f in r["findings"]),
                    key=lambda fr: (fr[0]["severity"] != "hard",
                                    ["merge-tag", "nonsense", "fake-reply", "generic", "spam-words",
                                     "all-caps", "punctuation", "mobile-length"].index(fr[0]["rule"])))
    seen = set()
    for f, r in ranked:
        if r["subject"] in seen:
            continue
        seen.add(r["subject"])
        rules = ", ".join(x["rule"] for x in r["findings"])
        if r["suggested"] and not r["suggested_still_needs"]:
            actions.append(f"[{rules}] change \"{r['subject']}\" to \"{r['suggested']}\"")
        elif r["suggested"]:
            need = r["suggested_still_needs"]
            todo = "add a prospect fact (--company or --context)" if "generic" in need else "finish by hand"
            actions.append(f"[{rules}] start from \"{r['suggested']}\" and {todo} "
                           f"(still needs: {', '.join(need)})")
        else:
            actions.append(f"[{rules}] replace \"{r['subject']}\" with a subject about the prospect's situation")
        if len(actions) == 3:
            break
    return {
        "tool": "subject_line_scorer",
        "verdict": verdict,
        "read": {"subjects": len(results), "source": source, "context": ctx.as_dict()},
        "results": results,
        "next_actions": actions,
    }


def format_text(report: dict) -> str:
    out = [report["verdict"]]
    rd = report["read"]
    c = rd["context"]
    facts = ", ".join(f"{k}={v}" for k, v in (("first name", c["first_name"]), ("company", c["company"])) if v)
    if c["context_terms"]:
        facts = ", ".join(x for x in (facts, "context terms=" + "; ".join(c["context_terms"])) if x)
    out.append(f"Read {rd['subjects']} subject(s) from {rd['source']}."
               + (f" Prospect facts: {facts}." if facts else " No prospect facts given (--first-name, --company, --context)."))
    for i, r in enumerate(report["results"], 1):
        out.append("")
        out.append(f"{i}. \"{r['subject']}\"  ({r['chars']} chars, {r['words']} words)  {r['status']}")
        for f in r["findings"]:
            out.append(f"   [{f['severity']}] {f['rule']}: \"{f['quote']}\" - {f['detail']}")
            out.append(f"          {f['source']}")
            if f["fix"]:
                out.append(f"          Rewrite: \"{f['fix']}\"")
            if f["fix_note"]:
                out.append(f"          {f['fix_note']}")
        if r["suggested"] is not None:
            line = (f"   Suggested subject: \"{r['suggested']}\"" if r["suggested"]
                    else "   Suggested subject: none (no reusable words; write one about the prospect)")
            if r["suggested"] and r["suggested_still_needs"]:
                line += f"  (still needs: {', '.join(r['suggested_still_needs'])})"
            out.append(line)
    if report["next_actions"]:
        out.append("")
        out.append("Next actions:")
        out.extend(f"  {i}. {a}" for i, a in enumerate(report["next_actions"], 1))
    return "\n".join(out)


def load_context(args: argparse.Namespace) -> Context:
    text = args.context or ""
    if args.context_file:
        text += "\n" + Path(args.context_file).read_text(encoding="utf-8")
    return Context(args.first_name, args.company, text)


def main() -> int:
    p = argparse.ArgumentParser(
        description="Check cold email subject lines (merge tags, nonsense, specificity, mobile length, "
                    "spam phrases, caps, punctuation) and rewrite the ones that fail.")
    p.add_argument("subject", nargs="*", help="Subject line(s) to check")
    p.add_argument("--file", "-f", "--input", dest="file", help="Text file with one subject per line ('-' for stdin)")
    p.add_argument("--first-name", help="Prospect first name, used to render tags and judge personalisation")
    p.add_argument("--company", help="Prospect company, used to render tags and build rewrites")
    p.add_argument("--context", help="Prospect notes (trigger, news, role) as text")
    p.add_argument("--context-file", help="File with prospect notes")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format

    try:
        if args.file:
            raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
            subjects = [ln.strip() for ln in raw.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
            source = "stdin" if args.file == "-" else args.file
        else:
            subjects = [s.strip() for s in args.subject if s.strip()]
            source = "arguments"
        ctx = load_context(args)
    except (OSError, UnicodeDecodeError) as exc:
        print(f"BLOCKED: cannot read input: {exc}", file=sys.stderr)
        return 2
    if not subjects:
        print("BLOCKED: no subject lines given (pass one as an argument or --file with one per line)", file=sys.stderr)
        return 2

    report = build_report(subjects, ctx, source)
    print(json.dumps(report, indent=2) if fmt == "json" else format_text(report))
    return 1 if any(r["findings"] for r in report["results"]) else 0


if __name__ == "__main__":
    sys.exit(main())
