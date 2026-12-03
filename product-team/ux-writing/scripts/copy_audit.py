#!/usr/bin/env python3
"""
Audit interface microcopy in your own files and propose a rewrite for every finding.

Usage:
    python3 copy_audit.py checkout.html
    python3 copy_audit.py src/Settings.tsx locales/en.json --glossary glossary.json
    python3 copy_audit.py strings.yml --budget button=24 --expansion-factor 1.5 --format json

Input: one or more files. HTML, JSX/TSX/JS, Vue (static text and attributes; expressions such as
{t('key')} are dynamic and are not read), a strings JSON object, or a YAML subset (nested key: value,
lists, quoted values, | and > blocks). Format is chosen by extension, then by content.
Optional --glossary: JSON of preferred term -> list of banned variants (a "_voice" key may set
"casing": "sentence" or "title").

Checks: vague button/link labels, generic OK/Yes on destructive actions, error messages that blame the
user or give no next step, empty states with no action, glossary terms, sentence/title case and final
punctuation, strings likely to overflow after translation, placeholder used as label.

Exit codes: 0 clean, 1 findings, 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
from collections import Counter
from typing import Any, Dict, List

from uxw_cli import InputError, EXIT_EPILOG, add_format, build_report, emit, run
from uxw_extract import Doc, extract
import uxw_rules as rules
import uxw_style as style


def parse_budgets(items: List[str], base: Dict[str, int]) -> Dict[str, int]:
    out = dict(base)
    for item in items or []:
        kind, _, val = item.partition("=")
        if not val.strip().isdigit() or int(val) < 1:
            raise InputError(f"--budget expects kind=N with N a positive whole number, got {item!r}")
        out[kind.strip().lower()] = int(val)
    return out


def render(result: Dict[str, Any]) -> List[str]:
    lines = [f"Strings by kind: {result['kinds']}"]
    if result.get("case"):
        lines.append(f"Case census: {result['case']}")
    rows = [r for r in result["rewrites"] if r["after"]]
    if rows:
        lines += ["", "Rewrite sheet (paste-ready, proposals; check them against your voice):", "",
                  "| Where | Before | After |", "|---|---|---|"]
        lines += [f"| {r['where']} | {r['before'].replace('|', '/')} | {r['after'].replace('|', '/')} |" for r in rows]
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit interface microcopy: labels, errors, empty states, terms, case, overflow, placeholders.", epilog=EXIT_EPILOG)
    add_format(parser)
    parser.add_argument("files", nargs="+", help="HTML, JSX/TSX, Vue, strings JSON or YAML-lite file(s)")
    parser.add_argument("--glossary", help="JSON: preferred term -> banned variants (optional)")
    parser.add_argument("--budget", action="append", metavar="KIND=N",
                        help="slot size in characters per kind (button, link, label, placeholder, heading); repeatable")
    parser.add_argument("--expansion-factor", type=float, help="one fixed translation growth ratio, replacing the table")
    parser.add_argument("--limits", help="alternative limits JSON (default references/ux-writing-limits.json)")
    parser.add_argument("--case", choices=["sentence", "title"], help="required case for buttons, links, labels, headings")
    args = parser.parse_args()
    if args.expansion_factor is not None and args.expansion_factor <= 0:
        raise InputError("--expansion-factor must be greater than 0")

    docs: List[Doc] = [extract(f) for f in args.files]
    entries = [e for d in docs for e in d.entries]
    not_read: List[str] = []
    for d in docs:
        if d.skipped:
            not_read.append(f"{d.path}: {d.skipped} line(s) not understood as key: value")
        if d.dynamic:
            not_read.append(f"{d.path}: {d.dynamic} dynamic string(s) such as {{t('key')}} or bound attributes not read; audit the strings file too")
    findings: List[Dict[str, Any]] = []
    terms, voice = [], {}
    if args.glossary:
        terms, voice = style.load_glossary(args.glossary)
        pats = style.compile_terms(terms)
        findings += style.glossary_findings(entries, pats, args.glossary)
    else:
        not_read.append("glossary: not supplied, terminology check skipped (pass --glossary glossary.json)")
    findings += rules.vague_and_destructive(entries) + rules.errors(entries) + rules.empty_states(entries)
    for d in docs:
        findings += rules.placeholders(d)
    forced = args.case or (voice.get("casing") if voice.get("casing") in ("sentence", "title") else None)
    case_f, census = style.case_findings(entries, forced, "--case" if args.case else "glossary _voice.casing", terms)
    findings += case_f + style.punctuation_findings(entries)
    limits = style.load_limits(args.limits)
    if limits is None:
        not_read.append("references/ux-writing-limits.json: missing, overflow check skipped")
    else:
        budgets = parse_budgets(args.budget, limits.get("budgets", {}))
        findings += style.overflow_findings(entries, limits, budgets, args.expansion_factor)
    if terms:
        style.apply_to_rewrites(findings, pats)
    kinds = Counter(e.kind for e in entries)
    rewrites = [{"where": f["where"], "rule": f["rule"], "before": f["before"], "after": f["rewrite"]} for f in findings]
    result = {"kinds": ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())), "case": census, "rewrites": rewrites}
    report = build_report("copy_audit", args.files,
                          {"files": len(docs), "strings": len(entries), "formats": ", ".join(sorted({d.fmt for d in docs}))},
                          not_read, findings, result)
    return emit(report, args.format, render)


if __name__ == "__main__":
    run(main)
