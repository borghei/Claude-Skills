#!/usr/bin/env python3
"""
Proof checker for a case-study draft.

Reads your draft (markdown) and your metrics file, and checks that every number traces to a
metric, every result carries a baseline and a timeframe, every quote has a name, role, company and
an approval status, and every superlative has evidence. It never supplies proof: a claim the
metrics file cannot back is reported, with the closest real value where there is one.

Usage:
    python3 proof_checker.py draft.md --metrics metrics.json
    python3 proof_checker.py draft.md --metrics metrics.json --notes notes.md --format json

Metrics JSON: a list of {"metric", "before", "after", "unit", "period", "source"}, or an object
{"metrics": [...], "facts": [{"label", "value", "source"}]} (facts back numbers such as head count).
Optional --notes lets quotes be checked word for word against the interview notes.

Exit codes: 0 PASS, 1 findings, 2 unusable input (BLOCKED line on stderr).
"""

import argparse
import difflib
import re
import sys
from typing import Any, Dict, List, Optional

from case_cli import InputError, base_parser, build_report, clip, emit, finding, load_text, run
from case_draft import (Block, has_baseline, has_evidence, has_timeframe, inline_quotes, sentences,
                        split_blocks, strip_front_matter, superlatives)
from case_notes import ROLE_RE, Quote, classify_status, norm, parse_notes, parse_quote
from case_numbers import Metric, closest, extract_numbers, load_metrics, trace

TOOL = "proof_checker"
APPROVAL_RE = re.compile(r"<!--\s*approval:\s*(.*?)\s*-->", re.I | re.S)
RESULT_WHATS = ("before", "after", "change", "percentage change", "change in points", "ratio")
MIN_WORDS = 20


def fmt(m: Metric, value: Optional[float]) -> str:
    if value is None:
        return "MISSING"
    return f"{value:g}{m.unit}" if m.unit == "%" else f"{value:g}{(' ' + m.unit) if m.unit else ''}"


def match_notes_quote(text: str, notes_quotes: List[Quote]) -> tuple:
    target = norm(text)
    parts = [norm(p) for p in re.split(r"\.\.\.|…", text) if len(norm(p).split()) >= 3] or [target]
    best: tuple = (None, 0.0)
    for q in notes_quotes:
        source = norm(q.text)
        if all(p in source for p in parts):
            return q, "exact"
        ratio = difflib.SequenceMatcher(None, target, source).ratio()
        if ratio > best[1]:
            best = (q, ratio)
    return (best[0], "altered") if best[1] >= 0.85 else (None, "none")


def blank_results(window: str, traced: list) -> str:
    """Blank result numbers (and a unit word after them) so '18 days' is not mistaken for a timeframe."""
    for n, t in traced:
        if t and t["what"] in RESULT_WHATS or (not t and n.result_like):
            end = re.match(r"\s*(?:days?|weeks?|months?|quarters?|years?|hours?)\b", window[n.end:])
            window = window[: n.start] + " " * ((n.end + (end.end() if end else 0)) - n.start) + window[n.end + (end.end() if end else 0):]
    return window


def check_numbers(blocks: List[Block], metrics: List[Metric], facts: List[Dict[str, Any]],
                  findings: List[Dict[str, Any]], claims: List[Dict[str, Any]], used: set) -> None:
    for block in blocks:
        sents = sentences(block)
        for i, s in enumerate(sents):
            nums = extract_numbers(s.masked)
            traced = [(n, trace(n, metrics, facts)) for n in nums]
            result_nums = [(n, t) for n, t in traced
                           if (t and t["what"] in RESULT_WHATS) or (not t and n.result_like)]
            for n, t in traced:
                claims.append({"text": n.text, "line": s.line, "traced_to": t, "in_quote": block.kind == "quote"})
                if t and t["index"] is not None:
                    used.add(t["index"])
                if not t:
                    near = closest(n, metrics)
                    findings.append(finding(
                        "number-not-in-metrics", f"line {s.line}", f"{n.text} in \"{clip(s.text, 80)}\"",
                        "every number in a case study must trace to the metrics file",
                        (f"Use the file's value ({near}) instead of {n.text}, or " if near else f"Remove {n.text}, or ")
                        + "add it to the metrics file with before, after, period and source (or under facts).",
                        impact=3))
            if block.kind != "text" or not result_nums:
                continue
            window = " ".join(w.text for w in sents[max(0, i - 1): i + 2])
            wmetrics = [metrics[t["index"]] for _, t in result_nums if t and t["index"] is not None]
            m = wmetrics[0] if wmetrics else None
            wtraced = [(n, trace(n, metrics, facts)) for n in extract_numbers(window)]
            wnums = [t for _, t in wtraced if t]
            window = blank_results(window, wtraced)
            if not has_baseline(window) and not any(t["what"] == "before" for t in wnums):
                fix = (f"State the baseline: the metrics file has '{m.label}' at {fmt(m, m.before)} before; write "
                       f"'from {fmt(m, m.before)} to {fmt(m, m.after)}'." if m and m.before is not None else
                       "State what the number is measured against (the 'before' value); the metrics file has no "
                       "baseline for it, so get one from the customer or cut the claim.")
                findings.append(finding("result-no-baseline", f"line {s.line}", s.text,
                                        "a result needs the baseline it moved from", fix, impact=2))
            if not has_timeframe(window) and not any(t["what"] == "period" for t in wnums):
                fix = (f"State the timeframe: the metrics file gives period '{m.period}'; add it ('{m.period}')."
                       if m and m.period else "State the period the result covers (e.g. 'over 90 days'); the metrics "
                       "file has no period for this metric, so add it there first.")
                findings.append(finding("result-no-timeframe", f"line {s.line}", s.text,
                                        "a result needs the period it was measured over", fix, impact=2))


def check_superlatives(blocks: List[Block], metrics: List[Metric], findings: List[Dict[str, Any]]) -> None:
    full = next((m for m in metrics if m.before is not None and m.after is not None), None)
    example = (f" e.g. '{full.label}: {fmt(full, full.before)} to {fmt(full, full.after)}'" if full else "")
    for block in blocks:
        if block.kind in ("quote", "table"):
            continue  # a customer's opinion in an attributed quote is theirs to state
        for s in sentences(block):
            for phrase in superlatives(s.text):
                if not has_evidence(s.text):
                    findings.append(finding(
                        "superlative-no-evidence", f"line {s.line}", f"\"{phrase}\" in \"{clip(s.text, 80)}\"",
                        "superlatives and 'first/only/leading' claims need evidence in the same sentence; "
                        "cf. FTC Policy Statement Regarding Advertising Substantiation (1984); check current guidance",
                        f"Replace \"{phrase}\" with the measured result from the metrics file,{example}, or cite a "
                        "source in the sentence; if it is the customer's opinion, move it into an attributed quote.",
                        impact=2, heuristic=False))


def check_quotes(blocks: List[Block], text: str, notes_quotes: List[Quote],
                 findings: List[Dict[str, Any]], summary: List[Dict[str, Any]]) -> None:
    comments = [(text[: m.start()].count("\n") + 1, m.group(1)) for m in APPROVAL_RE.finditer(text)]
    items = []
    for b in blocks:
        end = b.line + b.text.count("\n")
        near = " ".join(c for line, c in comments if b.line <= line <= end + 2)
        if b.kind == "quote":
            q = parse_quote("\n".join(x.strip().lstrip(">").strip() for x in b.text.splitlines()), b.line)
            if q:
                items.append((q, near))
        elif b.kind == "text":
            for qt, a, z in inline_quotes(b):
                rest = b.text[:a] + " " + b.text[z:]
                name = bool(re.search(r"\b[A-Z][a-z]+(?: [A-Z][a-z'.-]+)+\b", rest))
                role = bool(ROLE_RE.search(rest))
                company = bool(re.search(r"\b(?:at|of)\s+[A-Z]", rest))
                line = b.line + b.text[:a].count("\n")
                items.append((Quote(qt, "x" if name else "", "x" if role else "", "x" if company else "",
                                    classify_status(near), near, line), near))
    for q, near in items:
        q.status = q.status or classify_status(near)
        where, label = f"line {q.line}", f"\"{clip(q.text, 70)}\""
        match, how = match_notes_quote(q.text, notes_quotes) if notes_quotes else (None, "n/a")
        missing = [p for p, v in (("name", q.name), ("role", q.role), ("company", q.company)) if not v]
        if missing:
            full = (f"'— {match.name}, {match.role}, {match.company}'" if match and match.name and match.role
                    and match.company else "'— Name, Role, Company'")
            findings.append(finding("quote-attribution", where, f"{label} lacks {', '.join(missing)}",
                                    "a published quote needs the speaker's name, role and company",
                                    f"Add {full} directly under the quote.", impact=2))
        if notes_quotes and how == "none":
            findings.append(finding("quote-not-in-notes", where, label,
                                    "a quote must appear in the interview notes word for word",
                                    "Replace it with a line from the notes, or get the customer's approval for the new wording and add it to the notes.",
                                    impact=3))
        elif how == "altered":
            findings.append(finding("quote-altered", where, f"{label} vs notes: \"{clip(match.text, 70)}\"",
                                    "a quote must match the notes; edits need the customer's approval",
                                    f"Restore the notes wording: \"{match.text}\"", impact=3))
        status = q.status or (match.status if match else "")
        if match and q.status and match.status and q.status != match.status:
            findings.append(finding("quote-approval-conflict", where, f"draft says {q.status}, notes say {match.status}",
                                    "approval status in the draft must match the notes",
                                    f"Set the draft to '{match.status}' or update the notes with the new approval.", impact=3))
        elif not status:
            findings.append(finding("quote-approval-missing", where, label,
                                    "every quote needs a recorded approval status (approved, pending or declined)",
                                    "Get written sign-off and record it: '<!-- approval: approved (date) -->' under the quote; "
                                    "strip these comments before publishing.", impact=3))
        elif status != "approved":
            findings.append(finding("quote-not-approved", where, f"{label}: {status}",
                                    "an unapproved quote must not ship",
                                    "Hold the quote until the customer approves, or remove it.", impact=3))
        summary.append({"line": q.line, "quote": clip(q.text, 60), "attribution_missing": missing,
                        "approval": status or "missing", "in_notes": how})


def check_tables(blocks: List[Block], findings: List[Dict[str, Any]]) -> None:
    group: List[Block] = []
    for b in blocks + [Block(0, "end", "")]:
        if b.kind == "table" and (not group or b.line == group[-1].line + 1):
            group.append(b)
            continue
        body = " ".join(g.text for g in group[2:])
        if group and re.search(r"\d", body):
            head = group[0].text.lower()
            for rule, pattern, what in (("table-no-baseline", r"before|baseline|previous|from", "a Before / baseline column"),
                                         ("table-no-timeframe", r"period|timeframe|window|over|date", "a Period column")):
                if not re.search(pattern, head):
                    findings.append(finding(rule, f"line {group[0].line}", clip(group[0].text, 90),
                                            "a results table needs the baseline and the period for each number",
                                            f"Add {what}, filled from the metrics file."))
        group = [b] if b.kind == "table" else []


def render(result: Dict[str, Any]) -> List[str]:
    lines = [f"Numbers: {result['numbers_traced']} of {result['numbers_found']} trace to the metrics file"]
    for c in result["claims"][:20]:
        t = c["traced_to"]
        lines.append(f"  line {c['line']}: {c['text']} -> " + (f"'{t['metric']}' {t['what']}" if t else "NOT IN METRICS"))
    if len(result["claims"]) > 20:
        lines.append(f"  ... {len(result['claims']) - 20} more (use --format json)")
    for q in result["quotes"]:
        lines.append(f"Quote line {q['line']}: approval {q['approval']}, "
                     + ("attribution complete" if not q["attribution_missing"] else "missing " + ", ".join(q["attribution_missing"])))
    if result["unused_metrics"]:
        lines.append("Metrics not used in the draft: " + ", ".join(result["unused_metrics"]))
    return lines


def main() -> int:
    parser: argparse.ArgumentParser = base_parser("Check a case-study draft: numbers trace to the metrics file, results carry a baseline and "
                         "timeframe, quotes are attributed and approved, superlatives have evidence.",
                         "case-study draft (markdown)", __doc__.split("Usage:")[1].split("Metrics JSON")[0].strip())
    parser.add_argument("--metrics", required=True, help="metrics JSON file (metric, before, after, unit, period, source)")
    parser.add_argument("--notes", help="interview notes markdown, to verify quotes word for word")
    args = parser.parse_args()
    raw = load_text(args.input, "draft")
    draft, _ = strip_front_matter(raw)
    words = len(re.findall(r"[A-Za-z0-9']+", re.sub(r"<!--.*?-->", " ", draft, flags=re.S)))
    if words < MIN_WORDS:
        raise InputError(f"draft {args.input} has {words} words; a case study draft needs at least {MIN_WORDS} to check")
    metrics, facts = load_metrics(args.metrics)
    notes = parse_notes(load_text(args.notes, "notes")) if args.notes else None
    blocks = split_blocks(draft)
    findings: List[Dict[str, Any]] = []
    claims: List[Dict[str, Any]] = []
    quotes: List[Dict[str, Any]] = []
    used: set = set()
    check_numbers(blocks, metrics, facts, findings, claims, used)
    check_superlatives(blocks, metrics, findings)
    check_quotes(blocks, draft, notes.quotes if notes else [], findings, quotes)
    check_tables(blocks, findings)
    for i in sorted(used):
        for rule, what in metrics[i].gaps():
            if rule not in ("metric-unnamed", "metric-no-unit"):
                findings.append(finding(rule, f"metrics file: {metrics[i].label}", f"{what} is missing or unreadable",
                                        "a metric the draft relies on needs before, after, period and source",
                                        f"Fill in {what} for '{metrics[i].label}' in the metrics file, or drop the claim.",
                                        impact=2))
    if not any(c["traced_to"] and c["traced_to"]["what"] in RESULT_WHATS for c in claims):
        findings.append(finding("no-proof", "draft", f"{words} words, no number traces to a metric",
                                "a case study states at least one measured result from the metrics file",
                                "Write the result sentences from the metrics file: 'metric from before to after over period'.",
                                impact=3))
    result = {"numbers_found": len(claims), "numbers_traced": sum(1 for c in claims if c["traced_to"]),
              "claims": claims, "quotes": quotes,
              "unused_metrics": [m.label for m in metrics if m.index not in used]}
    parsed = {"words": words, "numbers": len(claims), "quotes": len(quotes), "metrics": len(metrics),
              "notes": "read" if notes else "not given (quotes not checked against notes)"}
    return emit(build_report(TOOL, args.input, parsed, [], findings, result), args.format, render)


if __name__ == "__main__":
    run(main)
