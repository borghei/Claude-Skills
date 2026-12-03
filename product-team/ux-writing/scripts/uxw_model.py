"""
Data model shared by the ux-writing extractors: Group (a container's collected text and action
count), Entry (one interface string with its kind, line and context) and Doc (one parsed file).

Not a command itself.
"""

import html
import re
from typing import Any, Dict, List, Optional, Set

EMPTY_TEXT = re.compile(r"^(?:no [\w ,-]{1,40}(?: yet| found| available| here| to show| to display| to see)"
                        r"|no (?:results|data|items|matches)\b[\w ]*|nothing (?:here|to \w+)(?: yet)?"
                        r"|you (?:have|don['’]t have|haven['’]t) [\w ]{0,30}(?:yet|no \w+))\W*$", re.I)


class Group:
    """Text and action count of one container (a markup element or a strings-file parent)."""
    def __init__(self, texts: Optional[List[str]] = None, actions: int = 0):
        self.texts: List[str] = texts or []
        self.actions = actions
        self.ctx: List[str] = []
        self.err = False
        self.empty = False
        self.ukind: Optional[str] = None
        self.tag = ""
        self.danger = False


class Entry:
    def __init__(self, file: str, line: int, text: str, kind: str, key: str = "", ctx: str = "",
                 href: str = "", group: Optional[Group] = None, danger: bool = False):
        self.file, self.line, self.text, self.kind = file, line, text, kind
        self.key, self.ctx, self.href, self.group, self.danger = key, ctx, href, group, danger
        self.head = ""

    @property
    def where(self) -> str:
        return f"{self.file}:{self.line}"


class Doc:
    def __init__(self, path: str, fmt: str):
        self.path, self.fmt = path, fmt
        self.entries: List[Entry] = []
        self.inputs: List[Dict[str, Any]] = []
        self.label_for: Set[str] = set()
        self.skipped = 0
        self.last_heading = ""
        self.tags = 0
        self.dynamic = 0


def clean(seg: str) -> str:
    t = html.unescape(seg)
    t = re.sub(r"\{\{[^}]*\}\}|\{[^{}]*\}", "{x}", t)
    return re.sub(r"\s+", " ", t).strip()


def has_words(t: str) -> bool:
    return bool(re.search(r"[A-Za-z]{2}", t.replace("{x}", "")))
