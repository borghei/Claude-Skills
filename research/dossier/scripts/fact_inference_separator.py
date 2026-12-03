#!/usr/bin/env python3
"""
fact_inference_separator.py - audit dossier statements for fact / inference /
speculation discipline.

Reads a JSON file of statements. Each finding quotes the statement, names the rule
and gives a concrete fix. Wording checks are heuristics (whole-word phrase lists),
not a verification of the facts.

Usage:
    python3 fact_inference_separator.py --input assets/sample_statements.json
    python3 fact_inference_separator.py --input assets/flawed_statements.json --format json

Input schema:
{
  "dossier_subject": "Acme Inc",
  "statements": [
    {"id": "S-001", "text": "Smith joined as CEO in March 2026.",
     "claimed_category": "fact",          # fact | inference | speculation
     "sources_count": 2,                  # or "sources": ["...", "..."]
     "explicitly_labeled": false}         # text starts "Inference:" / "Speculation:"
  ]
}

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

INFERENCE_HINTS = ["likely", "appears", "suggests", "indicates", "implies", "probably",
                   "may be", "could be", "seems"]
SPECULATION_HINTS = ["might", "may pivot", "could become", "possibly", "perhaps",
                     "rumored", "reportedly considering"]
OVERCONFIDENT_HINTS = ["certainly", "definitely", "absolutely", "without question",
                       "guarantees", "always", "never", "must"]
HEDGES = ["may", "might", "could", "possibly", "perhaps", "rumored", "reportedly"]
CATEGORIES = ("fact", "inference", "speculation")


def hits(text: str, words: list[str]) -> list[str]:
    return [w for w in words if re.search(r"\b" + re.escape(w) + r"\b", text, re.IGNORECASE)]


def quote(text: str) -> str:
    t = " ".join(text.split())
    return '"' + (t if len(t) <= 90 else t[:87] + "...") + '"'


def source_count(s: dict[str, Any]) -> int | None:
    if isinstance(s.get("sources"), list):
        return len([x for x in s["sources"] if x])
    if s.get("sources_count") is not None:
        try:
            return int(s["sources_count"])
        except (TypeError, ValueError):
            return None
    return None


def check_statement(s: dict[str, Any], idx: int) -> list[dict[str, str]]:
    sid = str(s.get("id") or f"#{idx}")
    text = str(s.get("text", "")).strip()
    claimed = str(s.get("claimed_category") or "").lower()
    out: list[dict[str, str]] = []

    def add(sev: str, rule: str, fix: str) -> None:
        out.append({"severity": sev, "statement_id": sid, "quote": quote(text),
                    "rule": rule, "fix": fix})

    if claimed not in CATEGORIES:
        add("fail", f"claimed_category {claimed!r} is missing or not one of fact/inference/speculation",
            "set claimed_category to fact, inference or speculation")
        claimed = ""
    labeled = bool(s.get("explicitly_labeled")) or bool(
        re.match(r"\s*(inference|speculation)\s*:", text, re.IGNORECASE))
    n = source_count(s)
    inf, spec, over = (hits(text, INFERENCE_HINTS), hits(text, SPECULATION_HINTS),
                       hits(text, OVERCONFIDENT_HINTS))

    if claimed == "fact":
        if not n:
            add("fail", "fact with no sources recorded" if n is None else "fact with 0 sources",
                "add at least one primary source (2 independent ones for significant claims) or reclassify as inference")
        if inf:
            add("warn", f"fact-labelled statement uses inference wording ({', '.join(inf)})",
                "state only what the source says, or reclassify as inference and prefix 'Inference:'")
    if claimed in ("inference", "speculation") and not labeled:
        add("warn", f"{claimed} is not labelled in the text",
            f"prefix the sentence with '{claimed.title()}:'")
    if claimed == "speculation" and not spec and not inf and not hits(text, HEDGES):
        add("warn", "speculation without hedging wording",
            "rephrase with 'may', 'possibly' or 'could' so it cannot be read as fact")
    if claimed in ("inference", "speculation") and over:
        add("warn", f"{claimed} uses overconfident wording ({', '.join(over)})",
            "replace with 'likely' / 'may' and name the facts it rests on")
    if claimed != "speculation" and spec:
        add("warn", f"{claimed or 'unclassified'} statement uses speculation wording ({', '.join(spec)})",
            "reclassify as speculation, or remove the hedge if a source supports it")
    return out


def audit(state: Any) -> dict[str, Any]:
    stmts = state.get("statements") if isinstance(state, dict) else state
    if not isinstance(stmts, list) or not stmts or not all(isinstance(s, dict) for s in stmts):
        raise ValueError("expected a non-empty 'statements' list of objects")
    if not any(str(s.get("text", "")).strip() for s in stmts):
        raise ValueError("no statement has any 'text'")
    findings: list[dict[str, str]] = []
    counts = {c: 0 for c in CATEGORIES}
    for i, s in enumerate(stmts, 1):
        if not str(s.get("text", "")).strip():
            findings.append({"severity": "fail", "statement_id": str(s.get("id") or f"#{i}"),
                             "quote": '""', "rule": "statement has no text", "fix": "fill in 'text' or delete the entry"})
            continue
        c = str(s.get("claimed_category") or "").lower()
        if c in counts:
            counts[c] += 1
        findings.extend(check_statement(s, i))
    subject = state.get("dossier_subject", "") if isinstance(state, dict) else ""
    return {"dossier_subject": subject, "statements_read": len(stmts), "category_counts": counts,
            "findings": findings,
            "verdict": "PASS" if not findings else f"FIX {len(findings)} issues"}


def render_text(r: dict[str, Any]) -> str:
    cc = r["category_counts"]
    lines = [f"Fact/inference audit: {r['dossier_subject'] or '(no subject)'}",
             f"Read {r['statements_read']} statements (fact {cc['fact']}, inference {cc['inference']}, "
             f"speculation {cc['speculation']})", ""]
    order = {"fail": 0, "warn": 1}
    for f in sorted(r["findings"], key=lambda f: order.get(f["severity"], 2)):
        lines += [f"[{f['severity']}] {f['statement_id']}: {f['quote']}",
                  f"  rule: {f['rule']}", f"  fix:  {f['fix']}"]
    lines += ["", r["verdict"]]
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Audit dossier statements for fact/inference/speculation discipline",
                                epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="JSON of statements (or use --input)")
    p.add_argument("--input", help="JSON of statements")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    a = p.parse_args()
    path = a.input or a.input_pos
    if not path:
        print("error: give an input JSON file", file=sys.stderr)
        return 2
    try:
        report = audit(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
        return 2
    except ValueError as e:
        print(f"error: {path}: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (a.json or a.format == "json") else render_text(report)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if report["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
