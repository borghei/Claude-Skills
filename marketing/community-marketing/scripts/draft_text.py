"""Text helpers shared by the draft checks. Library, not a command."""

import re
from typing import List

CLICKBAIT = ["you won't believe", "you wont believe", "this one trick", "game changer", "game-changer",
             "mind-blowing", "blew my mind", "secret", "shocking", "changed my life", "must see", "insane"]
VAGUE_TITLES = ["check this out", "look at this", "thoughts", "help", "my project", "new tool", "feedback",
                "something i made", "i made a thing", "need advice", "question"]


def words(text: str) -> List[str]:
    return re.findall(r"[A-Za-z0-9'’-]+", text)


def sentence_case(title: str) -> str:
    t = re.sub(r"\b[A-Z]{2,}\b", lambda m: m.group(0).lower(), title)
    t = re.sub(r"!{2,}", "!", t)
    return t[:1].upper() + t[1:]


def shouting(title: str) -> bool:
    letters = [c for c in title if c.isalpha()]
    caps_run = re.search(r"\b[A-Z]{2,}\b(?:\W+\b[A-Z]{2,}\b){2,}", title) is not None
    return len(letters) > 8 and (caps_run or sum(c.isupper() for c in letters) > 0.6 * len(letters))
