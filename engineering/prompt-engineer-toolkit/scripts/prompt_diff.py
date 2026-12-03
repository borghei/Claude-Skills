#!/usr/bin/env python3
"""Compare two prompt versions and flag changes that can regress behaviour.

Findings are line-based and quote the old text: a constraint sentence whose content no longer
appears anywhere in the new prompt, an output-format keyword that was dropped or swapped, or
fewer examples. Replacing shouted emphasis with calm wording is not a finding. Length growth is
a note, not a finding.

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, unreadable, empty).
Standard library only.
"""

import argparse
import difflib
import json
import os
import re
import sys

SECTION = re.compile(r"^(#{1,6})\s+(.+)$")
CONSTRAINT_SIGNAL = re.compile(r"(?i)\b(must|never|always|do not|don't|shall not|only|avoid|forbid\w*|prohibit\w*|at most|at least)\b")
EMPHASIS = {"must", "never", "always", "critical", "important", "not", "only", "avoid", "shall", "the", "and", "that", "you",
            "this", "with", "for", "are", "can", "any", "has", "have", "from", "into", "will", "than", "then", "when",
            "its", "your", "all", "each", "does", "dont", "don't"}
VAGUE = {"read", "skip", "anything", "everything", "stuff", "things", "properly", "correctly", "carefully", "sure", "make"}
FORMAT_TOKENS = ["json", "yaml", "xml", "markdown", "csv", "table", "schema", "bullet"]


def estimate_tokens(text):
    return max(1, int(len(text.split()) * 1.3 + 0.5))


def sentences(text):
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        for s in re.split(r"(?<=[.!?])\s+", line.strip()):
            if s.strip():
                out.append((n, s.strip()))
    return out


def content_words(s):
    return {w for w in re.findall(r"[a-z0-9']{3,}", s.lower()) if w not in EMPHASIS}


def extract_sections(text):
    secs, cur, buf = {}, "__preamble__", []
    for line in text.splitlines():
        m = SECTION.match(line.strip())
        if m:
            if buf or cur != "__preamble__":
                secs[cur] = "\n".join(buf)
            cur, buf = m.group(2).strip(), []
        else:
            buf.append(line)
    secs[cur] = "\n".join(buf)
    return secs


def constraint_lines(text):
    """Sentences that read as constraints: signal word, or a bullet under a Constraints/Rules heading."""
    out, in_c = [], False
    for n, line in enumerate(text.splitlines(), 1):
        m = SECTION.match(line.strip())
        if m:
            in_c = bool(re.match(r"(?i)(constraints|rules)\b", m.group(2).strip()))
            continue
        for s in re.split(r"(?<=[.!?])\s+", line.strip()):
            if re.match(r"(?i)(return|respond|reply|output)\b", s):
                continue  # output contract lines are covered by the format check
            if s and (CONSTRAINT_SIGNAL.search(s) or (in_c and s.startswith(("-", "*")))):
                out.append((n, s))
    return out


def check_risks(old, new):
    findings, notes = [], []
    new_sents = [content_words(s) for _, s in sentences(new)]
    for n, s in constraint_lines(old):
        words = content_words(s)
        specific = words - VAGUE
        if len(specific) < 2:  # shouted restatement of "do it carefully": nothing concrete was lost
            if re.search(r"\b(MUST|NEVER|ALWAYS|CRITICAL)\b", s):
                notes.append(f"line {n} \"{s[:100]}\" was a vague shouted instruction; dropping it is intended.")
            continue
        best = max((len(words & nw) / len(words) for nw in new_sents), default=0)
        if best < 0.5:
            findings.append({"check": "constraint_dropped", "severity": "medium", "line": n, "quote": s[:160],
                             "risk": "Safety/behaviour regression: a rule in the old prompt has no counterpart in the new one.",
                             "fix": "Restate the rule in the new prompt with its reason, or record why it was removed in the changelog."})
    old_fmt = {t for t in FORMAT_TOKENS if re.search(rf"(?i)\b{t}\b", old)}
    new_fmt = {t for t in FORMAT_TOKENS if re.search(rf"(?i)\b{t}\b", new)}
    if old_fmt and old_fmt != new_fmt:
        dropped, added = sorted(old_fmt - new_fmt), sorted(new_fmt - old_fmt)
        line = next((s for _, s in sentences(old) if re.search(rf"(?i)\b({'|'.join(old_fmt)})\b", s)), "")
        findings.append({"check": "output_format_changed", "severity": "medium", "line": None, "quote": line[:160],
                         "risk": f"Downstream parser breakage: format keywords dropped {dropped or '-'}, added {added or '-'}.",
                         "fix": "Confirm every consumer accepts the new format, or restore the old output contract line."})
    oe, ne = count_examples(old), count_examples(new)
    if oe > ne:
        findings.append({"check": "examples_removed", "severity": "medium", "line": None, "quote": f"{oe} example(s) -> {ne}",
                         "risk": "Calibration shift: fewer examples to anchor the output shape.",
                         "fix": "Keep at least the old number of Input:/Output: pairs, or re-run the eval suite and record the score."})
    ot, nt = estimate_tokens(old), estimate_tokens(new)
    if nt > ot * 1.25:
        notes.append(f"Prompt grew from ~{ot} to ~{nt} tokens (heuristic: words x 1.3); check the context budget.")
    return findings, notes


def count_examples(text):
    inp = len(re.findall(r"(?i)\binput\s*:", text))
    out = len(re.findall(r"(?i)\boutput\s*:", text))
    return max(min(inp, out), len(re.findall(r"(?i)\bexample\s*\d+\s*[:(]", text)))


def instruction_delta(old, new):
    pat = re.compile(r"(?i)\b(must|should|shall|always|never|do not|don't|avoid|ensure|require|return|assign|pick|classify|only)\b")
    o = {l.strip() for l in old.splitlines() if pat.search(l)}
    n = {l.strip() for l in new.splitlines() if pat.search(l)}
    return {"old_count": len(o), "new_count": len(n), "added": sorted(n - o)[:15], "removed": sorted(o - n)[:15]}


def diff_prompts(old_path, new_path, old, new):
    osec, nsec = extract_sections(old), extract_sections(new)
    common = set(osec) & set(nsec)
    udiff = list(difflib.unified_diff(old.splitlines(True), new.splitlines(True), "old", "new", n=3))
    findings, notes = check_risks(old, new)
    return {
        "old_file": old_path, "new_file": new_path,
        "read": {"old_words": len(old.split()), "new_words": len(new.split()),
                 "old_tokens": estimate_tokens(old), "new_tokens": estimate_tokens(new)},
        "similarity": round(difflib.SequenceMatcher(None, old, new).ratio(), 3),
        "sections": {"added": sorted(set(nsec) - set(osec)), "removed": sorted(set(osec) - set(nsec)),
                     "modified": sorted(s for s in common if osec[s].strip() != nsec[s].strip())},
        "instructions": instruction_delta(old, new),
        "findings": findings, "notes": notes,
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
        "diff_text": "".join(udiff),
    }


def format_text(r, show_diff):
    out = [f"Prompt diff: {r['old_file']} -> {r['new_file']}",
           f"  Read: {r['read']['old_words']} -> {r['read']['new_words']} words, ~{r['read']['old_tokens']} -> ~{r['read']['new_tokens']} tokens; similarity {r['similarity']:.0%}"]
    s = r["sections"]
    for k, sign in (("added", "+"), ("removed", "-"), ("modified", "~")):
        if s[k]:
            out.append(f"  Sections {k}: " + ", ".join(f"{sign} {x}" for x in s[k]))
    i = r["instructions"]
    out.append(f"  Instruction lines: {i['old_count']} -> {i['new_count']}")
    for f in r["findings"]:
        out.append(f"  [{f['check']}] ({f['severity']})" + (f" line {f['line']}" if f["line"] else "") + f": \"{f['quote']}\"")
        out.append(f"      risk: {f['risk']}")
        out.append(f"      fix: {f['fix']}")
    for n in r["notes"]:
        out.append(f"  note: {n}")
    if show_diff and r["diff_text"]:
        out.append("  Unified diff:")
        out += ["  " + l for l in r["diff_text"].splitlines()[:80]]
    out.append(r["verdict"])
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Compare two prompt versions and flag regressions (dropped constraints, format changes, fewer examples).",
                                epilog="Exit: 0 no findings, 1 findings, 2 unusable input.")
    p.add_argument("old_file")
    p.add_argument("new_file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--show-diff", action="store_true")
    a = p.parse_args()
    texts = []
    for path in (a.old_file, a.new_file):
        if not os.path.isfile(path):
            print(f"BLOCKED: file not found: {path}", file=sys.stderr)
            return 2
        try:
            with open(path, encoding="utf-8") as fh:
                t = fh.read()
        except (OSError, UnicodeDecodeError) as e:
            print(f"BLOCKED: cannot read {path}: {e}", file=sys.stderr)
            return 2
        if not t.strip():
            print(f"BLOCKED: {path} is empty", file=sys.stderr)
            return 2
        texts.append(t)
    r = diff_prompts(a.old_file, a.new_file, *texts)
    if a.json or a.format == "json":
        if not a.show_diff:
            r = {k: v for k, v in r.items() if k != "diff_text"}
        print(json.dumps(r, indent=2))
    else:
        print(format_text(r, a.show_diff))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
