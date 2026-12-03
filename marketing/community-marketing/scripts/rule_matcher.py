"""
Parse a community's pasted rules and match them to checks on a draft.

Library for draft_checker.py (not a command). A rule line is matched by keyword patterns; a rule that
no pattern covers, or that is conditional ("allowed on Fridays"), is listed for you to check by hand
instead of being guessed at. These patterns are internal heuristics for reading rule wording.
"""

import json
import re
from typing import Any, Callable, Dict, List, Tuple

from community_cli import InputError

PROHIBIT = re.compile(r"\b(no|not|never|don't|do not|prohibited|banned|forbidden|disallowed|isn't|aren't|"
                      r"won't|will be removed|may not|must not|cannot|can't)\b", re.I)
CONDITIONAL = re.compile(r"\b(unless|except|exceptions?|once|ratio|per (?:day|week|month)|approval|permission|"
                         r"ask first|weekly|monthly|saturdays?|fridays?|sundays?|mondays?|tuesdays?|wednesdays?|"
                         r"thursdays?|megathread|\d\s*:\s*\d|\d+\s*%)", re.I)
NEG_ALLOWED = re.compile(r"\b(not|isn't|aren't|never)\s+(allowed|permitted)\b", re.I)
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "a": 1, "single": 1}


def parse_rules(raw: str, source_name: str) -> List[Dict[str, Any]]:
    """Rules from JSON (list of strings, or list/obj with 'rules' of strings or {id,text}) or plain text."""
    s = raw.strip()
    items: List[str] = []
    if s[0] in "[{":
        try:
            data = json.loads(s)
        except json.JSONDecodeError as exc:
            raise InputError(f"{source_name} looks like JSON but is not valid: line {exc.lineno} col {exc.colno}")
        if isinstance(data, dict):
            data = data.get("rules")
        if not isinstance(data, list):
            raise InputError(f"{source_name} JSON needs a list of rules or an object with a 'rules' list")
        for entry in data:
            if isinstance(entry, str):
                items.append(entry)
            elif isinstance(entry, dict) and isinstance(entry.get("text"), str):
                items.append(entry["text"])
            else:
                raise InputError(f"{source_name} JSON rules must be strings or objects with a 'text' string")
    else:
        items = s.splitlines()
    rules = []
    for line in items:
        num = re.match(r"^\s*(\d+)[.)]", line)
        text = re.sub(r"^\s*(?:[-*+>#]+|\d+[.)])\s*", "", line.strip()).strip("* ")
        if text.endswith(":") or re.match(r"(?:the |community )?rules\b", text, re.I):
            continue  # a heading, not a rule
        if len(re.findall(r"[A-Za-z]{2,}", text)) >= 3:
            rules.append({"id": int(num.group(1)) if num else len(rules) + 1, "text": text})
    if not rules:
        raise InputError(f"{source_name} holds no rule sentences (need lines of at least 3 words)")
    return rules


def _w(rule: str, pattern: str) -> bool:
    return re.search(pattern, rule, re.I) is not None


def classify(rule: str) -> List[str]:
    """Names of the checks a rule maps to; empty list means 'check by hand'."""
    r = NEG_ALLOWED.sub("not-permitted", rule)
    hits: List[str] = []
    prohibits = bool(PROHIBIT.search(r)) or "not-permitted" in r
    conditional = bool(CONDITIONAL.search(r)) or _w(r, r"\ballowed\b|\bpermitted\b")
    if _w(r, r"self[- ]?promo|advertis|spam|marketing|shill|commercial") and prohibits and not conditional:
        hits.append("promo")
    if _w(r, r"\b(?:no more than|max(?:imum)?(?: of)?|at most|up to|limit(?:ed)? to|only)\s+\w+\s+(?:external\s+)?(?:links?|urls?)"):
        hits.append("link-limit")
    elif _w(r, r"\blinks?\b|\burls?\b") and prohibits and not conditional and not _w(r, r"shorten|affiliate|referral|invite"):
        hits.append("no-links")
    if _w(r, r"affiliate|referral|tracking link|\butm\b|ref links?") and prohibits:
        hits.append("affiliate")
    if _w(r, r"shorten|bit\.ly|short links?") and prohibits:
        hits.append("shortener")
    if _w(r, r"all[- ]?caps|capital") and prohibits:
        hits.append("title-caps")
    if _w(r, r"clickbait|sensational|misleading title|editorial") :
        hits.append("title-clickbait")
    if _w(r, r"exclamation") :
        hits.append("title-exclaim")
    if _w(r, r"emoji") and prohibits:
        hits.append("emoji")
    if _w(r, r"(?:at least|minimum(?: of)?|min\.?)\s+\d+\s+(?:words|characters|chars)"):
        hits.append("min-length")
    if _w(r, r"(?:no more than|maximum(?: of)?|max\.?|under|up to|at most)\s+\d+\s+(?:words|characters|chars)"):
        hits.append("max-length")
    if _w(r, r"title") and re.search(r"[\[(][A-Za-z][^\])]{1,20}[\])]", r):
        hits.append("title-tag")
    if _w(r, r"\bdms?\b|direct messag|private messag|\bpm me\b|messag\w* \w+ privately|privately messag") and prohibits:
        hits.append("dm-solicit")
    if _w(r, r"upvote|vote manipulation|brigad") and prohibits:
        hits.append("vote-ask")
    if _w(r, r"disclos|affiliat|conflict of interest|your (?:relationship|connection)") and not "affiliate" in hits:
        hits.append("disclosure")
    if _w(r, r"invite|discord\.gg|server ads|join (?:our|my) (?:server|group|channel)") and prohibits:
        hits.append("invite")
    if _w(r, r"\bjobs?\b|hiring|recruit") and prohibits:
        hits.append("hiring")
    return hits
