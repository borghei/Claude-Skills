"""
Interview-notes and quote parsing for the case-study tools (library, not a command).

Notes are markdown: "Key: value" lines for the customer (Company, Contact, Industry, Size), a
heading per part of the story (Challenge, Approach, Results, Quotes), and quotes as blockquotes:

    > "We stopped chasing carriers by phone." - Dana Ortiz, VP Operations, Northwind (approved 2026-10-02)

Nothing is inferred: a part that the notes do not contain is returned empty so the caller can
mark it missing.
"""

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from case_cli import InputError

SECTION_WORDS = [
    ("challenge", r"challenge|problem|pain|situation|before|why they"),
    ("approach", r"approach|solution|implementation|rollout|what they did|how they|selection|why us"),
    ("results", r"result|outcome|impact|after|metric"),
    ("quotes", r"quote|in their words|testimonial"),
    ("profile", r"customer|profile|about|snapshot|background"),
]
KEYS = {"company": "company", "customer": "company", "industry": "industry", "size": "size",
        "contact": "contact", "interviewee": "contact", "role": "role", "product": "product",
        "use case": "product"}
KV_RE = re.compile(r"^\s*[-*]?\s*(company|customer|industry|size|contact|interviewee|role|product|use case)"
                   r"\s*:\s*(.+?)\s*$", re.I)
ROLE_RE = re.compile(r"\b(ceo|cto|coo|cfo|cmo|cio|ciso|vp|vice president|svp|evp|director|head of|manager|"
                     r"lead|founder|co-founder|engineer|officer|president|owner|analyst|chief|specialist|"
                     r"architect|coordinator|controller|supervisor|administrator|partner)\b", re.I)
NEG_STATUS = r"not approved|unapproved|declined|rejected|denied|not cleared"
STATUS_WORDS = {"declined": NEG_STATUS,
                "pending": r"pending|awaiting|requested|sent for (?:review|approval)|draft",
                "approved": r"approved|signed off|cleared"}
STATUS_GROUP = re.compile(r"[\(\[][^)\]]*(?:approv|pending|declin|reject|await|sign|clear|denied)[^)\]]*[\)\]]", re.I)
DASH = re.compile(r"\s[—–]\s*|\s--\s*|\s-\s|^[—–]\s*")


@dataclass
class Quote:
    text: str
    name: str = ""
    role: str = ""
    company: str = ""
    status: str = ""       # approved | pending | declined | "" (not stated)
    status_text: str = ""  # the words the notes used, e.g. "approved 2026-10-02"
    line: int = 0


@dataclass
class Notes:
    fields: Dict[str, str] = field(default_factory=dict)
    sections: Dict[str, List[str]] = field(default_factory=dict)
    quotes: List[Quote] = field(default_factory=list)

    @property
    def contact(self) -> Dict[str, str]:
        name, role, _ = split_attribution(self.fields.get("contact", ""))
        return {"name": name, "role": self.fields.get("role") or role,
                "company": self.fields.get("company", "")}


def classify_status(text: str) -> str:
    for status in ("declined", "pending", "approved"):  # negatives first: "not approved" is not "approved"
        if re.search(STATUS_WORDS[status], text, re.I):
            return status
    return ""


def split_attribution(text: str) -> tuple:
    """'Name, Role, Company' or 'Name, Role at Company' -> (name, role, company); blanks stay blank."""
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        return "", "", ""
    name, rest = parts[0], parts[1:]
    if len(rest) >= 2:
        return name, rest[0], ", ".join(rest[1:])
    if len(rest) == 1:
        if re.search(r"\sat\s", rest[0]):
            role, company = re.split(r"\sat\s", rest[0], maxsplit=1)
            return name, role.strip(), company.strip()
        return (name, rest[0], "") if ROLE_RE.search(rest[0]) else (name, "", rest[0])
    return name, "", ""


def parse_quote(raw: str, line: int = 0) -> Optional[Quote]:
    """Split one blockquote into quote text, attribution and approval status."""
    raw = " ".join(raw.split())
    m = re.match(r"^[“\"](.+?)[”\"]\s*(?:(?:[—–]|--|-)\s*(.*))?$", raw)
    if m:
        body, attr = m.group(1), m.group(2) or ""
    else:
        parts = DASH.split(raw, maxsplit=1)
        body, attr = parts[0], parts[1] if len(parts) > 1 else ""
    body = body.strip(" \"“”")
    if len(body.split()) < 3:
        return None
    status_text = ""
    sm = STATUS_GROUP.search(attr)
    if sm:
        status_text = sm.group(0).strip("()[] ")
        attr = attr.replace(sm.group(0), "")
    else:
        tail = re.search(r",?\s*\b((?:" + NEG_STATUS + r"|approved|pending|awaiting approval)\b.*)$", attr, re.I)
        if tail:
            status_text, attr = tail.group(1), attr[: tail.start()]
    attr = attr.strip(" ,;")
    if attr.endswith(".") and not re.search(r"\b(?:Co|Inc|Ltd|Corp|Bros|Mfg|Cos)\.$", attr):
        attr = attr[:-1]
    name, role, company = split_attribution(attr)
    return Quote(body, name, role, company, classify_status(status_text), status_text, line)


def section_of(heading: str) -> str:
    for key, pattern in SECTION_WORDS:
        if re.search(pattern, heading, re.I):
            return key
    return "other"


def parse_notes(text: str) -> Notes:
    notes = Notes()
    current, block, block_start = "profile", [], 0
    lines = text.splitlines()

    def flush() -> None:
        nonlocal block
        if block:
            q = parse_quote(" ".join(block), block_start)
            if q:
                notes.quotes.append(q)
        block = []

    for i, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith(">"):
            if not block:
                block_start = i
            block.append(stripped.lstrip("> ").strip())
            continue
        flush()
        h = re.match(r"^#{1,6}\s+(.*)$", stripped)
        if h:
            current = section_of(h.group(1))
            if current != "profile" or i > 1:
                notes.sections.setdefault(current, [])
            continue
        kv = KV_RE.match(line)
        if kv:
            notes.fields.setdefault(KEYS[kv.group(1).lower()], kv.group(2).strip())
            continue
        if not stripped:
            continue
        item = re.sub(r"^[-*+]\s+|^\d+[.)]\s+", "", stripped)
        if current == "quotes":
            q = parse_quote(item, i)
            if q:
                notes.quotes.append(q)
        elif current in ("challenge", "approach", "results"):
            if line[:1] in (" ", "\t") and notes.sections[current] and not re.match(r"^\s*[-*+\d]", line):
                notes.sections[current][-1] += " " + item
            else:
                notes.sections[current].append(item)
    flush()
    if not (notes.fields or notes.quotes or any(notes.sections.get(k) for k in ("challenge", "approach", "results"))):
        raise InputError("notes have no customer fields (Company:, Contact:), no Challenge/Approach/Results "
                         "headings and no quotes; see references/input-formats.md")
    return notes


def norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower().replace("’", "'")).split())
