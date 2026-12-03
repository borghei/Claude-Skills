#!/usr/bin/env python3
"""
customer_interview_analyzer.py - pull pain points, requests, jobs to be done, metrics and quotes out of
one interview transcript, and check the interviewer's questions for bias.

Usage:
    python3 customer_interview_analyzer.py interview.txt
    python3 customer_interview_analyzer.py interview.txt --format json     (legacy: a trailing `json`, or --json)

Input: a plain-text transcript. Label speakers at the start of a line ("Interviewer:", "Q:", "Moderator:"
for the interviewer; any other "Name:" for the participant). With labels, extraction reads only the
participant's lines and the question checks read only the interviewer's.

Findings (exit 1):
    leading       questions that suggest the answer ("Don't you think...", "How frustrating is...")
    hypothetical  questions about future behaviour ("Would you use/pay for...") instead of past behaviour
    talk_share    interviewer speaks more than 40% of the words (internal heuristic)
    no_labels     no speaker labels, so questions and answers cannot be told apart
    no_pain       no pain point found in the participant's words
Each finding quotes the line and gives a rewritten question.

Exit codes: 0 analysed with no findings, 1 findings, 2 unusable input (missing, empty, under 50 words,
not text).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

INTERVIEWER = re.compile(r"^\s*(interviewer|moderator|q|i|pm|researcher|host)\s*[:\-]\s*", re.I)
SPEAKER = re.compile(r"^\s*([A-Za-z][\w.'-]*(?: [A-Za-z][\w.'-]*){0,2})\s*:\s+")
MIN_WORDS = 50
TALK_SHARE_MAX = 0.40

PAIN = re.compile(r"\b(frustrat\w*|annoy\w*|difficult|hard to|confus\w*|slow(er|ly)?|problem\w*|issue\w*|struggl\w*|"
                  r"painful|pain|wast\w*|manual(ly)?|repetitive|tedious|time-consuming|complicated|unclear|broken|"
                  r"bug\w*|crash\w*|by hand|workaround|hate)\b", re.I)
DELIGHT = re.compile(r"\b(love|great|awesome|amazing|perfect|easy|simple|quick|fast|helpful|useful|valuable|"
                     r"saves?|efficient|convenient|intuitive)\b", re.I)
REQUEST = re.compile(r"\b(would be nice|i wish|wish (it|there|you|we)|if only|it would help|would love|i'd love|"
                     r"should (have|be|let|show)|could you add|can you add|we need|i need)\b", re.I)
JTBD = [re.compile(p, re.I) for p in (
    r"when i\s+(.+?),\s*i want to\s+(.+?)\s+so (?:that\s+)?(.+)",
    r"i need to\s+(.+?)\s+because\s+(.+)",
    r"my goal is to\s+(.+)",
    r"i'?m trying to\s+(.+)",
    r"i use \w+ to\s+(.+)",
    r"helps me\s+(.+)",
)]
METRIC = re.compile(r"\b\d+(?:\.\d+)?\s?%|\$\s?\d[\d,]*(?:\.\d+)?\b|\b\d+(?:\.\d+)?\s*(?:hours?|hrs?|minutes?|mins?|days?|weeks?|months?)\b", re.I)
COMPETITOR = re.compile(r"(?i:switched from|instead of|compared to|used to use|we tried|we use|we're using|moved to)\s+([A-Z][\w.]+)")
SEVERITY_HIGH = re.compile(r"\b(very|extremely|really|totally|completely|every (day|time|week)|always|hours)\b", re.I)

LEADING = [
    (re.compile(r"\b(don't|doesn't|wouldn't|isn't|aren't|wasn't|didn't)\s+(you|it|that|this)\b", re.I), "negative framing invites agreement"),
    (re.compile(r"\bhow (frustrating|annoying|great|helpful|useful|easy|hard|painful|bad|good)\b", re.I), "loaded adjective presumes the answer"),
    (re.compile(r"\b(do|did) you (like|love|hate|enjoy)\b", re.I), "asks for an opinion, not behaviour"),
    (re.compile(r"\bagree\b|\bright\?", re.I), "asks for agreement"),
]
HYPOTHETICAL = re.compile(r"\b(would you|will you|if we (built|added|made|offered)|how much would you pay|would it help)\b", re.I)


class InputError(Exception):
    pass


def load(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise InputError(f"file not found: {path}")
    raw = p.read_bytes()
    if b"\x00" in raw[:4096]:
        raise InputError(f"{path} is not a text transcript")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    words = len(text.split())
    if words == 0:
        raise InputError(f"{path} is empty")
    if words < MIN_WORDS:
        raise InputError(f"{path} has {words} words; a transcript needs at least {MIN_WORDS} to analyse")
    return text


def split_turns(text: str) -> tuple[list[tuple[str, str]], bool]:
    turns, labelled = [], False
    for line in text.splitlines():
        if not line.strip():
            continue
        if INTERVIEWER.match(line):
            turns.append(("interviewer", INTERVIEWER.sub("", line, count=1).strip()))
            labelled = True
        elif SPEAKER.match(line):
            turns.append(("participant", SPEAKER.sub("", line, count=1).strip()))
            labelled = True
        elif turns:
            role, prev = turns[-1]
            turns[-1] = (role, prev + " " + line.strip())
        else:
            turns.append(("participant", line.strip()))
    return turns, labelled


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 3]


def rewrite_question(q: str, kind: str) -> str:
    core = re.sub(r"[?]+$", "", q).strip()
    if re.search(r"how much would you pay", core, re.I):
        return "\"What do you spend on this today, in money or hours per month?\""
    m = re.search(r"(?:would you|will you)\s+(?:use|pay for|buy|like|want|try)\s+(.+)", core, re.I)
    if m:
        return f"\"When did you last need {m.group(1)}? What did you use, and what did it cost you?\""
    m = re.search(r"if we (?:built|added|made|offered)\s+(.+)", core, re.I)
    if m:
        return "\"Tell me about the last time this came up. What did you do?\""
    m = re.search(r"how (?:frustrating|annoying|great|helpful|useful|easy|hard|painful|bad|good)\s+(?:is|was|are|were)\s+(.+)", core, re.I)
    if m:
        return f"\"Walk me through the last time you dealt with {m.group(1)}. What happened?\""
    if re.search(r"(?:don't|doesn't|wouldn't|isn't|aren't|wasn't|didn't)\s+(?:you|it|that|this)\b", core, re.I):
        return "\"Walk me through how you handle this today. What takes the most time?\""
    m = re.search(r"(?:do|did) you (?:like|love|hate|enjoy)\s+(.+)", core, re.I)
    if m:
        return f"\"How did you use {m.group(1)} last week? What happened?\""
    return "\"Tell me about the last time that happened. What did you do next?\""


def analyse(text: str) -> dict:
    turns, labelled = split_turns(text)
    participant = " ".join(t for r, t in turns if r == "participant")
    asked = [t for r, t in turns if r == "interviewer"]
    p_sents = sentences(participant)
    words_p = len(participant.split())
    words_i = sum(len(t.split()) for t in asked)

    def pick(rx, cap=10):
        out = []
        for s in p_sents:
            m = rx.search(s)
            if m:
                out.append({"quote": s, "signal": m.group(0).lower()})
        return out[:cap]

    pains = pick(PAIN)
    for p in pains:
        p["severity"] = "high" if SEVERITY_HIGH.search(p["quote"]) else "medium"
    requests = pick(REQUEST)
    delights = pick(DELIGHT)
    jobs = []
    for s in p_sents:
        for rx in JTBD:
            m = rx.search(s)
            if m:
                jobs.append({"job": " -> ".join(g.strip(" .") for g in m.groups()), "quote": s})
                break
    pos, neg = len(DELIGHT.findall(participant)), len(PAIN.findall(participant))
    score = round((pos - neg) / (pos + neg), 2) if pos + neg else 0.0
    stop = set("that this with have from they them their there what when your about would could should which were been "
               "just like really very also into than then because where these those some more most much many only".split())
    words = [w for w in re.findall(r"[a-z]{4,}", participant.lower()) if w not in stop]
    themes = [w for w, c in Counter(words).most_common(10) if c >= 3]
    key_quotes = sorted((s for s in p_sents if 20 <= len(s) <= 220 and (PAIN.search(s) or REQUEST.search(s) or "because" in s.lower())),
                        key=lambda s: -(bool(PAIN.search(s)) * 2 + bool(REQUEST.search(s)) * 2 + ("because" in s.lower())))[:5]

    findings = []
    if not labelled:
        findings.append({"rule": "no_labels", "quote": text.strip().splitlines()[0][:80],
                         "problem": "No speaker labels: the interviewer's questions are mixed into the answers and the question checks cannot run.",
                         "fix": "Prefix every line with 'Interviewer:' or the participant's name followed by ':' and re-run."})
    for q in asked:
        for s in [x for x in sentences(q) if x.endswith("?")]:
            kind = None
            if HYPOTHETICAL.search(s):
                kind, why = "hypothetical", "asks about future behaviour, which people predict poorly"
            else:
                for rx, reason in LEADING:
                    if rx.search(s):
                        kind, why = "leading", reason
                        break
            if kind:
                findings.append({"rule": kind, "quote": s.strip(), "problem": f"Question {why}.",
                                 "fix": f"Ask instead: {rewrite_question(s.strip(), kind)}"})
    if labelled and words_p + words_i:
        share = words_i / (words_p + words_i)
        if share > TALK_SHARE_MAX:
            findings.append({"rule": "talk_share", "quote": f"interviewer {words_i} words of {words_p + words_i} ({share:.0%})",
                             "problem": f"Interviewer talks more than {TALK_SHARE_MAX:.0%} of the time (internal heuristic).",
                             "fix": "Cut each question to one sentence and follow answers with 'Tell me more about that.' before moving on."})
    if not pains:
        findings.append({"rule": "no_pain", "quote": f"{len(p_sents)} participant sentences, 0 pain signals",
                         "problem": "No pain point surfaced, so this interview cannot support a problem statement.",
                         "fix": "Next session ask: \"What was the hardest part of the last time you did this?\" and \"What did you do about it?\""})

    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "read": {"words": len(text.split()), "speaker_labels": labelled, "participant_words": words_p,
                 "interviewer_words": words_i, "questions": sum(q.count("?") for q in asked), "participant_sentences": len(p_sents)},
        "pain_points": pains, "feature_requests": requests, "delights": delights, "jobs_to_be_done": jobs[:5],
        "sentiment": {"score": score, "label": "positive" if score > 0.3 else "negative" if score < -0.3 else "neutral",
                      "positive_signals": pos, "negative_signals": neg, "method": "keyword count, internal heuristic"},
        "themes": themes, "key_quotes": key_quotes,
        "metrics_mentioned": sorted({m.group(0).strip() for m in METRIC.finditer(participant)}),
        "tools_mentioned": sorted(set(COMPETITOR.findall(participant))),
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render_text(r: dict) -> str:
    rd = r["read"]
    out = [f"{r['verdict']}  interview analysis: {rd['words']} words, {rd['participant_sentences']} participant sentences, "
           f"{rd['questions']} questions" + ("" if rd["speaker_labels"] else " (no speaker labels)")]
    s = r["sentiment"]
    out.append(f"Sentiment: {s['label']} ({s['score']}; {s['positive_signals']} positive vs {s['negative_signals']} negative keywords, {s['method']})")
    if r["pain_points"]:
        out += ["", "Pain points (participant's words):"] + [f"- [{p['severity']}] \"{p['quote']}\"" for p in r["pain_points"][:6]]
    if r["feature_requests"]:
        out += ["", "Requests:"] + [f"- \"{p['quote']}\"" for p in r["feature_requests"][:5]]
    if r["jobs_to_be_done"]:
        out += ["", "Jobs to be done:"] + [f"- {j['job']}" for j in r["jobs_to_be_done"]]
    if r["metrics_mentioned"]:
        out += ["", "Numbers mentioned: " + ", ".join(r["metrics_mentioned"])]
    if r["tools_mentioned"]:
        out.append("Tools mentioned: " + ", ".join(r["tools_mentioned"]))
    if r["themes"]:
        out.append("Repeated words (3+): " + ", ".join(r["themes"]))
    if r["findings"]:
        out += ["", "Findings:"]
        for i, f in enumerate(r["findings"], 1):
            out.append(f"{i}. [{f['rule']}] \"{f['quote']}\" {f['problem']} Fix: {f['fix']}")
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract pain points, requests, jobs to be done and quotes from an interview "
                                             "transcript, and flag leading or hypothetical questions.")
    ap.add_argument("file", help="interview transcript (.txt), speakers labelled 'Interviewer:' / 'Name:'")
    ap.add_argument("legacy_format", nargs="?", choices=["json", "text"], help=argparse.SUPPRESS)
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    args = ap.parse_args()
    fmt = "json" if (args.json or args.legacy_format == "json") else args.format
    try:
        result = analyse(load(args.file))
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2) if fmt == "json" else render_text(result))
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
