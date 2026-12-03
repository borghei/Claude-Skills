#!/usr/bin/env python3
"""Email deliverability checker: finds spam-risk patterns in an email HTML file.

Usage:
    python3 scripts/spam_score_checker.py template.html [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, not HTML).
No score is shown: a count of concrete findings is more honest than a number.
"""
import argparse
import re
import sys

import emailkit as ek

# Heuristic list (not a vendor's filter list); replacements are suggestions.
SPAM_PHRASES = {
    "free": "name the specific offer, e.g. 'included in your plan'",
    "guarantee": "state the actual terms, e.g. '30-day refund policy'",
    "act now": "give a real deadline, e.g. 'Your trial ends on 14 Jan'",
    "limited time": "give a real deadline, e.g. 'Offer ends 14 Jan'",
    "urgent": "say what happens and when, e.g. 'Your card expires on 14 Jan'",
    "click here": "use descriptive link text, e.g. 'View your invoice'",
    "buy now": "use a specific action, e.g. 'Upgrade to Pro'",
    "order now": "use a specific action, e.g. 'Review your order'",
    "risk-free": "state the terms, e.g. 'cancel any time from Settings'",
    "no obligation": "state the terms, e.g. 'cancel any time'",
    "100% free": "name the offer precisely",
    "winner": "describe the actual outcome",
    "you won": "describe the actual outcome",
    "congratulations": "state what happened, e.g. 'Your account is ready'",
    "earn money": "describe the real benefit",
    "double your": "avoid unsupported multipliers; cite a real figure",
    "cash": "use the specific amount and context",
}
SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly")
GMAIL_RULES = "Google/Yahoo bulk-sender requirements, 2024"


def analyze(html):
    out = []
    text = ek.visible_text(html)
    words = len(text.split())
    imgs = re.findall(r"<img\b[^>]*>", html, re.I)
    links = re.findall(r'<a\b[^>]*href\s*=\s*["\']([^"\']*)["\']', html, re.I)
    external = [l for l in links if l.lower().startswith("http")]

    if not re.search(r"unsubscribe|opt[- ]?out|manage\s+(your\s+)?(email\s+)?preferences", html, re.I):
        out.append(ek.finding("missing-unsubscribe", "no unsubscribe or preference link in the HTML",
                              "at least 1 visible unsubscribe link", 'add <a href="{{unsubscribe_url}}">Unsubscribe</a> '
                              "to the footer and send the List-Unsubscribe and List-Unsubscribe-Post headers (RFC 8058)",
                              f"CAN-SPAM Act; {GMAIL_RULES}", "error"))
    if not re.search(r"\d+\s+[\w .]+\s(st|street|ave|avenue|rd|road|blvd|boulevard|dr|drive|lane|ln|way|suite|ste)\b|"
                     r"\b\d{4,5}\s+[A-Z][a-z]+|postfach|p\.?o\.? box", html, re.I):
        out.append(ek.finding("missing-postal-address", "no postal address found in the footer",
                              "a valid postal address in commercial email",
                              "add a footer line such as '221B Example Street, Springfield 12345, Country'",
                              "CAN-SPAM Act"))
    if not re.search(r"preheader|preview[- ]?text", html, re.I):
        out.append(ek.finding("missing-preheader", "no preheader/preview text element",
                              "a hidden preheader of roughly 40-100 characters (heuristic)",
                              'add <div style="display:none;max-height:0;overflow:hidden">One-line summary</div> as the first body child'))
    for s in sorted({l for l in external if any(f"//{d}" in l.lower() or f".{d}" in l.lower() for d in SHORTENERS)}):
        out.append(ek.finding("url-shortener", s, "no link shorteners",
                              "replace with the full destination URL on your own domain"))
    if len(external) > 10:
        out.append(ek.finding("many-links", f"{len(external)} external links", "10 or fewer (heuristic)",
                              "remove secondary links; keep one primary call to action"))
    missing = [i for i in imgs if not re.search(r'\balt\s*=\s*["\'][^"\']+', i, re.I)]
    for i in missing[:5]:
        out.append(ek.finding("image-missing-alt", ek.snippet(i), "every <img> has non-empty alt text",
                              'add alt="<what the image shows>" (use alt="" only for decoration)', "WCAG 1.1.1"))
    if imgs and words < 20:
        out.append(ek.finding("image-heavy", f"{len(imgs)} image(s) and only {words} words of visible text",
                              "at least 20 words of live text alongside images (heuristic)",
                              "put the message in live text; keep images supplementary"))
    low = text.lower()
    for phrase, rep in SPAM_PHRASES.items():
        m = re.search(rf"\b{re.escape(phrase)}\b", low)
        if m:
            ctx = text[max(0, m.start() - 30): m.end() + 30]
            out.append(ek.finding("spam-phrase", f'"{phrase}" in "...{ek.snippet(ctx, 70)}..."',
                                  "avoid classic trigger phrases (heuristic list, no vendor weighting)",
                                  f"rewrite: {rep}"))
    unbalanced = []
    for tag in ("div", "table", "tr", "td", "p", "a", "span"):
        o = len(re.findall(rf"<{tag}[\s>]", html, re.I))
        c = len(re.findall(rf"</{tag}\s*>", html, re.I))
        if o != c:
            unbalanced.append(f"<{tag}> opened {o}x, closed {c}x")
    if unbalanced:
        out.append(ek.finding("unbalanced-tags", "; ".join(unbalanced), "every opened tag is closed",
                              "close the listed tags; run the file through an HTML validator"))
    read = {"bytes": len(html.encode()), "words": words, "images": len(imgs), "links": len(links)}
    return out, read


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ek.add_common(ap)
    args = ap.parse_args()
    path = args.input or args.file
    if not path:
        ap.error("give a template file (positional or --input)")
    findings, read = analyze(ek.load_html(path))
    sys.exit(ek.report("spam_score_checker", read, findings, ek.fmt_of(args)))


if __name__ == "__main__":
    main()
