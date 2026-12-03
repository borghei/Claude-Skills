#!/usr/bin/env python3
"""
deliverability_checker.py - audit one cold email (plain text or a raw .eml with headers) and return a
revised, paste-ready version built from the user's own text.

Reads:
  * the email file: plain text body, optionally starting with "Subject: ..." and a blank line, or a raw
    message with headers (From, List-Unsubscribe, Authentication-Results ...);
  * optional sender facts: --daily-volume (messages/day to Gmail), --spam-rate (Postmaster Tools %),
    --first-name / --company (to render merge tags), --domain (sending domain if no From header).

Rules (every finding quotes the line, names the rule and threshold, and gives the fix):
  merge-tag      unrendered {{first_name}} / [Company] / *|FNAME|* in subject or body          HARD
  opener         first sentence is about the sender ("I hope", "My name is", "I'm reaching out")
  length         body over 150 words (heuristic)
  multiple-asks  more than one call to action (heuristic)
  links          more than one link; images or a 1x1 tracking pixel (heuristic)
  spam-words     promotional phrases (heuristic list)
  opt-out        no way to opt out            (CAN-SPAM Act 2003, 15 U.S.C. 7704(a)(3), US recipients)
  postal-address no physical postal address   (CAN-SPAM Act 2003, 15 U.S.C. 7704(a)(5), US recipients)
  one-click-unsub missing List-Unsubscribe / List-Unsubscribe-Post headers
                  (Gmail and Yahoo bulk-sender requirements, February 2024; RFC 8058)
  authentication SPF / DKIM / DMARC not passing in Authentication-Results
                  (Gmail and Yahoo sender requirements, 2024; Outlook.com high-volume senders, May 2025)
  spam-rate      user-reported spam rate at or above 0.10% (fix) / 0.30% (hard)
                  (Gmail Email sender guidelines, 2024)
  subject-*      the subject-line rules from subject_line_scorer.py

Usage:
    python3 deliverability_checker.py email.txt
    python3 deliverability_checker.py email.txt --first-name Sarah --company "Acme Corp"
    python3 deliverability_checker.py message.eml --daily-volume 6000 --spam-rate 0.12 --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty or unreadable file).
"""

from __future__ import annotations

import argparse
import email
import email.policy
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from subject_line_scorer import MERGE_TAG_RE, SPAM_PHRASES, WORD_RE, Context, check_subject, gibberish_reason  # noqa: E402

MAX_WORDS = 150  # heuristic: cold first touches that get replies are short; the skill's own target
BULK_DAILY = 5000  # Gmail defines bulk senders as close to 5,000+ messages a day to Gmail accounts (2024)
SPAM_RATE_TARGET = 0.10  # Gmail Email sender guidelines (2024): keep below 0.10%
SPAM_RATE_LIMIT = 0.30  # Gmail Email sender guidelines (2024): never reach 0.30%

SRC = {
    "merge-tag": "rule: an unrendered token tells the reader this is a mail merge",
    "nonsense": "rule: the body must be readable words (keyboard runs, vowel-less words, placeholder text)",
    "opener": "heuristic: the first line decides whether the rest is read; lead with their world",
    "length": f"heuristic: keep a cold first touch under {MAX_WORDS} words",
    "multiple-asks": "heuristic: one call to action per email",
    "links": "heuristic: links, images and tracking pixels in a first touch raise filtering risk",
    "spam-words": "heuristic: promotional phrases; providers do not publish trigger lists",
    "html": "heuristic: heavy HTML reads as a marketing blast",
    "opt-out": "CAN-SPAM Act 2003, 15 U.S.C. 7704(a)(3): commercial email to US recipients needs an opt-out",
    "postal-address": "CAN-SPAM Act 2003, 15 U.S.C. 7704(a)(5): valid physical postal address required",
    "one-click-unsub": "Gmail and Yahoo bulk-sender requirements (Feb 2024) and RFC 8058 one-click unsubscribe",
    "authentication": "Gmail and Yahoo sender requirements (2024); Outlook.com high-volume senders (May 2025)",
    "spam-rate": "Gmail Email sender guidelines (2024): below 0.10%, never 0.30% or higher",
}
HARD = {"merge-tag", "nonsense"}

LINK_RE = re.compile(r"https?://[^\s<>\")]+", re.IGNORECASE)
IMG_RE = re.compile(r"<img\b[^>]*>|!\[[^\]]*\]\([^)]*\)", re.IGNORECASE)
PIXEL_RE = re.compile(r"<img\b[^>]*(?:width|height)\s*=\s*[\"']?1[\"'\s>/][^>]*>", re.IGNORECASE)
TAG_RE = re.compile(r"<[^>]+>")
OPT_OUT_RE = re.compile(r"unsubscribe|opt[ -]?out|not (?:the right|relevant|interested)[^.]*\b(?:reply|let me know)|"
                        r"reply (?:with )?[\"']?(?:no|stop|remove)[\"']?|won'?t (?:email|contact|reach out)|"
                        r"remove you|stop (?:emailing|hearing)", re.IGNORECASE)
ADDRESS_RE = re.compile(
    r"\b\d{1,5}\s+(?:[A-Z][\w.'-]*\s+){0,4}(?:street|st|avenue|ave|road|rd|drive|dr|suite|ste|boulevard|blvd|"
    r"lane|ln|way|place|pl|court|ct|square|sq|parkway|pkwy|highway|hwy)\b\.?|\bP\.?\s?O\.?\s+Box\s+\d+|"
    r"\b[A-Z][a-zäöüß]+(?:stra(?:ss|ß)e|weg|platz|gasse)\s+\d+|\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b",
    re.IGNORECASE,
)
GREETING_RE = re.compile(r"^\s*(hi|hello|hey|dear|good (?:morning|afternoon)|greetings)\b[^\n]{0,40}$", re.IGNORECASE)
SIGNOFF_RE = re.compile(r"^\s*(best|thanks|thank you|cheers|regards|kind regards|best regards|warm regards|"
                        r"talk soon|all the best|sincerely|--)\b[ ,!.]*$", re.IGNORECASE)
SELF_OPENER_RE = re.compile(
    r"^(?:i hope|hope (?:you|this|all)|my name is|i(?:'m| am) reaching out|i wanted to|i(?:'m| am) writing|"
    r"allow me|let me introduce|i(?:'d| would) like to introduce|we(?:'re| are) (?:a|an|the)\b|"
    r"i work (?:at|for)|just wanted to|i came across|i(?:'m| am) [A-Z]\w+ (?:from|at)|i(?:'m| am) the\b|"
    r"quick introduction|i thought i(?:'d| would) reach out|i know you(?:'re| are) busy)",
    re.IGNORECASE,
)
ASK_RE = re.compile(r"\b(book|schedule|grab|hop on|jump on|calendar|calendly|demo|\d+ ?min(?:ute)?s?|"
                    r"(?:a |quick )call|chat|meeting|meet|let me know|interested|open to|worth (?:a|exploring)|"
                    r"would you be|are you free|free (?:on|next|this)|available|send (?:you|over)|"
                    r"point me to|who (?:handles|owns|is the right))\b", re.IGNORECASE)
# Plain replacements so removing a phrase leaves a grammatical sentence.
SPAM_SWAPS = {"guarantee": "expect", "guaranteed": "expected", "click here": "here is the link",
              "urgent": "time-sensitive", "amazing": "strong", "incredible": "strong", "act now": "",
              "free": "", "risk-free": "", "risk free": "", "no obligation": "", "limited time": "",
              "100%": "", "cheap": "low-cost", "discount": "lower price", "best price": "a lower price",
              "lowest price": "a lower price", "boost your sales": "lift your sales",
              "increase your revenue": "lift your revenue"}
YOU_RE = re.compile(r"\b(you|your|you're|you've)\b", re.IGNORECASE)
AUTH_RE = re.compile(r"\b(spf|dkim|dmarc)\s*=\s*(\w+)", re.IGNORECASE)


# --------------------------------------------------------------------------- parsing

def parse_input(raw: str) -> dict:
    """Split a file into headers (if any), subject and body."""
    headers: dict[str, str] = {}
    subject = None
    body = raw
    first = raw.lstrip().splitlines()[0] if raw.strip() else ""
    if re.match(r"^[A-Za-z][\w-]*:\s", first) and ("\n\n" in raw or "\r\n\r\n" in raw):
        msg = email.message_from_string(raw.lstrip(), policy=email.policy.default)
        headers = {k: str(v) for k, v in msg.items()}
        subject = headers.get("Subject")
        part = None
        if msg.is_multipart():
            part = msg.get_body(preferencelist=("plain", "html"))
        try:
            body = (part or msg).get_content()
        except (KeyError, LookupError, AttributeError):
            body = msg.get_payload() if not msg.is_multipart() else ""
    return {"headers": headers, "subject": subject, "body": body.replace("\r\n", "\n")}


def html_to_text(html: str) -> str:
    """Plain-text view of an HTML body: block tags become line breaks, link URLs are kept."""
    import html as htmllib
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", html)
    t = re.sub(r"(?i)<img\b[^>]*>", " ", t)
    t = re.sub(r"(?i)<a\b[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", r"\2 (\1)", t)
    t = re.sub(r"(?i)<br\s*/?>", "\n", t)
    t = re.sub(r"(?i)</(p|div|li|h[1-6]|tr)>", "\n\n", t)
    t = TAG_RE.sub(" ", t)
    t = htmllib.unescape(t)
    return "\n".join(ln.strip() for ln in t.split("\n"))


def split_lines(body: str) -> tuple[str | None, list[str], int | None]:
    """Return greeting line, content lines, index of the sign-off line within content lines."""
    lines = body.split("\n")
    greeting = None
    start = 0
    for i, ln in enumerate(lines):
        if ln.strip():
            if GREETING_RE.match(ln):
                greeting, start = ln.strip(), i + 1
            break
    content = lines[start:]
    signoff = next((i for i, ln in enumerate(content) if SIGNOFF_RE.match(ln)), None)
    return greeting, content, signoff


def sentences_of(text: str) -> list[str]:
    plain = TAG_RE.sub(" ", text)
    parts = re.split(r"(?<=[.!?])\s+|\n+", plain)
    return [p.strip() for p in parts if len(p.strip().split()) >= 2]


def tidy(text: str) -> str:
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+(?=\S)", "\n", text)
    text = re.sub(r" +([,.!?])", r"\1", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"\b(a)\s+([aeiou])", r"an \2", text, flags=re.IGNORECASE)
    return text.strip() + "\n"


def render_tags(text: str, ctx: Context) -> str:
    def repl(m: re.Match) -> str:
        inner = m.group(0).lower()
        if re.search(r"company|account|org", inner) and ctx.company:
            return ctx.company
        if re.search(r"first|fname|name", inner) and ctx.first_name:
            return ctx.first_name
        return ""
    out = MERGE_TAG_RE.sub(repl, text)
    return re.sub(r"\b(Hi|Hello|Hey|Dear)\s*,", r"\1,", out)


# --------------------------------------------------------------------------- audit

def audit(raw: str, ctx: Context, daily_volume: int | None, spam_rate: float | None,
          domain: str | None) -> dict:
    parsed = parse_input(raw)
    headers, subject, html = parsed["headers"], parsed["subject"], parsed["body"]
    body = html_to_text(html) if TAG_RE.search(html) else html
    plain_body = TAG_RE.sub(" ", body)
    words = plain_body.split()
    body_r = render_tags(body, ctx)  # sentence work happens on the rendered text so rewrites line up
    greeting, content, signoff_idx = split_lines(body_r)
    main_text = "\n".join(content[:signoff_idx] if signoff_idx is not None else content)
    sents = sentences_of(main_text)
    links = LINK_RE.findall(IMG_RE.sub(" ", html))
    findings: list[dict] = []
    revised = body_r
    not_checked: list[str] = []

    def add(rule: str, quote: str, detail: str, fix: str, severity: str | None = None) -> None:
        findings.append({"rule": rule, "severity": severity or ("hard" if rule in HARD else "fix"),
                         "quote": quote, "detail": detail, "source": SRC.get(rule, ""), "fix": fix})

    # merge tags (subject handled by the subject rules)
    tag_lines = [ln.strip() for ln in body.split("\n") if MERGE_TAG_RE.search(ln)]
    for ln in tag_lines:
        rendered = render_tags(ln, ctx).strip()
        note = "" if (ctx.first_name or ctx.company) else " (pass --first-name/--company to fill it)"
        add("merge-tag", ln, f"unrendered token {', '.join(MERGE_TAG_RE.findall(ln))}",
            f"\"{rendered}\"{note}" if rendered else "delete the line or render the token" + note)

    # nonsense body
    body_words = WORD_RE.findall(MERGE_TAG_RE.sub(" ", plain_body))
    junk = [w for w in body_words if gibberish_reason(w)]
    if body_words and len(junk) / len(body_words) >= 0.2:
        add("nonsense", " ".join(junk[:8]), f"{len(junk)} of {len(body_words)} words are not words",
            "rewrite the body: one line about the prospect, one line of proof, one question")

    # opener
    lead = []
    for s_ in sents:
        if SELF_OPENER_RE.match(s_):
            lead.append(s_)
        else:
            break
    if lead:
        rest = sents[len(lead):]
        candidate = next((s_ for s_ in rest if YOU_RE.search(s_) and not SELF_OPENER_RE.match(s_)
                          and not (ASK_RE.search(s_) and s_.endswith("?"))), None)
        for s_ in lead[1:]:
            revised = revised.replace(s_, "", 1)
        if candidate:
            fix = (f"open with your own line about them: \"{candidate}\" (moved up); delete "
                   + ", ".join(f"\"{x}\"" for x in lead))
            revised = revised.replace(candidate, "", 1)
            revised = revised.replace(lead[0], candidate, 1)
        else:
            nxt = rest[0] if rest else None
            fix = (f"delete it; the email then opens with \"{nxt}\". Better: open with one fact about "
                   f"{ctx.company or 'their company'} (a trigger, a number, a post)") if nxt else \
                "replace it with one sentence about the prospect's situation"
            revised = revised.replace(lead[0], "", 1)
        add("opener", " ".join(lead), "opening is about the sender, not the reader", fix)

    # length
    if len(words) > MAX_WORDS:
        longest = sorted(sents, key=lambda s: len(s.split()), reverse=True)[:2]
        add("length", f"{len(words)} words", f"{len(words) - MAX_WORDS} words over {MAX_WORDS}",
            "cut or shorten: " + "; ".join(f"\"{s}\" ({len(s.split())} words)" for s in longest))

    # multiple asks
    asks = [s for s in sents if ASK_RE.search(s) and (s.endswith("?") or re.search(
        r"\b(book|schedule|grab|let me know|reply|click|calendly|calendar)\b", s, re.IGNORECASE))]
    if len(asks) > 1:
        keep = min((a for a in asks if a.endswith("?")), key=len, default=asks[-1])
        drop = [a for a in asks if a != keep]
        for a in drop:
            revised = revised.replace(a, "", 1)
        add("multiple-asks", " | ".join(asks), f"{len(asks)} calls to action",
            f"keep \"{keep}\"; delete " + ", ".join(f"\"{a}\"" for a in drop))

    # links, images, pixels, html
    if len(links) > 1:
        add("links", ", ".join(links), f"{len(links)} links in a first touch",
            f"keep at most one link ({links[0]}) or none; delete " + ", ".join(links[1:]))
        for extra in links[1:]:
            clause = re.compile(r"(?:\s+and|,)\s+[^,:.\n]{0,40}:\s*" + re.escape(extra))
            revised = clause.sub("", revised, count=1) if clause.search(revised) else revised.replace(extra, "")
    pixels = PIXEL_RE.findall(html)
    images = [i for i in IMG_RE.findall(html) if i not in pixels]
    if pixels:
        add("links", pixels[0][:80], "1x1 tracking pixel", "turn off open tracking for this sequence; delete the tag")
    if images:
        add("links", images[0][:80], f"{len(images)} image(s)", "delete the image; send plain text")
    html_tags = TAG_RE.findall(html)
    if len(html_tags) > 10:
        add("html", f"{len(html_tags)} HTML tags", "formatted like a newsletter",
            "send as plain text; the revised email below has the tags removed")

    # spam phrases in the body
    for s in sents:
        hits = [p for p in SPAM_PHRASES if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", s, re.IGNORECASE)]
        hits = [p for p in hits if not any(p != q and p in q for q in hits)]
        if hits:
            new = s
            for p in sorted(hits, key=len, reverse=True):
                new = re.sub(r"(?<!\w)" + re.escape(p) + r"(?!\w)", SPAM_SWAPS.get(p, ""), new, flags=re.IGNORECASE)
            new = tidy(new).strip()
            new = new[:1].upper() + new[1:]
            add("spam-words", s, ", ".join(hits), f"\"{new}\"")
            for p in sorted(hits, key=len, reverse=True):
                def swap(m: re.Match, p=p) -> str:
                    w = SPAM_SWAPS.get(p, "")
                    return w[:1].upper() + w[1:] if m.group(0)[:1].isupper() else w
                revised = re.sub(r"(?<!\w)" + re.escape(p) + r"(?!\w)", swap, revised, count=1, flags=re.IGNORECASE)

    # CAN-SPAM content requirements
    if not OPT_OUT_RE.search(body):
        line = "If this isn't relevant, reply \"no\" and I won't email you again."
        add("opt-out", "(no opt-out line found)", "no way for the recipient to opt out",
            f"add before your sign-off: \"{line}\"")
        revised = _insert_before_signoff(revised, line)
    if not ADDRESS_RE.search(body):
        add("postal-address", "(no postal address found)", "no physical postal address in the email",
            "add your company's street address under your name in the signature")

    # headers
    has_headers = any(k.lower() not in ("subject",) for k in headers)
    bulk = daily_volume is not None and daily_volume >= BULK_DAILY
    if has_headers:
        lu = headers.get("List-Unsubscribe")
        lup = headers.get("List-Unsubscribe-Post", "")
        sev = "hard" if bulk else "fix"
        if not lu:
            add("one-click-unsub", "(no List-Unsubscribe header)", "missing one-click unsubscribe header",
                "add header: List-Unsubscribe: <https://YOURDOMAIN/unsub?id=RECIPIENT_ID>, <mailto:unsubscribe@YOURDOMAIN>",
                sev)
        if "one-click" not in lup.lower():
            add("one-click-unsub", f"List-Unsubscribe-Post: {lup or '(missing)'}",
                "RFC 8058 one-click POST header missing",
                "add header: List-Unsubscribe-Post: List-Unsubscribe=One-Click", sev)
        auth = headers.get("Authentication-Results") or headers.get("ARC-Authentication-Results")
        frm = headers.get("From", "")
        dom = domain or (re.search(r"@([\w.-]+)", frm).group(1) if re.search(r"@([\w.-]+)", frm) else None)
        if auth:
            results = {k.lower(): v.lower() for k, v in AUTH_RE.findall(auth)}
            for mech in ("spf", "dkim", "dmarc"):
                if results.get(mech) != "pass":
                    add("authentication", f"{mech}={results.get(mech, 'missing')}",
                        f"{mech.upper()} is not passing", _auth_fix(mech, dom), "hard" if bulk else "fix")
        else:
            not_checked.append("SPF/DKIM/DMARC (no Authentication-Results header; send a test to a Gmail "
                               "inbox and use 'Show original')")
    else:
        not_checked.append("headers (plain-text input): one-click unsubscribe and SPF/DKIM/DMARC; "
                           "pass a raw .eml to check them")
        if domain:
            not_checked.append(f"DNS for {domain}: run `dig +short TXT {domain}` (SPF) and "
                               f"`dig +short TXT _dmarc.{domain}` (DMARC)")

    if spam_rate is not None:
        if spam_rate >= SPAM_RATE_LIMIT:
            add("spam-rate", f"{spam_rate}%", f"at or above the {SPAM_RATE_LIMIT}% limit",
                "stop sending from this domain until the Postmaster Tools rate is back under 0.10%; "
                "send only to contacts that match your ICP list", "hard")
        elif spam_rate >= SPAM_RATE_TARGET:
            add("spam-rate", f"{spam_rate}%", f"at or above the {SPAM_RATE_TARGET}% target",
                "pause the lowest-reply segment and keep sending only to contacts that match your ICP list")
    else:
        not_checked.append("spam rate (pass --spam-rate from Postmaster Tools)")

    # subject
    subject_result = None
    if subject is not None:
        subject_result = check_subject(subject, ctx)
        for f in subject_result["findings"]:
            add("subject-" + f["rule"], f["quote"], f["detail"],
                f"\"{f['fix']}\"" if f["fix"] else f["fix_note"], f["severity"])
            findings[-1]["source"] = f["source"]
    else:
        not_checked.append("subject line (start the file with 'Subject: ...' to check it)")

    revised_subject = (subject_result["suggested"] if subject_result and subject_result["suggested"]
                       else subject)
    hard = sum(1 for f in findings if f["severity"] == "hard")
    verdict = "PASS: no findings" if not findings else f"FIX {len(findings)} issue(s) ({hard} hard)"
    order = ["nonsense", "merge-tag", "subject-merge-tag", "subject-nonsense", "subject-fake-reply", "spam-rate",
             "authentication", "one-click-unsub", "opener", "multiple-asks", "opt-out", "postal-address"]
    ranked = sorted(findings, key=lambda f: (f["severity"] != "hard",
                                             order.index(f["rule"]) if f["rule"] in order else 99))
    actions, used = [], set()
    for f in ranked:
        if f["rule"] in used:
            continue
        used.add(f["rule"])
        n = sum(1 for g in findings if g["rule"] == f["rule"])
        actions.append(f"[{f['rule']}] {f['fix']}" + (f" (+{n - 1} more of this kind)" if n > 1 else ""))
        if len(actions) == 3:
            break
    return {
        "tool": "deliverability_checker",
        "verdict": verdict,
        "read": {
            "subject": subject, "headers": sorted(headers) if has_headers else [],
            "body_words": len(words), "sentences": len(sents), "links": len(links),
            "greeting": greeting, "daily_volume": daily_volume, "spam_rate": spam_rate,
            "bulk_sender_rules_apply": bulk if daily_volume is not None else None,
            "not_checked": not_checked,
        },
        "findings": findings,
        "next_actions": actions,
        "revised_email": {"subject": revised_subject, "body": tidy(revised)} if findings else None,
    }


def _auth_fix(mech: str, domain: str | None) -> str:
    d = domain or "YOURDOMAIN"
    if mech == "spf":
        return f"publish one SPF TXT record on {d} that includes your sending service, e.g. \"v=spf1 include:<your ESP's SPF host> ~all\""
    if mech == "dkim":
        return f"turn on DKIM signing for {d} in your sending service and publish the selector TXT record it gives you"
    return f"publish TXT at _dmarc.{d}: \"v=DMARC1; p=none; rua=mailto:dmarc@{d}\" (p=none is the minimum)"


def _insert_before_signoff(text: str, line: str) -> str:
    lines = text.rstrip("\n").split("\n")
    idx = next((i for i in range(len(lines) - 1, -1, -1) if SIGNOFF_RE.match(lines[i])), None)
    if idx is None:
        return text.rstrip("\n") + "\n\n" + line + "\n"
    return "\n".join(lines[:idx] + [line, ""] + lines[idx:]) + "\n"


# --------------------------------------------------------------------------- output

def format_text(r: dict) -> str:
    rd = r["read"]
    out = [r["verdict"]]
    out.append(f"Read: {rd['body_words']} body words, {rd['sentences']} sentences, {rd['links']} link(s), "
               f"subject {'present' if rd['subject'] is not None else 'absent'}, "
               f"{len(rd['headers'])} header(s).")
    if rd["daily_volume"] is not None:
        out.append(f"Daily volume {rd['daily_volume']}: bulk-sender rules "
                   f"{'apply' if rd['bulk_sender_rules_apply'] else 'do not apply'} (threshold {BULK_DAILY}/day to Gmail).")
    for nc in rd["not_checked"]:
        out.append(f"Not checked: {nc}")
    for i, f in enumerate(r["findings"], 1):
        out.append("")
        out.append(f"{i}. [{f['severity']}] {f['rule']}: \"{f['quote']}\"")
        out.append(f"   {f['detail']}. {f['source']}")
        out.append(f"   Fix: {f['fix']}")
    if r["next_actions"]:
        out.append("")
        out.append("Next actions:")
        out.extend(f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1))
    if r["revised_email"]:
        out.append("")
        out.append("Revised email (paste-ready; check every line before sending):")
        out.append("```")
        if r["revised_email"]["subject"] is not None:
            out.append(f"Subject: {r['revised_email']['subject']}")
            out.append("")
        out.append(r["revised_email"]["body"].rstrip())
        out.append("```")
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit one cold email for deliverability, compliance and "
                                            "first-line quality; print a revised version.")
    p.add_argument("file", nargs="?", help="Email file: plain text (optional 'Subject:' first line) or raw .eml")
    p.add_argument("--input", dest="input_file", help="Same as the positional file")
    p.add_argument("--first-name", help="Prospect first name (renders merge tags in the rewrite)")
    p.add_argument("--company", help="Prospect company (renders merge tags, used in rewrites)")
    p.add_argument("--domain", "-d", help="Sending domain, used when the input has no From header")
    p.add_argument("--daily-volume", type=int, help="Messages per day sent to Gmail addresses")
    p.add_argument("--spam-rate", type=float, help="User-reported spam rate in percent (Postmaster Tools)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    args = p.parse_args()
    fmt = "json" if args.json else args.format
    path = args.input_file or args.file
    if not path:
        print("BLOCKED: no email file given", file=sys.stderr)
        return 2
    try:
        raw = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"BLOCKED: cannot read {path}: {exc}", file=sys.stderr)
        return 2
    if args.spam_rate is not None and not 0 <= args.spam_rate <= 100:
        print("BLOCKED: --spam-rate is a percentage between 0 and 100", file=sys.stderr)
        return 2
    if args.daily_volume is not None and args.daily_volume < 0:
        print("BLOCKED: --daily-volume cannot be negative", file=sys.stderr)
        return 2
    body_words = len(TAG_RE.sub(" ", parse_input(raw)["body"]).split()) if raw.strip() else 0
    if body_words < 5:
        print(f"BLOCKED: {path} has no email body to check ({body_words} words)", file=sys.stderr)
        return 2
    ctx = Context(args.first_name, args.company)
    result = audit(raw, ctx, args.daily_volume, args.spam_rate, args.domain)
    print(json.dumps(result, indent=2) if fmt == "json" else format_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
