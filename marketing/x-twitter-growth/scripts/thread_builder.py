#!/usr/bin/env python3
"""
Twitter Thread Builder

Splits your long-form draft into a numbered-ready thread (hook, body, closer)
and checks the result. All tweet text comes from your draft; the only text the
tool writes itself is a suggested hook/closer built from your title and
section headings, which it labels as suggested.

Input: text with '# Title', '## Section' or '[Section]' markers, or JSON
{"title", "hook", "cta", "sections":[{"title","content"}]}.

Exit codes: 0 thread is ready, 1 issues to fix, 2 unusable input.

Usage:
    python3 thread_builder.py draft.txt
    python3 thread_builder.py draft.txt --target-tweets 10 --style numbered --format json
"""

import argparse
import json
import re
import sys
import textwrap
from typing import Any, Dict, List

MAX = 280
MIN_CHARS = 200          # heuristic: below this there is no thread to build
HOOK_MIN, HOOK_MAX = 80, 250   # heuristic hook length window


class InputError(Exception):
    pass


def parse_text(text: str) -> Dict[str, Any]:
    title, sections = "", []
    cur = {"title": "", "content": ""}
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("# ") and not title:
            title = s[2:].strip()
            continue
        if s.startswith("## ") or re.match(r"^\[.+\]$", s):
            if cur["content"].strip():
                sections.append(cur)
            cur = {"title": s.lstrip("#").strip().strip("[]"), "content": ""}
            continue
        cur["content"] += line + "\n"
    if cur["content"].strip():
        sections.append(cur)
    if len(sections) == 1 and not sections[0]["title"]:
        paras = [p.strip() for p in re.split(r"\n\s*\n", sections[0]["content"]) if p.strip()]
        if len(paras) > 1:
            sections = [{"title": "", "content": p} for p in paras]
    return {"title": title, "sections": sections}


def load(path: str) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read().strip()
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (UnicodeDecodeError, OSError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not raw:
        raise InputError("file is empty")
    if raw.startswith("{"):
        try:
            data = json.loads(raw)
        except ValueError as e:
            raise InputError(f"invalid JSON: {e}")
        secs = data.get("sections") or []
        if not isinstance(secs, list) or not all(isinstance(s, dict) and "content" in s for s in secs):
            raise InputError('JSON needs "sections": [{"title","content"}]')
        data["sections"] = [{"title": str(s.get("title", "")), "content": str(s["content"])} for s in secs]
    else:
        data = parse_text(raw)
    body = sum(len(s["content"].strip()) for s in data["sections"])
    if body < MIN_CHARS:
        raise InputError(f"draft body is {body} characters; need at least {MIN_CHARS} to build a thread")
    return data


def cut(text: str, limit: int) -> str:
    """Trim at a sentence, else word, boundary; never mid-word."""
    if len(text) <= limit:
        return text
    sub = text[:limit]
    m = max(sub.rfind(". "), sub.rfind("? "), sub.rfind("! "))
    if m > limit * 0.5:
        return sub[:m + 1]
    return sub.rsplit(" ", 1)[0].rstrip(",;:") + "..."


def split_text(text: str, limit: int) -> List[str]:
    out, cur = [], ""
    for s in re.split(r"(?<=[.!?])\s+", text.strip()):
        s = s.strip()
        if not s:
            continue
        if len(s) > limit:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(textwrap.wrap(s, width=limit))
            continue
        t = f"{cur} {s}".strip()
        if len(t) <= limit:
            cur = t
        else:
            out.append(cur)
            cur = s
    if cur:
        out.append(cur)
    return out


def first_stat_sentence(data) -> str:
    for sec in data["sections"]:
        for s in re.split(r"(?<=[.!?])\s+", sec["content"].strip()):
            if re.search(r"\d+%|\$\d|\d+x|\d{2,}", s) and len(s) <= 160:
                return s.strip()
    return ""


def build(data, target, numbered):
    reserve = 8 if numbered else 0
    limit = MAX - reserve
    title = data.get("title", "")
    stat = first_stat_sentence(data)
    hook = data.get("hook") or ""
    hook_src = "input"
    if not hook:
        hook_src = "suggested (built from your title)"
        if title:
            hook = title
        else:
            hook = data["sections"][0]["content"].strip().split("\n")[0]
        if stat and stat not in hook:
            hook += "\n\n" + stat
        hook += "\n\nA thread:"
    thread = [{"role": "hook", "source": hook_src, "text": cut(hook, limit)}]
    for sec in data["sections"]:
        c = sec["content"].strip()
        if not c:
            continue
        if sec["title"]:
            c = f"{sec['title']}:\n\n{c}"
        for chunk in split_text(c, limit):
            thread.append({"role": "body", "source": "input", "text": chunk})
    # merge neighbours only while under target and they fit
    body = [t for t in thread[1:]]
    i = 0
    while len(body) + 2 > target and i < len(body) - 1:
        merged = body[i]["text"] + "\n\n" + body[i + 1]["text"]
        if len(merged) <= limit:
            body[i:i + 2] = [{"role": "body", "source": "input", "text": merged}]
        else:
            i += 1
    thread = [thread[0]] + body
    cta = data.get("cta") or ""
    if cta:
        thread.append({"role": "closer", "source": "input", "text": cut(cta, limit)})
    else:
        last = next((s["title"] for s in reversed(data["sections"]) if s["title"]), title or "this")
        thread.append({"role": "closer", "source": "suggested (no cta in input)",
                       "text": cut(f"Which part of {last.lower()} will you try first? Reply and I will answer. "
                                   "Repost tweet 1 if this was useful.", limit)})
    if numbered:
        n = len(thread)
        for i, t in enumerate(thread):
            t["text"] = f"{i + 1}/{n} {t['text']}"
    return thread


def suggest_hook(data) -> str:
    """A usable hook: the first sentence of the body, trimmed at a word boundary."""
    first = re.split(r"(?<=[.!?])\s+", data['sections'][0]['content'].strip())[0]
    if len(first) > 150:
        first = first[:150].rsplit(" ", 1)[0].rstrip(",;:") + "."
    stat = first_stat_sentence(data)
    if stat and stat not in first and len(first) + len(stat) < HOOK_MAX - 1:
        first = first + " " + stat
    return first


def check(thread, target, data):
    findings = []
    texts = [t["text"] for t in thread]
    hook = thread[0]["text"]
    plain_hook = re.sub(r"^\d+/\d+ ", "", hook)
    if len(plain_hook) < HOOK_MIN:
        stat = ""
        findings.append({
            "rule": "hook-too-short", "evidence": f'hook "{plain_hook}" is {len(plain_hook)} characters',
            "threshold": f"under {HOOK_MIN} characters (heuristic)",
            "fix": f'Try: "{suggest_hook(data)}"'})
    elif len(plain_hook) > HOOK_MAX:
        findings.append({
            "rule": "hook-too-long", "evidence": f'hook is {len(plain_hook)} characters: "{plain_hook[:80]}..."',
            "threshold": f"over {HOOK_MAX} characters (heuristic)",
            "fix": f'Shorten to: "{cut(plain_hook, 140)}"'})
    if not re.search(r"\d", " ".join(re.sub(r"^\d+/\d+ ", "", t) for t in texts[:-1])):
        findings.append({
            "rule": "no-number", "evidence": "no digit appears in the hook or body",
            "threshold": "at least one figure in the thread (heuristic)",
            "fix": "Put one real figure from your results into tweet 1, e.g. \"I grew X from A to B in N months.\""})
    if not any("?" in t for t in texts[1:-1]):
        findings.append({
            "rule": "no-question-in-body", "evidence": "no body tweet contains a question mark",
            "threshold": "at least one question between hook and closer (heuristic)",
            "fix": 'Append to the middle tweet: "Have you run into this? Tell me what happened."'})
    over = [(i + 1, len(t)) for i, t in enumerate(texts) if len(t) > MAX]
    for n, ln in over:
        findings.append({"rule": "tweet-over-280", "evidence": f"tweet {n} is {ln} characters",
                         "threshold": f"max {MAX}", "fix": f"Split tweet {n} at its last sentence."})
    if len(thread) > target:
        findings.append({
            "rule": "over-target-length",
            "evidence": f"thread is {len(thread)} tweets, target was {target}",
            "threshold": "thread length <= --target-tweets",
            "fix": f"Re-run with --target-tweets {len(thread)} to keep all content, or cut a section from the draft."})
    return findings


def main():
    p = argparse.ArgumentParser(description="Split a long-form draft into a thread and check it")
    p.add_argument("file", help="text or JSON draft")
    p.add_argument("--format", choices=["text", "human", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--target-tweets", type=int, default=8, help="desired thread length (default 8)")
    p.add_argument("--style", choices=["numbered", "clean"], default="clean")
    p.add_argument("--numbered", action="store_true", help="same as --style numbered")
    a = p.parse_args()
    fmt = "json" if a.json else a.format
    try:
        if a.target_tweets < 3:
            raise InputError("--target-tweets must be at least 3 (hook, one body tweet, closer)")
        data = load(a.file)
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    thread = build(data, a.target_tweets, a.numbered or a.style == "numbered")
    findings = check(thread, a.target_tweets, data)
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    actions = [f["fix"] for f in findings][:3]
    res = {"verdict": verdict, "tweets": len(thread), "thread": thread, "findings": findings,
           "next_actions": actions}
    if fmt == "json":
        print(json.dumps(res, indent=2))
    else:
        out = [f"Read {a.file}: {len(data['sections'])} sections -> {len(thread)} tweets (target {a.target_tweets})\n"]
        for i, t in enumerate(thread, 1):
            out.append(f"--- Tweet {i} [{t['role']}, {len(t['text'])}/{MAX}, {t['source']}] ---\n{t['text']}\n")
        if findings:
            out.append("Findings:")
            for i, f in enumerate(findings, 1):
                out.append(f"  {i}. {f['rule']}: {f['evidence']}\n     rule: {f['threshold']}\n     fix: {f['fix']}")
            out.append("\nNext actions:")
            for i, x in enumerate(actions, 1):
                out.append(f"  {i}. {x}")
        out.append(f"\n{verdict}")
        print("\n".join(out))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
