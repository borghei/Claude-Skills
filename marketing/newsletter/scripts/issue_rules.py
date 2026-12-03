#!/usr/bin/env python3
"""Rules for issue_checker.py: every check on a parsed issue. Not a command; run issue_checker.py.
Standard library only."""

import re

from issue_parse import norm_ws

UNSUB_RE = re.compile(
    r"unsubscribe|unsub\b|opt[- ]?out|manage (your )?(email )?(preferences|subscription)|"
    r"email preferences|\{\{\s*unsub|\*\|unsub|%unsubscribe|\[unsubscribe|\$\{unsub|\{\{\{\s*pm:unsub|"
    r"abmelden|abbestellen|se d[ée]sabonner|disiscriviti|cancelar suscripci",
    re.I,
)
ADDRESS_RE = re.compile(
    r"(\b\d{1,6}\s+[A-Za-z0-9.' -]{2,40}\b(street|st\.?|avenue|ave\.?|road|rd\.?|boulevard|blvd\.?|lane|ln\.?|"
    r"drive|dr\.?|way|court|ct\.?|place|pl\.?|suite|ste\.?|floor)\b)|\bp\.?\s?o\.?\s?box\b|"
    r"\b[A-Za-zäöüß]+(straße|strasse|platz|allee)\s+\d+|\b\d{5}(-\d{4})?\b\s+[A-Z][a-z]+|"
    r"\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b",
    re.I,
)


# ------------------------------------------------------------------ checks

def is_unsub(link):
    return bool(UNSUB_RE.search(link["href"]) or UNSUB_RE.search(link["text"]))


def norm_url(u):
    u = u.strip().lower()
    u = re.sub(r"#.*$", "", u)
    u = re.sub(r"[?&](utm_[a-z]+|mc_[a-z]+|ref)=[^&]*", "", u)
    return u.rstrip("/?&")


def trunc(s, n=80):
    s = norm_ws(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def cut_subject(s, limit):
    if len(s) <= limit:
        return s
    cut = s[: limit - 1]
    sp = cut.rfind(" ")
    if sp > limit * 0.5:
        cut = cut[:sp]
    return cut.rstrip(" ,;:-")


def F(fid, sev, where, quote, rule, basis, fix):
    return {"id": fid, "severity": sev, "where": where, "quote": quote, "rule": rule, "basis": basis.split(":")[0].strip(), "fix": fix}


def check(iss, lim, subject_override, preheader_override, opts):
    findings, missing = [], []
    if subject_override is not None:
        iss.subject, iss.subject_from = subject_override, "--subject"
    if preheader_override is not None:
        iss.preheader = preheader_override

    # subject and preheader
    smax = opts["subject_max"]
    if iss.subject is None:
        missing.append("subject (give --subject, front matter 'subject:', or <meta name=\"subject\">): subject checks skipped")
    elif not iss.subject.strip():
        findings.append(F("subject-empty", "hard", "subject", '""', "a subject line is required",
                          "internal heuristic", "Write a subject of 25-%d characters that names the issue's main idea." % smax))
    else:
        n = len(iss.subject)
        if n > smax:
            findings.append(F("subject-too-long", "fix", "subject (%s)" % iss.subject_from,
                              '"%s" (%d chars)' % (iss.subject, n),
                              "subject at most %d characters" % smax, lim["subject_max_chars"]["source"],
                              'Shorten to "%s" (%d chars) or rewrite so the key words come first.'
                              % (cut_subject(iss.subject, smax), len(cut_subject(iss.subject, smax)))))
    if iss.preheader is None:
        missing.append("preheader (give --preheader, front matter 'preheader:', <meta name=\"preheader\"> or a "
                       "preheader element): preheader checks skipped")
    else:
        pmin, pmax = lim["preheader_min_chars"]["value"], lim["preheader_max_chars"]["value"]
        n = len(iss.preheader)
        if n < pmin:
            findings.append(F("preheader-too-short", "fix", "preheader", '"%s" (%d chars)' % (iss.preheader, n),
                              "preheader at least %d characters" % pmin, lim["preheader_min_chars"]["source"],
                              "Write %d-%d characters that continue the subject, so the inbox does not fill the gap with body text."
                              % (pmin + 20, min(pmax, 100))))
        elif n > pmax:
            findings.append(F("preheader-too-long", "fix", "preheader", '"%s" (%d chars)' % (trunc(iss.preheader, 70), n),
                              "preheader at most %d characters" % pmax, lim["preheader_max_chars"]["source"],
                              'Cut to "%s".' % cut_subject(iss.preheader, pmax - 10)))
        if iss.subject and iss.subject.strip():
            a, b = iss.subject.strip().lower(), iss.preheader.strip().lower()
            if b == a or b.startswith(a):
                findings.append(F("preheader-repeats-subject", "fix", "preheader",
                                  '"%s" repeats subject "%s"' % (trunc(iss.preheader, 60), trunc(iss.subject, 60)),
                                  "preheader adds information the subject does not", "internal heuristic",
                                  "Replace it with the second-best reason to open: a detail, number or promise not in the subject."))

    # links
    content_links = [l for l in iss.links if not l["hidden"] and not is_unsub(l)
                     and not l["href"].lower().startswith(("mailto:", "tel:", "sms:"))]
    placeholders = [l for l in content_links if l["href"] in ("", "#") or l["href"].lower().startswith("javascript:")]
    real = [l for l in content_links if l not in placeholders]
    if placeholders:
        q = "; ".join('"%s" -> href="%s"' % (trunc(l["text"] or "(image)", 30), l["href"]) for l in placeholders[:3])
        findings.append(F("placeholder-link", "hard", "links", "%d link(s): %s" % (len(placeholders), q),
                          "every link needs a real destination", "internal heuristic",
                          "Replace each placeholder with the final URL before sending; a dead link is a click you paid for."))
    by_url = {}
    for l in real:
        by_url.setdefault(norm_url(l["href"]), []).append(l)
    uniq = len(by_url)
    if uniq > opts["max_links"]:
        findings.append(F("too-many-links", "fix", "links", "%d unique links (%d link tags)" % (uniq, len(real)),
                          "at most %d unique links per issue" % opts["max_links"], lim["max_links"]["source"],
                          "Cut to the %d that serve the issue's goal; move the rest to a 'More reading' page linked once. "
                          "A curated digest can raise the limit with --max-links." % opts["max_links"]))
    dups = []
    for u, ls in by_url.items():
        if len(ls) >= 2:
            texts = {norm_ws(l["text"]).lower() for l in ls}
            if len(ls) >= 3 or len(texts) > 1:
                dups.append((u, ls))
    if dups:
        q = "; ".join('%s x%d (%s)' % (trunc(ls[0]["href"], 50), len(ls),
                                        " / ".join('"%s"' % trunc(l["text"] or "(image)", 24) for l in ls[:3]))
                      for u, ls in dups[:3])
        findings.append(F("duplicate-links", "fix", "links", q,
                          "same destination linked 3+ times, or twice under different wording",
                          "internal heuristic",
                          "Keep one link per destination (two for the primary button, same wording) so click counts stay readable."))

    # plain-text cues
    vague = set(lim["vague_link_text"])
    vl = [l for l in real if norm_ws(l["text_only"]).lower().strip(" .!→>") in vague]
    if vl:
        q = "; ".join('"%s" -> %s' % (l["text_only"], trunc(l["href"], 40)) for l in vl[:3])
        findings.append(F("vague-link-text", "fix", "links", "%d link(s): %s" % (len(vl), q),
                          "link text must say where it goes; in a plain-text part it prints as bare 'here [url]'",
                          "internal heuristic",
                          'Rewrite as the action or the page title, e.g. "%s".' % _suggest_link(vl[0])))
    noalt = [i for i in iss.images if i["alt"] is None or not norm_ws(i["alt"])]
    if noalt:
        q = "; ".join(trunc(i["src"] or "(no src)", 40) for i in noalt[:3])
        findings.append(F("missing-alt", "fix", "images", "%d of %d image(s) without alt text: %s" % (len(noalt), len(iss.images), q),
                          "every content image needs alt text: it is what plain-text readers, screen readers and "
                          "image-blocking clients see", "internal heuristic",
                          'Add a short description to each image (e.g. alt="Chart of weekly sign-ups"), or alt="" only for pure decoration.'))
    words = len(iss.text.split())
    if iss.images and words < lim["min_words_with_images"]["value"]:
        findings.append(F("thin-text", "fix", "body", "%d words of text around %d image(s)" % (words, len(iss.images)),
                          "at least %d words of real text when images are present" % lim["min_words_with_images"]["value"],
                          lim["min_words_with_images"]["source"],
                          "Write the key message and the call to action as live text, and use images as support."))

    # image-only sections
    bad_blocks = [b for b in iss.image_blocks if not norm_ws(b["alt"]) or b["linked"]]
    if bad_blocks:
        def describe(b):
            kind = "linked image with no text" if b["linked"] else "image with no text"
            return '%s: %s (alt: "%s")' % (kind, trunc(b["src"] or "(no src)", 40), trunc(b["alt"], 30))
        findings.append(F("image-only-section", "fix", "body", "%d section(s): %s" % (len(bad_blocks), "; ".join(describe(b) for b in bad_blocks[:3])),
                          "a section made only of an image disappears when images are blocked and has no text for the "
                          "plain-text part; a linked image hides the call to action", "internal heuristic",
                          "Put the headline and button text in live text beside or under the image, and give the image alt text."))

    # unsubscribe link and postal address
    if not any(is_unsub(l) for l in iss.links) and not UNSUB_RE.search(iss.text):
        findings.append(F("no-unsubscribe-link", "hard", "footer", "no link or text matching unsubscribe / opt out / manage preferences",
                          "every commercial email needs a working opt-out", lim["unsubscribe"]["short"],
                          "Add a footer link such as [Unsubscribe]({{unsubscribe_url}}) using your ESP's merge tag, and confirm "
                          "your ESP also sets the List-Unsubscribe header."))
    elif not any(is_unsub(l) for l in iss.links):
        findings.append(F("unsubscribe-not-linked", "hard", "footer", "unsubscribe wording found in text but not inside a link",
                          "the opt-out must be a working link", lim["unsubscribe"]["short"],
                          "Wrap the wording in your ESP's unsubscribe link or merge tag."))
    if not ADDRESS_RE.search(iss.text):
        findings.append(F("no-postal-address", "fix", "footer", "no street address or PO box detected in the text",
                          "CAN-SPAM requires a valid physical postal address in commercial email (detecting one here is a "
                          "pattern match, an internal heuristic)", lim["unsubscribe"]["short"],
                          "Add your sending address to the footer (street or PO box, city, postcode); if it is already added "
                          "by your ESP template, ignore this finding."))

    # primary call to action
    ctas = [l for l in real if l["button"]]
    cta_urls = {}
    for l in ctas:
        cta_urls.setdefault(norm_url(l["href"]), l)
    if not ctas:
        first = next((l for l in real if l["text_only"]), None)
        hint = ('Make "%s" a standalone button or bold link line, or add one.' % trunc(first["text_only"], 40)
                if first else "Add one button-style link that states the action, e.g. [Read the full guide](URL).")
        findings.append(F("no-primary-cta", "fix", "body", "no button-style link found among %d link(s)" % len(real),
                          "one clear primary call to action (a button, or a link on its own line)", "internal heuristic",
                          hint + " Detection: HTML class btn/button/cta, role=button, styled padding+background; markdown: a link alone on its line."))
    elif len(cta_urls) > opts["max_ctas"]:
        q = "; ".join('"%s" -> %s' % (trunc(l["text_only"], 30), trunc(l["href"], 40)) for l in list(cta_urls.values())[:4])
        findings.append(F("competing-ctas", "fix", "body", "%d buttons with different destinations: %s" % (len(cta_urls), q),
                          "at most %d primary call(s) to action" % opts["max_ctas"], lim["max_primary_ctas"]["source"],
                          'Keep the one that serves this issue\'s goal (usually the first), turn the others into inline text links. '
                          "A curated digest can raise the limit with --max-ctas."))
    for l in ctas:
        if norm_ws(l["text_only"]).lower().strip(" .!→>") in vague:
            break
    return findings, missing, real, uniq, ctas


def _suggest_link(l):
    host = re.sub(r"^https?://(www\.)?", "", l["href"]).split("/")
    slug = host[-1] if len(host) > 1 and host[-1] else host[0]
    slug = re.sub(r"[-_]+", " ", re.sub(r"\.\w+$", "", slug)).strip()
    return slug.capitalize() if slug else "Read the full guide"


