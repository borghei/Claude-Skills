#!/usr/bin/env python3
"""Lint prompt files: vague wording, reasoning scaffolds, shouted emphasis, missing output contract.

Every finding quotes the offending line (with its line number) and gives a rewrite. There is
no composite score: a number built from a fixed base could not tell nonsense from a prompt.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, unreadable, empty, too short).
Standard library only.
"""

import argparse
import json
import os
import re
import sys

MIN_WORDS = 5
TOKEN_RATIO = 1.3  # heuristic: ~1.3 tokens per whitespace-delimited English word

# (regex, rule, fix). Internal heuristics, not a published benchmark.
LINE_RULES = [
    (r"(?i)\betc\.?(?=\W|$)", "vague-etc", "Replace 'etc' with the full list of items, or state the rule that defines them."),
    (r"(?i)\bstuff\b", "vague-stuff", "Name the thing ('invoice fields', 'edge cases') instead of 'stuff'."),
    (r"(?i)\bthings\b", "vague-things", "Name the things being referred to."),
    (r"(?i)\b(maybe|somehow|probably|kind of|sort of)\b", "hedging",
     "Decide: state the instruction as a rule, or state the condition under which it applies."),
    (r"(?i)\b(basically|just)\b", "filler", "Delete the filler word."),
    (r"(?i)\b(think|reason|work) (it )?(through )?step[- ]by[- ]step\b|\blet'?s think\b|\bchain[- ]of[- ]thought\b",
     "cot-scaffold",
     "Delete it for reasoning models and raise the platform's reasoning-effort setting instead; keep it only for non-reasoning models."),
    (r"(?m)^\s*Thought:", "forced-thought-block", "Remove the forced 'Thought:' block; it adds tokens and can break the output contract."),
    (r"\b(MUST|NEVER|ALWAYS|CRITICAL|IMPORTANT)\b", "shouted-emphasis",
     "Write it in normal case and add the reason ('...because misrouted tickets wait a day longer')."),
]

OUTPUT_CONTRACT = re.compile(
    r"(?im)^#+\s*(output|format|response)\b|\b(respond|reply|answer|return|output) with\b|\boutput format\b"
    r"|\bjson\b|\bschema\b|\bformat your\b|\bstructure your\b|\breturn (a|an|the|only|one)\b|\bone (word|sentence|line)\b")
ROLE = re.compile(r"(?im)^#+\s*role\b|\byou are\b|\bact as\b|\byour role\b|\byou (triage|write|review|classify|summari[sz]e|extract)\b")
GOAL = re.compile(r"(?im)^#+\s*(goal|task|objective)\b|\byour (goal|task)\b|\bgoal:|\btask:")
CONSTRAINTS = re.compile(r"(?im)^#+\s*(constraints|rules)\b|\bmust\b|\bnever\b|\bdo not\b|\bdon't\b|\bonly\b")
EXAMPLES = re.compile(r"(?im)^#+\s*examples?\b|\bexample\s*\d*\s*[:(]|\binput\s*:")


def estimate_tokens(text):
    return max(1, int(len(text.split()) * TOKEN_RATIO + 0.5))


def count_examples(text):
    inp = len(re.findall(r"(?i)\binput\s*:", text))
    out = len(re.findall(r"(?i)\boutput\s*:", text))
    return max(min(inp, out), len(re.findall(r"(?i)\bexample\s*\d+\s*[:(]", text)))


def analyze_prompt(text, filepath="<stdin>"):
    findings = []
    for n, line in enumerate(text.splitlines(), 1):
        for pat, rule, fix in LINE_RULES:
            m = re.search(pat, line)
            if m:
                findings.append({"line": n, "rule": rule, "quote": line.strip()[:160],
                                 "match": m.group(0), "fix": fix, "severity": "fix"})
    if not OUTPUT_CONTRACT.search(text):
        findings.append({"line": None, "rule": "no-output-contract", "quote": None, "match": None,
                         "fix": 'Add an output section, e.g. `Return JSON only: {"category": "...", "priority": "p1|p2|p3"}`.',
                         "severity": "fix"})
    notes = []
    shots = count_examples(text)
    if shots == 0:
        notes.append("No examples found. Add one or two `Input:` / `Output:` pairs showing the exact output shape.")
    if not ROLE.search(text):
        notes.append("No role found. Add one line saying who the model is acting for.")
    if not GOAL.search(text):
        notes.append("No goal found. State what a correct answer achieves.")
    layers = {"role": bool(ROLE.search(text)), "goal": bool(GOAL.search(text)),
              "constraints": bool(CONSTRAINTS.search(text)), "output_contract": bool(OUTPUT_CONTRACT.search(text)),
              "examples": shots > 0}
    return {
        "file": filepath,
        "read": {"lines": len(text.splitlines()), "words": len(text.split()),
                 "token_estimate": estimate_tokens(text), "token_note": "heuristic: words x 1.3",
                 "examples_detected": shots},
        "layers": layers,
        "findings": findings,
        "notes": notes,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
    }


def format_text(r):
    out = [f"Prompt lint: {r['file']}", f"  Read: {r['read']['lines']} lines, {r['read']['words']} words, "
           f"~{r['read']['token_estimate']} tokens ({r['read']['token_note']}), {r['read']['examples_detected']} example(s)",
           "  Layers: " + ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in r["layers"].items())]
    for f in r["findings"]:
        where = f"line {f['line']}" if f["line"] else "whole prompt"
        out.append(f"  [{f['rule']}] {where}" + (f": \"{f['quote']}\"" if f["quote"] else ""))
        out.append(f"      fix: {f['fix']}")
    for n in r["notes"]:
        out.append(f"  note: {n}")
    out.append(r["verdict"])
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Lint prompt files: vague wording, CoT scaffolds, shouted emphasis, missing output contract.",
                                epilog="Exit: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("files", nargs="+", help="Prompt file(s)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    results = []
    for path in a.files:
        if not os.path.isfile(path):
            print(f"BLOCKED: file not found: {path}", file=sys.stderr)
            return 2
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"BLOCKED: cannot read {path}: {e}", file=sys.stderr)
            return 2
        if len(text.split()) < MIN_WORDS:
            print(f"BLOCKED: {path} has {len(text.split())} words; a prompt needs at least {MIN_WORDS}", file=sys.stderr)
            return 2
        results.append(analyze_prompt(text, path))
    if a.json or a.format == "json":
        print(json.dumps(results if len(results) > 1 else results[0], indent=2))
    else:
        print("\n\n".join(format_text(r) for r in results))
    return 1 if any(r["findings"] for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
