#!/usr/bin/env python3
"""
findings_brief_generator.py - build a findings brief from synthesis results and lint it.

Reads a JSON file (question, headline answer, methodology, insights, recommendations, open
questions, quote bank) and prints a paste-ready brief: one-pager, memo detail and quote
bank. It also lints the brief: claims with no evidence, "high" confidence on thin evidence,
recommendations with no owner, missing sample size. Linting never blocks the brief; the
findings follow it.

Usage:
    python3 findings_brief_generator.py --input findings.json
    python3 findings_brief_generator.py --input findings.json --section one-pager
    python3 findings_brief_generator.py --input findings.json --format json
    python3 findings_brief_generator.py --demo

Exit codes: 0 brief is complete, 1 brief written but has findings, 2 unusable input.

Input schema:
{"study_name": "...", "research_question": "...", "headline_answer": "...",
 "methodology": {"n": 8, "dates": "...", "segments": ["..."], "format": "...", "interviewer": "..."},
 "insights": [{"id": "INS-001", "statement": "...", "evidence": "6 of 8 users",
               "confidence": "high", "quote": "..."}],
 "recommendations": [{"action": "...", "owner": "...", "priority": "high"}],
 "open_questions": ["..."],
 "quote_bank": [{"quote": "...", "source": "P-007", "segment": "SMB", "theme": "..."}]}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

DEMO = {"study_name": "DEMO DATA", "research_question": "DEMO: why do trials stall?",
        "headline_answer": "DEMO: import is hidden.",
        "methodology": {"n": 8, "dates": "DEMO", "segments": ["SMB"], "format": "interviews"},
        "insights": [{"id": "D1", "statement": "DEMO: users miss import.", "evidence": "6 of 8 users", "confidence": "high"}],
        "recommendations": [{"action": "DEMO: surface import", "owner": "PM", "priority": "high"}],
        "open_questions": ["DEMO: does it hold for enterprise?"], "quote_bank": []}


class InputError(Exception):
    pass


def lint(d: dict) -> list[dict]:
    f: list[dict] = []
    m = d.get("methodology") if isinstance(d.get("methodology"), dict) else {}
    if not m.get("n"):
        f.append({"rule": "sample size missing", "quote": "methodology.n", "fix": "add methodology.n (participants or items analysed)"})
    n_total = m.get("n") if isinstance(m.get("n"), int) else None
    for i in d["insights"]:
        s = str(i.get("statement", ""))
        ev = str(i.get("evidence") or "").strip()
        if not ev:
            f.append({"rule": "insight has no evidence", "quote": s, "fix": "add evidence such as '5 of 8 interviewees'"})
            continue
        mt = re.match(r"\s*(\d+)\s*(?:of|/)\s*(\d+)", ev)
        if mt:
            k, tot = int(mt.group(1)), int(mt.group(2))
            if k > tot:
                f.append({"rule": "evidence count exceeds its total", "quote": ev, "fix": f"correct '{ev}'"})
            if n_total and tot > n_total:
                f.append({"rule": f"evidence total {tot} exceeds methodology.n={n_total}", "quote": ev, "fix": "make evidence and methodology agree"})
            if str(i.get("confidence", "")).lower() == "high" and k < 5:
                f.append({"rule": "'high' confidence on under 5 sources (heuristic)", "quote": s,
                          "fix": f"set confidence to 'medium' or 'low' for {k} of {tot}, or add sources"})
        elif str(i.get("confidence", "")).lower() == "high" and not re.search(r"\d", ev):
            f.append({"rule": "'high' confidence with no count in evidence", "quote": ev, "fix": "state how many sources, e.g. '6 of 8 users'"})
    for r in d.get("recommendations", []):
        if not str(r.get("owner") or "").strip():
            f.append({"rule": "recommendation has no owner", "quote": str(r.get("action", "")), "fix": "assign a named team or role"})
    if not d.get("recommendations"):
        f.append({"rule": "no recommendations", "quote": str(d.get("headline_answer", "")), "fix": "add at least one action that follows from the answer"})
    if not d.get("open_questions"):
        f.append({"rule": "no open questions", "quote": "open_questions", "fix": "state what this study could not answer"})
    for q in d.get("quote_bank", []):
        if not str(q.get("source") or "").strip():
            f.append({"rule": "quote has no source", "quote": str(q.get("quote", "")), "fix": "attribute to a participant id"})
    return f


def one_pager(d: dict) -> str:
    m = d.get("methodology") or {}
    L = [f"# {d['study_name']}", "", "## Question", d["research_question"], "", "## Answer", f"**{d['headline_answer']}**", "",
         "## Top insights"]
    L += [f"- **{i.get('statement','')}** (evidence: {i.get('evidence') or 'none given'}; confidence: {i.get('confidence') or 'not stated'})"
          for i in d["insights"]]
    L += ["", "## What we recommend"]
    L += [f"- {r.get('action','')} - owner: {r.get('owner') or 'unassigned'} | priority: {r.get('priority') or 'unset'}"
          for r in d.get("recommendations", [])] or ["- (none given)"]
    L += ["", "## What we don't know yet"] + [f"- {q}" for q in d.get("open_questions", [])]
    L += ["", "## Methodology",
          f"N={m.get('n') or 'not stated'}, dates: {m.get('dates') or 'not stated'}, segments: "
          f"{', '.join(m.get('segments', [])) or 'not stated'}, format: {m.get('format') or 'not stated'}"]
    return "\n".join(L)


def detail(d: dict) -> str:
    L = ["## Full findings detail"]
    for i in d["insights"]:
        L.append(f"### {i.get('id','')} - {i.get('statement','')}")
        L.append(f"_evidence: {i.get('evidence') or 'none given'} | confidence: {i.get('confidence') or 'not stated'}_")
        if i.get("quote"):
            L.append(f"\n> {i['quote']}")
        L.append("")
    return "\n".join(L)


def quote_bank(d: dict) -> str:
    L = [f"# Quote bank - {d['study_name']}", "", "| Source | Segment | Theme | Quote |", "|---|---|---|---|"]
    L += [f"| {q.get('source','')} | {q.get('segment','')} | {q.get('theme','')} | {q.get('quote','')} |" for q in d.get("quote_bank", [])]
    return "\n".join(L)


def load(a: argparse.Namespace) -> dict:
    if a.demo:
        return DEMO
    if not a.input:
        raise InputError("give --input FILE (or --demo)")
    try:
        d = json.loads(Path(a.input).read_text(encoding="utf-8"))
    except OSError as e:
        raise InputError(f"cannot read {a.input}: {e.strerror or e}")
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise InputError(f"{a.input} is not valid JSON: {e}")
    if not isinstance(d, dict):
        raise InputError("expected a JSON object")
    missing = [k for k in ("study_name", "research_question", "headline_answer") if not str(d.get(k) or "").strip()]
    if missing:
        raise InputError("missing required field(s): " + ", ".join(missing))
    if not isinstance(d.get("insights"), list) or not d["insights"] or not all(isinstance(i, dict) for i in d["insights"]):
        raise InputError("'insights' must be a non-empty list of objects")
    for k in ("recommendations", "quote_bank"):
        if k in d and (not isinstance(d[k], list) or not all(isinstance(x, dict) for x in d[k])):
            raise InputError(f"'{k}' must be a list of objects")
    if a.section == "quote-bank" and not d.get("quote_bank"):
        raise InputError("--section quote-bank needs a non-empty 'quote_bank'")
    return d


def main() -> int:
    p = argparse.ArgumentParser(description="Build and lint a research findings brief.",
                                epilog="Exit codes: 0 complete, 1 brief written with findings, 2 unusable input.")
    p.add_argument("--input", help="JSON file of findings")
    p.add_argument("--demo", action="store_true", help="run on built-in DEMO DATA")
    p.add_argument("--section", choices=["one-pager", "memo", "quote-bank", "full"], default="full")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="markdown")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the brief to this file")
    a = p.parse_args()
    try:
        d = load(a)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    body = {"one-pager": lambda: one_pager(d), "memo": lambda: one_pager(d) + "\n\n---\n\n" + detail(d),
            "quote-bank": lambda: quote_bank(d),
            "full": lambda: "\n\n---\n\n".join([one_pager(d), detail(d), quote_bank(d)])}[a.section]()
    fs = lint(d)
    verdict = f"FIX {len(fs)} issues" if fs else "PASS: brief is complete"
    if a.json or a.format == "json":
        out = json.dumps({"section": a.section, "markdown": body, "findings": fs, "verdict": verdict}, indent=2)
    else:
        tail = ["", "---", "Lint:"] + [f"- {f['rule']}\n    quote: \"{f['quote']}\"\n    fix: {f['fix']}" for f in fs]
        out = body + "\n" + ("\n".join(tail) + "\n" if fs else "") + "\n" + verdict
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if fs else 0


if __name__ == "__main__":
    sys.exit(main())
