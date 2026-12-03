"""
Generic (rule-independent) draft checks: link density, promotion density, value before the ask,
disclosure, title clarity and platform length. Library for draft_checker.py, not a command.
All thresholds are internal heuristics set from the command line.
"""

import re
from typing import Any, Dict, List

from draft_text import CLICKBAIT, VAGUE_TITLES, sentence_case, shouting, words


def generic_checks(findings, add, ctx, title, body, limits, th, ask_pos, ask_text, urls, own_links, promo_hits, shorts, needs_disc, has_disc):
    H = "internal heuristic"
    fired = lambda *names: any(f["check"] in names for f in findings)
    n = max(1, ctx["words"])
    per100 = len(urls) * 100 / n
    if len(urls) > th["max_links"] or (len(urls) >= 2 and per100 > th["max_links_per_100_words"]):
        add("link-density", H, "body", f"{len(urls)} links in {ctx['words']} words ({per100:.1f} per 100 words); limit {th["max_links"]} links, {th["max_links_per_100_words"]} per 100 words",
            f"Keep at most {th["max_links"]} link(s) and explain the point in the text so the post stands without clicking.")
    if len(promo_hits) >= th["max_promo_phrases"]:
        add("promo-density", H, "body", f"{len(promo_hits)} promotional phrases: " + ", ".join(f'"{p}"' for p in promo_hits[:5]),
            f"Cut to fewer than {th["max_promo_phrases"]} sales phrases; replace them with a concrete result, number or lesson.")
    if shorts and not fired("rule-shortener"):
        add("shortened-link", H, "body", f"shortened link: {shorts[0]}", "Use the full URL; shortened links look like spam and hide the destination.")
    if ask_pos is not None and ask_pos < th["min_value_words"]:
        add("value-before-ask", H, "body", f'first ask "{ask_text}" comes after {ask_pos} words; want at least {th["min_value_words"]}',
            f"Move the ask below at least {th["min_value_words"]} words of substance (the problem, what you tried, what you found).")
    if needs_disc and not has_disc and not fired("rule-disclosure"):
        add("disclosure", H, "body", "links to or promotes something, and no statement of your relationship to it",
            'Add near the top: "Disclosure: I built/work on/am paid by <name>." (adjust to the truth).', weight=2)
    if title is not None:
        tw = words(title)
        lim = limits.get("max_title_chars")
        if lim and len(title) > lim:
            add("title-length", "platform limit (check current guidelines)", "title", f'{len(title)} chars: "{title[:60]}..."', f"Shorten the title to {lim} characters or fewer.", weight=2)
        if len(tw) < 4 or any(v == title.lower().strip(" ?!.") or (len(tw) <= 5 and v in title.lower()) for v in VAGUE_TITLES):
            add("title-clarity", H, "title", f'"{title}"', "Name the subject and the result in 6-14 words, e.g. \"What I changed to cut onboarding drop-off from 40% to 22%\".")
        if len(tw) > 25:
            add("title-clarity", H, "title", f'{len(tw)} words: "{title[:70]}..."', "Cut the title to 6-14 words; move detail into the body.")
        if shouting(title) and not fired("rule-title-caps"):
            add("title-caps", H, "title", f'"{title}"', f'Use sentence case: "{sentence_case(title)}".')
        if (title.count("!") >= 2 or any(c in title.lower() for c in CLICKBAIT)) and not fired("rule-clickbait", "rule-title-exclaim"):
            add("title-hype", H, "title", f'"{title}"', "Drop the hype words and extra exclamation marks; say what is inside.")
    mc = limits.get("max_chars")
    if mc and len(body) > mc:
        add("length-limit", "platform limit (check current guidelines)", "body", f"{len(body)} chars; limit {mc}", f"Split into parts of {mc} characters or fewer, or trim.", weight=2)


