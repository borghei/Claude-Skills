#!/usr/bin/env python3
"""
Shared input handling and report printing for the content-humanizer commands.

Not a command: imported by ai_pattern_detector.py, readability_scorer.py and content_scorer.py.
"""

import json
import re
from pathlib import Path
from typing import Dict, List, Optional

MIN_WORDS = 50
# Common English function words. Prose has many of them; code, data dumps and placeholder text have few.
FUNCTION_WORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "for", "with", "at", "by", "from",
    "is", "are", "was", "were", "be", "it", "this", "that", "you", "we", "they", "i", "he", "she",
    "not", "as", "if", "so", "do", "does", "did", "have", "has", "had", "can", "will", "your", "our",
    "their", "what", "when", "how", "which", "who", "there", "than", "then", "no", "all", "more",
}
MIN_FUNCTION_SHARE = 0.15
SEVERITY_WEIGHT = {"Critical": 3, "Medium": 2, "Minor": 1}


class InputError(Exception):
    """Unusable input: exit 2."""


def strip_markdown(text: str) -> str:
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return text


def load_text(path: str) -> str:
    """Read a prose file or raise InputError with a one-line reason."""
    fp = Path(path)
    if not fp.is_file():
        raise InputError(f"file not found: {path}")
    try:
        raw = fp.read_bytes()
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror}")
    if b"\x00" in raw:
        raise InputError(f"{path} is a binary file, not text")
    text = raw.decode("utf-8", errors="replace")
    if not text.strip():
        raise InputError(f"{path} is empty")
    tokens = strip_markdown(text).split()
    words = [t.strip(".,!?;:()\"'*_-").lower() for t in tokens
             if re.fullmatch(r"[(\"'*_]*[A-Za-z][A-Za-z'\u2019-]*[.,!?;:)\"'*_]*", t)]
    if tokens and len(words) / len(tokens) < 0.5:
        raise InputError(f"{path} does not read as prose: only {len(words)} of {len(tokens)} tokens are words "
                         f"(a table, CSV or code?)")
    if len(words) < MIN_WORDS:
        raise InputError(f"{path} has {len(words)} words; need at least {MIN_WORDS} words of prose to judge")
    share = sum(1 for w in words if w in FUNCTION_WORDS) / len(words)
    if share < MIN_FUNCTION_SHARE:
        raise InputError(f"{path} does not read as English prose ({share:.0%} common function words, "
                         f"expected at least {MIN_FUNCTION_SHARE:.0%}); is it code, data or placeholder text?")
    return text


def sentence_spans(text: str) -> List[Dict]:
    """Sentences with their character offsets."""
    out = []
    for m in re.finditer(r"[^.!?\n]+(?:[.!?]+|$)", text):
        s = m.group().strip()
        if s:
            out.append({"text": s, "start": m.start(), "end": m.end()})
    return out


def sentence_at(text: str, pos: int) -> str:
    for s in sentence_spans(text):
        if s["start"] <= pos < s["end"]:
            return s["text"]
    return text[max(0, pos - 60):pos + 60].replace("\n", " ").strip()


def quote(s: str, limit: int = 140) -> str:
    s = " ".join(s.split())
    return s if len(s) <= limit else s[: limit - 3].rstrip() + "..."


def match_case(word: str, like: str) -> str:
    return word[:1].upper() + word[1:] if like[:1].isupper() else word


def rank_actions(findings: List[Dict], limit: int = 3) -> List[str]:
    """Group findings by rule and rank by severity x count. One action per rule."""
    groups: Dict[str, List[Dict]] = {}
    for f in findings:
        groups.setdefault(f["rule"], []).append(f)
    ranked = sorted(groups.values(), key=lambda g: -(SEVERITY_WEIGHT.get(g[0].get("severity"), 1) * len(g)))
    actions = []
    for g in ranked[:limit]:
        if len(g) == 1:
            actions.append(g[0]["fix"])
        else:
            actions.append(f"Fix all {len(g)} '{g[0]['rule']}' findings above; first one: {g[0]['fix']}")
    return actions


def verdict(findings: List[Dict]) -> str:
    n = len(findings)
    return "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def emit(report: Dict, fmt: str, title: str, summary_lines: List[str], detail_lines: Optional[List[str]] = None) -> int:
    """Print a report in text or JSON. Returns the exit code (0 clean, 1 findings)."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
    else:
        p = report["parsed"]
        print(title)
        print(f"Read: {p['file']}: {p['words']} words, {p['sentences']} sentences, {p['paragraphs']} paragraphs"
              + (f"; not analysed: {p['skipped']}" if p.get("skipped") else ""))
        for line in summary_lines:
            print(f"  {line}")
        for line in detail_lines or []:
            print(line)
        if report["findings"]:
            print("\nFindings")
            for i, f in enumerate(report["findings"], 1):
                print(f"  {i}. [{f['severity']}] {f['rule']}: {f['message']}")
                if f.get("quote"):
                    print(f"     Quote: \"{f['quote']}\"")
                print(f"     Fix: {f['fix']}")
            print("\nNext actions")
            for i, a in enumerate(report["next_actions"], 1):
                print(f"  {i}. {a}")
        print(f"\n{report['verdict']}")
    return 1 if report["findings"] else 0


def parsed_counts(path: str, text: str) -> Dict:
    clean = strip_markdown(text)
    return {
        "file": path,
        "words": len(clean.split()),
        "sentences": len([s for s in sentence_spans(clean) if len(s["text"].split()) >= 3]),
        "paragraphs": len([p for p in re.split(r"\n\s*\n", clean) if p.strip()]),
    }
