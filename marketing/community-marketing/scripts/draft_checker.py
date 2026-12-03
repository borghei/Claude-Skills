#!/usr/bin/env python3
"""
Draft checker for community posts (Reddit, Discord, Slack, forums).

Reads your draft and the community's rules (pasted as text or JSON) and reports where the draft
breaks a rule, how dense it is with links and promotion, whether it gives value before it asks,
whether the title is clear, and whether your affiliation is disclosed. Nothing is posted or fetched.

Usage:
    python3 draft_checker.py draft.md --rules rules.txt
    python3 draft_checker.py draft.md --rules rules.json --platform reddit --own-domain acme.example
    python3 draft_checker.py draft.md --rules rules.txt --format json

Draft: markdown or text. A title comes from a "Title:" line, a first "# " heading or --title. Without
a title, title checks are skipped and listed as not checked (Discord and Slack posts have none).
Rules: one rule per line (bullets and numbers are stripped) or JSON ("rules": [strings or {"text"}]).
Rules that are conditional ("self-promotion only on Fridays") or that no pattern covers are listed to
check by hand; they are never guessed at. Rule wording patterns and all thresholds are internal
heuristics unless a finding names a rule you pasted.

Exit codes: 0 clean, 1 findings, 2 unusable input (BLOCKED line on stderr).
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import community_cli as cc
from draft_generic import generic_checks
from draft_text import CLICKBAIT, sentence_case, shouting, words
from rule_matcher import classify, parse_rules

URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\")\]]+", re.I)
PROMO = ["buy now", "discount", "coupon", "promo code", "use code", "sign up", "signup", "free trial",
         "check out", "check it out", "just launched", "we launched", "i launched", "launching",
         "our product", "our app", "our tool", "my product", "my app", "limited time", "subscribe",
         "download", "pricing", "get started", "waitlist", "early access", "book a demo", "link in bio"]
ASKS = ["check out", "check it out", "sign up", "signup", "try it", "download", "subscribe", "join the",
        "waitlist", "use code", "get started", "dm me", "pm me", "visit", "early access", "free trial",
        "book a demo", "link in bio", "star the repo"]
DISCLOSE = re.compile(r"disclosure|disclaimer|\bi(?:'m| am) (?:the |a )?(?:co-?)?(?:founder|creator|developer|maker|author)"
                      r"|\bi (?:work (?:at|for)|built|made|created|founded|run)\b|\bmy (?:own )?(?:company|startup|product|app|tool)\b"
                      r"|\bwe (?:built|made|are the team)\b|affiliated|\bsponsored\b|\bmy employer\b", re.I)
SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
AFFILIATE_URL = re.compile(r"[?&](?:ref|aff|affiliate|referral|utm_[a-z]+)=", re.I)
INVITE = re.compile(r"discord\.gg/|discord(?:app)?\.com/invite|chat\.whatsapp\.com|t\.me/|join (?:our|my) (?:discord|server|slack|channel|group)", re.I)


def split_draft(raw: str, title_arg: Optional[str]) -> Tuple[Optional[str], str, Optional[str]]:
    lines = raw.splitlines()
    title, community, body_start = title_arg, None, 0
    for i, line in enumerate(lines[:4]):
        m = re.match(r"\s*title\s*:\s*(.+)", line, re.I)
        h = re.match(r"\s*#\s+(.+)", line)
        c = re.match(r"\s*community\s*:\s*(.+)", line, re.I)
        if c:
            community, body_start = c.group(1).strip(), i + 1
        elif (m or h) and title is None:
            title, body_start = (m or h).group(1).strip(), i + 1
        elif m or h:
            body_start = i + 1
    return title, "\n".join(lines[body_start:]).strip(), community


def first_ask(body: str) -> Tuple[Optional[int], Optional[str]]:
    """Word index and text of the first ask (call-to-action phrase or link) in the body."""
    hits = []
    low = body.lower()
    for phrase in ASKS:
        m = re.search(r"\b" + re.escape(phrase), low)
        if m:
            hits.append((m.start(), phrase))
    m = URL_RE.search(body)
    if m:
        hits.append((m.start(), m.group(0)))
    if not hits:
        return None, None
    pos, text = min(hits)
    return len(words(body[:pos])), text


def check_draft(title: Optional[str], body: str, rules: List[Dict[str, Any]], opts: argparse.Namespace,
                limits: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str], Dict[str, Any]]:
    findings: List[Dict[str, Any]] = []
    manual: List[str] = []
    full = (title + "\n" if title else "") + body
    low = full.lower()
    nwords = len(words(body))
    urls = [u.rstrip(".,;:!?") for u in URL_RE.findall(full)]
    domains = [re.sub(r"^www\.", "", re.sub(r"^https?://", "", u, flags=re.I)).split("/")[0].lower() for u in urls]
    own = [d for d in (x.lower() for x in opts.own_domain) if d]
    own_links = [u for u, d in zip(urls, domains) if any(d == o or d.endswith("." + o) for o in own)]
    promo_hits = [p for p in PROMO if re.search(r"\b" + re.escape(p), low)]
    has_disclosure = bool(DISCLOSE.search(full))
    needs_disclosure = bool(own_links) or (bool(promo_hits) and bool(urls))
    ask_pos, ask_text = first_ask(body)
    shorts = [u for u, d in zip(urls, domains) if d in SHORTENERS]
    ctx = {"title": title, "body": body, "urls": urls, "own_links": own_links, "promo": promo_hits,
           "shorts": shorts, "disclosed": has_disclosure, "needs_disc": needs_disclosure, "words": nwords}
    seen = set()

    def add(check, source, where, quote, fix, rule="", weight=1):
        key = (check, quote)
        if key not in seen:
            seen.add(key)
            findings.append(cc.finding(check, source, where, quote, fix, rule, weight))

    for r in rules:
        src, text, kinds = f"community rule {r['id']}", r["text"], classify(r["text"])
        if not kinds:
            manual.append(f"rule {r['id']}: \"{text}\"")
            continue
        for k in kinds:
            if k == "promo" and (promo_hits or own_links):
                q = ", ".join(f'"{p}"' for p in promo_hits[:4]) or own_links[0]
                add("rule-promo", src, "body", f"promotional wording or own link: {q}",
                    "Remove the pitch and the link, or post it only where the rules allow it. Lead with what you learned or built, not what you sell.", text, 3)
            elif k == "no-links" and urls:
                add("rule-links", src, "body", f"{len(urls)} link(s): {urls[0]}",
                    "Delete the link(s); describe the idea in text and offer the source in a reply if asked.", text, 3)
            elif k == "link-limit":
                m = re.search(r"(?:no more than|max(?:imum)?(?: of)?|at most|up to|limit(?:ed)? to|only)\s+(\w+)\s+(?:external\s+)?(?:links?|urls?)", text, re.I)
                n = int(m.group(1)) if m and m.group(1).isdigit() else {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "a": 1, "single": 1}.get(m.group(1).lower() if m else "", None)
                if n is not None and len(urls) > n:
                    add("rule-link-limit", src, "body", f"{len(urls)} links, limit {n}",
                        f"Cut to {n} link(s); keep the one the reader needs most.", text, 3)
            elif k == "affiliate":
                hit = [u for u in urls if AFFILIATE_URL.search(u)] or re.findall(r"(?:referral|promo) code|use code", low)
                if hit:
                    add("rule-affiliate", src, "body", f"tracking or referral marker: {hit[0]}",
                        "Strip ?ref=/utm_ parameters and referral codes; link the plain URL.", text, 3)
            elif k == "shortener" and shorts:
                add("rule-shortener", src, "body", f"shortened link: {shorts[0]}", "Replace with the full destination URL.", text, 3)
            elif k == "title-caps" and title and shouting(title):
                add("rule-title-caps", src, "title", f'"{title}"', f'Rewrite in sentence case: "{sentence_case(title)}".', text, 3)
            elif k == "title-clickbait" and title and any(c in title.lower() for c in CLICKBAIT):
                add("rule-clickbait", src, "title", f'"{title}"', "State what the post contains in plain words; drop the hype word.", text, 3)
            elif k == "title-exclaim" and title and "!" in title:
                add("rule-title-exclaim", src, "title", f'"{title}"', "Remove the exclamation mark.", text, 3)
            elif k == "emoji" and EMOJI.search(full):
                add("rule-emoji", src, "draft", f"emoji found: {EMOJI.search(full).group(0)}", "Remove every emoji from the title and body.", text, 3)
            elif k in ("min-length", "max-length"):
                m = re.search(r"(\d+)\s+(words|characters|chars)", text, re.I)
                n, unit = int(m.group(1)), m.group(2).lower()
                size = nwords if unit == "words" else len(body)
                if (k == "min-length" and size < n) or (k == "max-length" and size > n):
                    add("rule-" + k, src, "body", f"{size} {unit}, rule says {'at least' if k == 'min-length' else 'at most'} {n}",
                        f"{'Expand' if k == 'min-length' else 'Trim'} the body to meet {n} {unit}.", text, 3)
            elif k == "title-tag" and title:
                tags = re.findall(r"[\[(]([A-Za-z][^\])]{1,20})[\])]", text)
                if tags and not any(t.lower() in title.lower() for t in tags):
                    add("rule-title-tag", src, "title", f'"{title}" has none of: ' + ", ".join(f"[{t}]" for t in tags),
                        f'Prefix the title: "[{tags[0]}] {title}".', text, 3)
            elif k == "dm-solicit" and re.search(r"\b(?:dm|pm) me\b|message me|reach out privately|send me a (?:dm|message)", low):
                add("rule-dm", src, "body", "asks readers to message you privately", "Move the conversation to comments; remove the DM invitation.", text, 3)
            elif k == "vote-ask" and re.search(r"upvote|vote (?:up|for)", low):
                add("rule-vote", src, "body", "asks for votes", "Delete any request for upvotes or votes.", text, 3)
            elif k == "invite" and INVITE.search(full):
                add("rule-invite", src, "body", f"invite found: {INVITE.search(full).group(0)}", "Remove the invite link or the call to join your server.", text, 3)
            elif k == "hiring" and re.search(r"we(?:'re| are) hiring|job opening|apply now|open role", low):
                add("rule-hiring", src, "body", "hiring language", "Move the hiring note to the community's jobs thread, if it has one.", text, 3)
            elif k == "disclosure" and needs_disclosure and not has_disclosure:
                add("rule-disclosure", src, "body", "promotional content or own link without a relationship statement",
                    'Add a first-person line near the top, e.g. "Disclosure: I work on this project."', text, 3)
    th = {"max_links": opts.max_links, "max_links_per_100_words": opts.max_links_per_100_words,
          "max_promo_phrases": opts.max_promo_phrases, "min_value_words": opts.min_value_words}
    generic_checks(findings, add, ctx, title, body, limits, th, ask_pos, ask_text, urls, own_links, promo_hits, shorts, needs_disclosure, has_disclosure)
    return findings, manual, ctx


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Check a community post draft against pasted rules. Offline; posts nothing.",
                                 epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("draft", help="draft post (markdown or text)")
    ap.add_argument("--rules", help="the community's rules: text file or JSON (required)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--title", help="title, if not in the draft file")
    ap.add_argument("--platform", choices=["reddit", "discord", "slack", "forum"], help="apply limits from references/platform-limits.json")
    ap.add_argument("--own-domain", action="append", default=[], help="a domain you own or promote (repeatable)")
    ap.add_argument("--max-links", type=int, default=2, help="link count above which to flag (default 2)")
    ap.add_argument("--max-links-per-100-words", type=float, default=2.0)
    ap.add_argument("--max-promo-phrases", type=int, default=3)
    ap.add_argument("--min-value-words", type=int, default=60, help="words of substance before the first ask (default 60)")
    ap.add_argument("--max-title-chars", type=int)
    ap.add_argument("--max-chars", type=int)
    a = ap.parse_args(argv)
    try:
        if not a.rules:
            raise cc.InputError("no community rules supplied; pass --rules <file> (paste the rules as text or JSON)")
        raw = cc.read_file(a.draft, "draft")
        if raw.lstrip()[0] in "[{":
            try:
                json.loads(raw)
                raise cc.InputError(f"{a.draft} is JSON, not a draft post; pass the post text")
            except json.JSONDecodeError:
                pass
        title, body, community = split_draft(raw, a.title)
        if len(words(body)) < 8:
            raise cc.InputError(f"draft body has {len(words(body))} words; need at least 8 to check")
        if not cc.looks_like_english(body):
            raise cc.InputError(f"{a.draft} does not look like English prose")
        rules_raw = cc.read_file(a.rules, "rules file")
        rules = parse_rules(rules_raw, a.rules)
        if not cc.looks_like_english(" ".join(r["text"] for r in rules)):
            raise cc.InputError(f"{a.rules} does not look like English rule text")
        limits: Dict[str, Any] = {}
        if a.platform:
            ref = Path(__file__).resolve().parent.parent / "references" / "platform-limits.json"
            limits = json.loads(ref.read_text(encoding="utf-8"))["platforms"][a.platform]
        if a.max_title_chars:
            limits["max_title_chars"] = a.max_title_chars
        if a.max_chars:
            limits["max_chars"] = a.max_chars
        if title is None and limits.get("title_required"):
            raise cc.InputError(f"{a.platform} posts need a title; add a 'Title:' line, a '# ' heading or --title")
    except cc.InputError as exc:
        return cc.blocked(str(exc))
    findings, manual, ctx = check_draft(title, body, rules, a, limits)
    notes = []
    if title is None:
        notes.append("title checks (clarity, caps, tag, length): no title provided")
    if not a.own_domain:
        notes.append("own-link detection: no --own-domain given, so links are counted but not attributed to you")
    title_txt = '"%s"' % title if title else "missing"
    read = (f"Read {a.draft}: title {title_txt}, {len(words(body))} words, "
            f"{len(ctx['urls'])} links; {a.rules}: {len(rules)} rules ({len(rules) - len(manual)} matched to checks, {len(manual)} to check by hand)"
            + (f"; community: {community}" if community else ""))
    report = {"verdict": cc.verdict(findings), "read": read, "findings": findings, "not_checked": notes,
              "check_by_hand": manual, "next_actions": cc.next_actions(findings)}
    if findings and ctx["needs_disc"] and not ctx["disclosed"]:
        report["artifact_disclosure_line"] = "Disclosure: I work on <project name>; I am sharing this because <reason>."
    extra = []
    if manual:
        extra.append("Check by hand (conditional or not machine-checkable rules):\n" + "\n".join(f"  - {m}" for m in manual))
    if notes:
        extra.append("Not checked:\n" + "\n".join(f"  - {n}" for n in notes))
    if "artifact_disclosure_line" in report:
        extra.append("Paste-ready disclosure line (edit to the truth):\n  " + report["artifact_disclosure_line"])
    for f in report["findings"]:
        f.pop("weight", None) if a.format == "json" else None
    return cc.emit(report, a.format, extra)


if __name__ == "__main__":
    sys.exit(main())
