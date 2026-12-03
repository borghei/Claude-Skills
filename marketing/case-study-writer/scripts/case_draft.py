"""
Draft-reading helpers for the proof checker (library, not a command): split a markdown draft into
blocks and sentences with line numbers, find superlatives, timeframe and baseline wording, and
pull quotes out of the prose.
"""

import re
from dataclasses import dataclass
from typing import List, Tuple

from case_numbers import mask

MONTHS = r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
TIMEFRAME = re.compile(
    r"\b(?:within|over|during|since|between|throughout|by the end of|in the (?:first|last|past|next)|"
    r"(?:first|last|past|next)\s+(?:\d+\s+)?(?:days?|weeks?|months?|quarters?|years?)|"
    r"\d+(?:\.\d+)?[- ](?:business[- ])?(?:days?|weeks?|months?|quarters?|years?|hours?)|"
    r"(?:one|two|three|four|five|six|seven|eight|nine|ten|twelve)[- ](?:days?|weeks?|months?|quarters?|years?)|"
    r"q[1-4]|h[12]|quarter|fiscal|year[- ]over[- ]year|" + MONTHS + r"|20\d\d)\b", re.I)
BASELINE = re.compile(
    r"\b(?:from|before|previously|prior to|baseline|compared (?:to|with)|versus|vs\.?|down from|up from|"
    r"used to|instead of|was|were|than|pre-?\w+)\b", re.I)
EVIDENCE = re.compile(r"(?:according to|\bper\b|ranked|rated by|survey|study|report|source:|\]\(|https?://|\[\d+\]|"
                      r"\((?:[A-Z][\w&]+),? 20\d\d\))", re.I)
SUPERLATIVE = re.compile(
    r"\b(?:best(?:[- ]in[- ]class)?|#\s?1|no\.\s?1|number[- ]one|(?:the|a|an) leading|industry[- ]leading|"
    r"market[- ]leading|leader in|fastest|largest|biggest|greatest|top[- ]rated|only (?:\w+ ){0,2}"
    r"(?:platform|solution|tool|provider|vendor|company|option)|first[- ]ever|first to|"
    r"world[- ]class|unmatched|unrivall?ed|unparalleled|unprecedented|revolutionary|game[- ]chang\w+|"
    r"cutting[- ]edge|state[- ]of[- ]the[- ]art|most (?:\w+est|popular|trusted|advanced|powerful|innovative|"
    r"accurate|reliable|secure|complete)|\w+est (?:ever|in the (?:industry|market|world)))\b", re.I)
INLINE_QUOTE = re.compile(r"[“\"]([^”\"\n]{40,}?)[”\"]")


@dataclass
class Block:
    line: int      # first line of the block in the draft
    kind: str      # heading | quote | table | text
    text: str


@dataclass
class Sentence:
    line: int
    text: str      # original text
    masked: str    # same length, digits in URLs/dates blanked


def strip_front_matter(text: str) -> Tuple[str, int]:
    m = re.match(r"^---\n.*?\n---\n", text, re.S)
    return (re.sub(r"[^\n]", " ", m.group(0)) + text[m.end():], 0) if m else (text, 0)


def split_blocks(text: str) -> List[Block]:
    """Paragraphs, headings, blockquotes and table rows with the line each starts on."""
    blocks: List[Block] = []
    para: List[str] = []
    start = 0

    def flush() -> None:
        nonlocal para
        if para:
            kind = "quote" if all(p.lstrip().startswith(">") for p in para) else "text"
            blocks.append(Block(start, kind, "\n".join(para)))
        para = []

    for i, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s:
            flush()
        elif s.startswith("#") or (s.startswith("|") and s.endswith("|")):
            flush()
            blocks.append(Block(i, "heading" if s.startswith("#") else "table", line))
        else:
            if not para:
                start = i
            elif s.startswith(">") != para[0].lstrip().startswith(">"):
                flush()
                start = i
            para.append(line)
    flush()
    return blocks


def sentences(block: Block) -> List[Sentence]:
    masked = mask(block.text)
    out: List[Sentence] = []
    pos = 0
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z\"“$#\d(\[])|\n(?=\s*[-*+]\s)", masked):
        out.append((pos, m.start()))
        pos = m.end()
    out.append((pos, len(masked)))
    result = []
    for a, b in out:
        original = block.text[a:b]
        if original.strip():
            lead = len(original) - len(original.lstrip())
            line = block.line + block.text[: a + lead].count("\n")
            result.append(Sentence(line, original.strip(), masked[a:b]))
    return result


def has_timeframe(text: str) -> bool:
    return bool(TIMEFRAME.search(text))


def has_baseline(text: str) -> bool:
    return bool(BASELINE.search(text))


def has_evidence(text: str) -> bool:
    return bool(EVIDENCE.search(text))


def superlatives(text: str) -> List[str]:
    return [m.group(0) for m in SUPERLATIVE.finditer(text)]


def inline_quotes(block: Block) -> List[Tuple[str, int, int]]:
    """Quoted passages of 8+ words inside prose: (text, start, end)."""
    return [(m.group(1), m.start(), m.end()) for m in INLINE_QUOTE.finditer(block.text)
            if len(m.group(1).split()) >= 8]
