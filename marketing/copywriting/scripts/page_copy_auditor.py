#!/usr/bin/env python3
"""
Page Copy Auditor

Reads a page (HTML, markdown or plain text) and reports copy problems the
visitor would notice: no headline, vague CTA labels, buzzword lines,
company-first copy and run-on sentences. Each finding quotes the line and
gives a rewrite built from the page's own words. Risk reversal and social
proof are read from the actual text (variants and any casing) and reported as
present or missing; a missing proof line never sets the exit code, because the
fix is the user's real proof or nothing.

Usage:
    python3 page_copy_auditor.py page.html
    python3 page_copy_auditor.py page.md --product "invoice matching" --format json

Exit codes: 0 no findings, 1 findings to fix, 2 unusable input.
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import copy_rules as R  # noqa: E402

LONG_SENTENCE = 30  # words; internal heuristic for web copy


def audit(raw: str, product: str = "", offer: str = "") -> dict:
    page = R.parse_page(raw)
    blocks, ctas = page["blocks"], page["ctas"]
    ctx = R.page_context(blocks, product, offer, R.brand_from_title(page["title"]))
    body_text = " ".join(t for _, t, _ in blocks)
    all_sents = [(s, line) for _, t, line in blocks for s in R.sentences(t)]
    findings, present, missing = [], [], []

    def add(rule, line, quote, problem, fix, severity="high"):
        findings.append({"rule": rule, "severity": severity, "line": line, "quote": quote,
                         "problem": problem, "fix": fix})

    # 1. Headline
    h1s = [(t, line) for tag, t, line in blocks if tag == "h1"]
    if not h1s:
        first = blocks[0] if blocks else ("", "", 0)
        lead = ctx["outcome"] or ctx["product"] or "[What the visitor gets]"
        tail = f" {ctx['metric']}" if ctx["metric"] else " [in N minutes / without the pain you remove]"
        add("headline-missing", first[2], first[1][:120],
            "no H1 headline: the first thing a visitor reads is not marked as the headline",
            f"<h1>{lead}{tail}</h1>")
    for t, line in h1s[1:]:
        add("headline-duplicate", line, t, "a second H1 competes with the headline", f"Demote to a subheading: '{t}'",
            "medium")

    # 2. CTAs
    if not ctas:
        add("cta-missing", 0, "(no button or call-to-action link found)",
            "the page never asks the visitor to do anything",
            f"Add a button under the headline: '{R.rewrite_cta('get started', ctx)}'")
    seen = set()
    for text, line, kind in ctas:
        key = R.norm(text)
        if key in seen:
            continue
        seen.add(key)
        reasons = R.judge_cta(text)
        if reasons and (kind != "link" or key in R.VAGUE_CTAS):
            add("cta-vague", line, text, "; ".join(reasons), f"'{R.rewrite_cta(text, ctx)}'")

    # 3-5. Per sentence: buzzwords, company-first openings, run-ons -> one finding, one rewrite
    buzz_re = re.compile(r"\b(" + "|".join(re.escape(b) for b in sorted(R.BUZZWORDS, key=len, reverse=True)) + r")\b",
                         re.I)
    we = sum(len(re.findall(r"\b(we|our|us|we're|we've|ours)\b", s, re.I)) for s, _ in all_sents)
    you = sum(len(re.findall(r"\b(you|your|you're|you'll|yours|yourself)\b", s, re.I)) for s, _ in all_sents)
    company_first = we >= 3 and we > you
    for s, line in all_sents:
        rules, why = [], []
        hits = sorted({m.group(1).lower() for m in buzz_re.finditer(s)})
        if hits:
            rules.append("buzzwords")
            why.append(f"says nothing concrete: {', '.join(hits)}")
        if company_first and re.match(r"^(at \w+,?\s*)?(we|our)\b", s, re.I):
            rules.append("company-first")
            why.append(f"leads with the company; the page says we/our {we}x and you/your {you}x")
        n = len(R.words(s))
        if n > LONG_SENTENCE:
            rules.append("sentence-long")
            why.append(f"{n} words (over {LONG_SENTENCE}, internal heuristic)")
        if not rules:
            continue
        rew = R.shorten(R.rewrite_line(s, ctx), 20 if "sentence-long" in rules else LONG_SENTENCE)
        if len(R.words(rew)) < 3:
            fix = ("Cut this line, or replace it with one fact only you can state: "
                   "[customers served / years in business / a measured result]")
        elif R.norm(rew) == R.norm(s):
            fix = "Split it into two sentences after the main claim" if rules == ["sentence-long"] else \
                "Rewrite from the reader's side: start with what they get"
        else:
            fix = f"'{rew}'"
        sev = "medium" if ("buzzwords" in rules or "company-first" in rules) else "low"
        add("+".join(rules), line, s, "; ".join(why), fix, sev)
    if company_first and not any("company-first" in f["rule"] for f in findings):
        add("company-first", 0, f"we/our x{we}, you/your x{you}",
            "the copy talks about the company more than the reader",
            "Rewrite the hero and feature lines to start with what the reader gets", "medium")

    # 6. Risk reversal and proof: read, never invented
    n_body = R.norm(body_text + " " + " ".join(t for t, _, _ in ctas))
    for pat, label in R.RISK_REVERSAL:
        m = pat.search(n_body)
        if m:
            quote = next((s for s, _ in all_sents if pat.search(R.norm(s))), m.group(0))
            present.append({"check": "risk reversal", "kind": label, "quote": quote})
    for pat, label in R.SOCIAL_PROOF:
        src = body_text if label == "attributed quote" else n_body
        m = pat.search(src)
        if m:
            quote = next((s for s, _ in all_sents if pat.search(s if label == "attributed quote" else R.norm(s))),
                         m.group(0))
            present.append({"check": "social proof", "kind": label, "quote": quote})
    if ctx["metric"]:
        present.append({"check": "specific number", "kind": "metric", "quote": ctx["metric"]})
    if not any(p["check"] == "risk reversal" for p in present):
        signup = next((t for t, _, _ in ctas if re.search(r"start|try|sign|buy|book|get|join|trial", t, re.I)), "")
        missing.append({"check": "risk reversal",
                        "fix": f"Under '{signup or 'your main button'}', add the terms that are true for you, "
                               "e.g. 'No credit card required. Cancel anytime.' Leave it out if it is not true."})
    if not any(p["check"] == "social proof" for p in present):
        missing.append({"check": "social proof",
                        "fix": f"Add one attributed customer line about {ctx['product'] or 'your product'}: "
                               "'\"[result with a number]\" — [Name], [Role], [Company]'. Use a real customer or nothing."})

    order = {"high": 0, "medium": 1, "low": 2}
    findings.sort(key=lambda f: (order[f["severity"]], f["line"]))
    rewrites = [{"before": f["quote"], "after": f["fix"].strip("'")} for f in findings
                if f["fix"].startswith("'")]
    return {
        "read": {"format": page["format"], "words": len(R.words(body_text)), "sentences": len(all_sents),
                 "headlines": len(h1s), "ctas": [t for t, _, _ in ctas], "we_our": we, "you_your": you,
                 "product_phrase": ctx["product"], "offer": ctx["offer"]},
        "findings": findings,
        "present": present,
        "missing": missing,
        "rewrites": rewrites,
        "next_actions": _next(findings),
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
    }


def _next(findings):
    out, done = [], set()
    labels = {"headline-missing": "Add an outcome headline as the H1",
              "cta-missing": "Add one specific call-to-action button under the headline",
              "cta-vague": "Replace the vague button labels with the rewrites below",
              "company-first": "Rewrite the we/our lines from the reader's side",
              "buzzwords": "Swap the buzzword lines for the rewrites below",
              "headline-duplicate": "Keep one H1 and demote the rest",
              "sentence-long": "Split the run-on sentences"}
    for f in findings:
        rule = f["rule"].split("+")[0]
        if rule not in done:
            done.add(rule)
            out.append(labels[rule])
        if len(out) == 3:
            break
    return out


def format_text(r: dict, path: str) -> str:
    rd = r["read"]
    L = [r["verdict"], f"Read {path}: {rd['words']} words, {rd['sentences']} sentences, {rd['headlines']} H1, "
         f"{len(rd['ctas'])} CTA(s); product phrase: '{rd['product_phrase'] or 'none found'}'"
         f"{', offer: ' + rd['offer'] if rd['offer'] else ''}", ""]
    if r["findings"]:
        L.append("Findings")
        for i, f in enumerate(r["findings"], 1):
            where = f"line {f['line']}" if f["line"] else "page"
            L.append(f"{i}. [{f['severity']}] {f['rule']} ({where})")
            L.append(f"   Quote: \"{f['quote']}\"")
            L.append(f"   Why:   {f['problem']}")
            L.append(f"   Fix:   {f['fix']}")
        L.append("")
    if r["present"]:
        L.append("Already on the page (no action)")
        for p in r["present"]:
            L.append(f"  + {p['check']} ({p['kind']}): \"{p['quote']}\"")
        L.append("")
    if r["missing"]:
        L.append("Missing (does not set the exit code)")
        for m in r["missing"]:
            L.append(f"  - {m['check']}: {m['fix']}")
        L.append("")
    if r["rewrites"]:
        L.append("Paste-ready rewrites")
        L.append("| Before | After |")
        L.append("|---|---|")
        for w in r["rewrites"]:
            L.append(f"| {w['before'].replace('|', '/')} | {w['after'].replace('|', '/')} |")
        L.append("")
    if r["next_actions"]:
        L.append("Next actions")
        for i, a in enumerate(r["next_actions"], 1):
            L.append(f"{i}. {a}")
    return "\n".join(L).rstrip()


def main():
    ap = argparse.ArgumentParser(description="Audit page copy and rewrite weak lines from the page's own words.")
    ap.add_argument("input", help="HTML, markdown or text file with the page copy")
    ap.add_argument("--product", default="", help="Product phrase to use in rewrites (default: the phrase the page repeats most)")
    ap.add_argument("--offer", default="", help="What the main CTA gives: trial, demo, guide, quote ... (default: read from the page)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="Alias for --format json")
    args = ap.parse_args()

    p = Path(args.input)
    try:
        data = p.read_bytes()
    except OSError as exc:
        print(f"BLOCKED: cannot read {args.input}: {exc.strerror}", file=sys.stderr)
        return 2
    if b"\x00" in data[:4096]:
        print(f"BLOCKED: {args.input} is a binary file, not page copy", file=sys.stderr)
        return 2
    raw = data.decode("utf-8", errors="replace")
    result = audit(raw, args.product, args.offer)
    if result["read"]["words"] < 10 or R.gibberish_share(R.words(" ".join(t for _, t, _ in R.parse_page(raw)["blocks"]))) >= 0.5:
        print(f"BLOCKED: {args.input} has {result['read']['words']} readable words or mostly non-words; need page copy (10+ real words)",
              file=sys.stderr)
        return 2
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(format_text(result, args.input))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
