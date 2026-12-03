#!/usr/bin/env python3
"""
Case-study scaffold builder.

Reads your customer interview notes and your metrics file and writes a case-study skeleton:
snapshot, challenge, approach, results table and quotes. Every line comes from your files. A part
the inputs do not support is written as "MISSING: ..." with the question to ask, never filled in.
A number in the notes that the metrics file cannot back is tagged UNVERIFIED NUMBER.

Usage:
    python3 case_study_scaffold.py notes.md --metrics metrics.json
    python3 case_study_scaffold.py notes.md --metrics metrics.json --output draft.md --format json

Notes: markdown with "Company:" and "Contact: Name, Role" lines, "## Challenge", "## Approach",
"## Results" headings and quotes as blockquotes. Metrics: JSON list of
{"metric", "before", "after", "unit", "period", "source"} (see references/input-formats.md).

Exit codes: 0 scaffold complete, 1 scaffold written with gaps marked MISSING (findings listed),
2 unusable input (BLOCKED line on stderr).
"""

import argparse
from pathlib import Path
from typing import Any, Dict, List

from case_cli import InputError, base_parser, build_report, emit, finding, load_text, run
from case_notes import Notes, Quote, parse_notes
from case_numbers import Metric, extract_numbers, load_metrics, trace

TOOL = "case_study_scaffold"
ASK = {
    "challenge": ("What was happening before you started? What did it cost you in time, money or customers?", "## Challenge"),
    "approach": ("What did you try first, why did you choose us, and what did the rollout look like?", "## Approach"),
    "results": ("What changed, measured against what baseline, over what period?", "## Results"),
}


def fmt_value(m: Metric, raw: Any, value: Any) -> str:
    if value is None:
        return "MISSING"
    text = str(raw).strip() if isinstance(raw, (str, int, float)) and not isinstance(raw, bool) else f"{value:g}"
    if not m.unit or m.unit.lower() in text.lower():
        return text
    return text + m.unit if m.unit == "%" else f"{text} {m.unit}"


def change_cell(m: Metric) -> str:
    if m.delta is None:
        return "MISSING"
    pct = f" ({m.pct:+.1f}%)" if m.pct is not None else " (no % change: baseline is 0)"
    unit = "" if m.unit == "%" else f" {m.unit}" if m.unit else ""
    return f"{m.delta:+g}{unit}{pct}".replace("+-", "-")


def results_table(metrics: List[Metric]) -> List[str]:
    rows = ["| Metric | Before | After | Change | Period | Source |", "|---|---|---|---|---|---|"]
    for m in metrics:
        rows.append("| " + " | ".join([
            m.name or "MISSING: metric name", fmt_value(m, m.raw["before"], m.before), fmt_value(m, m.raw["after"], m.after),
            change_cell(m), m.period or "MISSING", m.source or "MISSING"]) + " |")
    return rows


def tagged(item: str, metrics: List[Metric], facts: List[Dict[str, Any]], findings: List[Dict[str, Any]], where: str) -> str:
    bad = [n.text for n in extract_numbers(item) if not trace(n, metrics, facts)]
    for text in bad:
        findings.append(finding(
            "unverified-number", where, f"{text} in \"{item}\"",
            "a number in the story must trace to the metrics file; interview recollection is not proof",
            f"Add {text} to the metrics file with before, after, period and source, or remove it from the notes.", impact=3))
    return item + "".join(f" [UNVERIFIED NUMBER: {t} is not in the metrics file]" for t in bad)


def quote_block(q: Quote, notes: Notes, findings: List[Dict[str, Any]]) -> List[str]:
    c, where = notes.contact, f"notes line {q.line}"
    name = q.name or c["name"]
    same = not q.name or q.name == c["name"]
    role = q.role or (c["role"] if same else "")
    company = q.company or (c["company"] if same else "")
    for label, value in (("name", name), ("role", role), ("company", company)):
        if not value:
            findings.append(finding("quote-attribution", where, f"\"{q.text[:60]}\" lacks {label}",
                                    "a published quote needs the speaker's name, role and company",
                                    f"Add the speaker's {label} to the quote line in the notes: '> \"...\" - Name, Role, Company'.", impact=2))
    if not q.status:
        findings.append(finding("quote-approval-missing", where, f"\"{q.text[:60]}\"",
                                "every quote needs a recorded approval status (approved, pending or declined)",
                                "Get the customer's written sign-off and add '(approved YYYY-MM-DD)' to the quote line in the notes.", impact=3))
    elif q.status != "approved":
        findings.append(finding("quote-not-approved", where, f"\"{q.text[:60]}\": {q.status}",
                                "an unapproved quote must not ship", "Hold the quote until the customer approves it.", impact=3))
    attribution = ", ".join(v or f"MISSING: {k}" for k, v in (("name", name), ("role", role), ("company", company)))
    return [f"> \"{q.text}\"", ">", f"> — {attribution}", f"<!-- approval: {q.status_text or q.status or 'MISSING'} -->"]


def build(notes: Notes, metrics: List[Metric], facts: List[Dict[str, Any]], findings: List[Dict[str, Any]]) -> List[str]:
    f = notes.fields
    company = f.get("company", "")
    for key, label in (("company", "Company"), ("contact", "Contact")):
        if not f.get(key):
            findings.append(finding("missing-field", "notes", f"no '{label}:' line", "a case study names its customer and contact",
                                    f"Add '{label}: ...' to the notes" + (" as 'Contact: Name, Role'." if key == "contact" else "."), impact=2))
    if f.get("contact") and not notes.contact["role"]:
        findings.append(finding("missing-field", "notes", f"Contact: {f['contact']} has no role",
                                "a case study names the contact's role", "Write 'Contact: Name, Role' in the notes.", impact=2))
    for m in metrics:
        for rule, what in m.gaps():
            findings.append(finding(rule, f"metrics: {m.label}", f"{what} is missing or unreadable",
                                    "each result needs a baseline, period and source",
                                    f"Add {what} to '{m.label}' in the metrics file; until then the table shows MISSING.",
                                    impact=3 if rule in ("metric-no-baseline", "metric-no-result", "metric-no-period") else 2))
    first = next((m for m in metrics if m.name and m.before is not None and m.after is not None and m.period), None)
    head = (f"{company or 'MISSING: company'}: {first.name} from {fmt_value(first, first.raw['before'], first.before)} to "
            f"{fmt_value(first, first.raw['after'], first.after)} ({first.period})") if first else "MISSING: headline (no metric has before, after and period)"
    out = [f"# {head}", "", "## Snapshot", f"- Customer: {company or 'MISSING: company'}"]
    for key, label in (("industry", "Industry"), ("size", "Size"), ("product", "Product / use case")):
        if f.get(key):
            out.append(f"- {label}: {tagged(f[key], metrics, facts, findings, 'notes: ' + label) if key == 'size' else f[key]}")
    c = notes.contact
    out.append(f"- Contact: {c['name'] or 'MISSING: name'}, {c['role'] or 'MISSING: role'}")
    for key, title in (("challenge", "The challenge"), ("approach", "The approach")):
        out += ["", f"## {title}"]
        items = notes.sections.get(key) or []
        out += [f"- {tagged(i, metrics, facts, findings, 'notes: ' + ASK[key][1])}" for i in items]
        if not items:
            out.append(f"MISSING: no {key} in the notes. Ask: {ASK[key][0]}")
            findings.append(finding("missing-section", "notes", f"no '{ASK[key][1]}' section with content",
                                    "a case study needs the customer's own account of the " + key,
                                    f"Add a '{ASK[key][1]}' heading with their answer to: {ASK[key][0]}", impact=3))
    out += ["", "## Results", ""] + results_table(metrics)
    if notes.sections.get("results"):
        out.append("")
    for i in notes.sections.get("results") or []:
        out.append(f"- Interview note: {tagged(i, metrics, facts, findings, 'notes: ## Results')}")
    out += ["", "## In their words"]
    if notes.quotes:
        for q in notes.quotes:
            out += quote_block(q, notes, findings) + [""]
    else:
        out.append("MISSING: no quote in the notes. Ask: What would you tell a peer deciding whether to do this?")
        findings.append(finding("missing-quote", "notes", "no blockquote or ## Quotes entry",
                                "a case study needs at least one attributed customer quote",
                                "Record one quote word for word in the notes: '> \"...\" - Name, Role, Company (approved YYYY-MM-DD)'.", impact=3))
    return out


def render(result: Dict[str, Any]) -> List[str]:
    lines = ["Scaffold (paste-ready markdown; MISSING marks gaps; strip <!-- approval --> comments before publishing):", ""]
    lines += result["markdown"].rstrip().splitlines()
    if result.get("written_to"):
        lines += ["", f"Wrote {result['written_to']}"]
    return lines


def main() -> int:
    parser: argparse.ArgumentParser = base_parser("Build a case-study scaffold from interview notes and a metrics file; gaps are marked MISSING.",
                         "customer interview notes (markdown)", __doc__.split("Usage:")[1].split("Notes:")[0].strip())
    parser.add_argument("--metrics", required=True, help="metrics JSON file (metric, before, after, unit, period, source)")
    parser.add_argument("--output", help="also write the scaffold markdown to this file")
    args = parser.parse_args()
    notes = parse_notes(load_text(args.input, "notes"))
    metrics, facts = load_metrics(args.metrics)
    findings: List[Dict[str, Any]] = []
    markdown = "\n".join(build(notes, metrics, facts, findings)) + "\n"
    written = None
    if args.output:
        try:
            Path(args.output).write_text(markdown, encoding="utf-8")
        except OSError as exc:
            raise InputError(f"cannot write {args.output}: {exc}")
        written = args.output
    parsed = {"customer fields": len(notes.fields), "challenge items": len(notes.sections.get("challenge") or []),
              "approach items": len(notes.sections.get("approach") or []), "quotes": len(notes.quotes),
              "metrics": len(metrics), "facts": len(facts)}
    result = {"markdown": markdown, "written_to": written, "missing_marks": markdown.count("MISSING")}
    return emit(build_report(TOOL, args.input, parsed, [], findings, result), args.format, render)


if __name__ == "__main__":
    run(main)
