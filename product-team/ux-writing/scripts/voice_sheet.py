#!/usr/bin/env python3
"""
Write a terminology and voice sheet from your glossary, and check the glossary for contradictions.

Usage:
    python3 voice_sheet.py glossary.json
    python3 voice_sheet.py glossary.json --output docs/voice-sheet.md
    python3 voice_sheet.py glossary.json --format json

Input (JSON): preferred term -> banned variants, either a list or an object with optional
"definition" and "example". An optional "_voice" object adds the voice section:
    {"_voice": {"name": "...", "casing": "sentence"|"title", "person": "...", "tone": "...",
                "principles": ["..." | {"name","means","example"}], "do": ["..."], "dont": ["..."]},
     "workspace": {"avoid": ["team space"], "definition": "...", "example": "..."},
     "invoice": ["bill", "statement"]}
The same file feeds copy_audit.py --glossary. Missing sections are reported as missing, not invented.

Exit codes: 0 sheet written and glossary consistent, 1 glossary contradicts itself (the sheet is
still written), 2 unusable input (one BLOCKED line on stderr).
"""

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from uxw_cli import InputError, EXIT_EPILOG, add_format, build_report, emit, finding, read_text, run

CHECKS = [("vague-label", "Submit, Click here, Go as labels"),
          ("destructive-generic-label", "OK or Yes on a delete/discard dialog"),
          ("error-blames-user", "errors that accuse the user"),
          ("error-no-next-step", "errors with no action"),
          ("empty-state-no-action", "empty states with no button or link"),
          ("term-inconsistent", "banned variants from this sheet"),
          ("case-inconsistent / punctuation-inconsistent", "mixed sentence/title case, stray periods"),
          ("overflow-risk", "labels likely to outgrow their slot after translation"),
          ("placeholder-as-label", "inputs whose only label is the placeholder")]


def parse(raw: str, path: str) -> Tuple[Dict[str, Any], Dict[str, int]]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: line {exc.lineno} col {exc.colno}: {exc.msg}")
    if not isinstance(data, dict):
        raise InputError(f"{path} must be a JSON object of preferred term -> banned variants, got {type(data).__name__}")
    lines, cursor = {}, 0
    for key in data:
        m = re.compile(r'"%s"\s*:' % re.escape(key)).search(raw, cursor)
        if m:
            cursor = m.end()
            lines[key] = raw.count("\n", 0, m.start()) + 1
    return data, lines


def terms_of(data: Dict[str, Any], path: str) -> List[Dict[str, Any]]:
    out = []
    for key, val in data.items():
        if key.startswith("_"):
            continue
        meta = val if isinstance(val, dict) else {"avoid": val}
        avoid = meta.get("avoid", [])
        avoid = [avoid] if isinstance(avoid, str) else avoid
        if not isinstance(avoid, list) or not all(isinstance(a, str) for a in avoid):
            raise InputError(f"{path}: '{key}' must map to a list of banned variants or an object with an 'avoid' list")
        out.append({"term": key, "avoid": [a.strip() for a in avoid if a.strip()],
                    "definition": str(meta.get("definition") or "").strip(), "example": str(meta.get("example") or "").strip()})
    if not out:
        raise InputError(f"{path} has no terms (only keys starting with '_' are ignored)")
    return out


def check(terms: List[Dict[str, Any]], voice: Dict[str, Any], lines: Dict[str, int], path: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    pref = {t["term"].lower(): t["term"] for t in terms}
    owner: Dict[str, str] = {}
    seen: Dict[str, str] = {}
    for t in terms:
        where = f"{path}:{lines.get(t['term'], 1)}"
        low = t["term"].lower()
        if low in seen:
            out.append(finding("term-duplicate", where, t["term"], f'"{t["term"]}" repeats "{seen[low]}" (case-insensitive)',
                               f'Merge "{t["term"]}" into "{seen[low]}" and combine their banned variants.', 4))
        seen[low] = t["term"]
        for v in t["avoid"]:
            vl = v.lower()
            if vl == low:
                out.append(finding("variant-is-preferred", where, v, f'"{v}" is banned under its own preferred term',
                                   f'Remove "{v}" from the avoid list of "{t["term"]}".', 5))
            elif vl in pref:
                out.append(finding("variant-is-preferred", where, v,
                                   f'"{v}" is banned under "{t["term"]}" but is itself a preferred term',
                                   f'Decide which wins: remove "{v}" from "{t["term"]}", or drop the term "{pref[vl]}".', 5))
            elif vl in owner and owner[vl] != t["term"]:
                out.append(finding("variant-listed-twice", where, v,
                                   f'"{v}" is banned under both "{owner[vl]}" and "{t["term"]}", so the audit cannot say which to use',
                                   f'Keep "{v}" under one term only.', 4))
            owner.setdefault(vl, t["term"])
    cas = voice.get("casing")
    if cas is not None and cas not in ("sentence", "title"):
        out.append(finding("voice-casing-invalid", f"{path}:{lines.get('_voice', 1)}", cas,
                           '_voice.casing must be "sentence" or "title"', 'Set "casing": "sentence" (or "title").', 3))
    return out


def sheet(terms: List[Dict[str, Any]], voice: Dict[str, Any], path: str) -> str:
    name = str(voice.get("name") or Path(path).stem)
    md = [f"# {name}: terminology and voice sheet", "", f"Source: `{Path(path).name}`, {len(terms)} terms.", ""]
    if voice:
        md += ["## Voice", ""]
        for key, label in (("tone", "Tone"), ("person", "Person"), ("casing", "Case")):
            if voice.get(key):
                val = f"{voice[key].capitalize()} case for buttons, links, labels and headings." if key == "casing" else voice[key]
                md.append(f"- **{label}:** {val}")
        if voice.get("principles"):
            md += ["", "### Principles", ""]
            for p in voice["principles"]:
                if isinstance(p, dict):
                    ex = f' Example: "{p["example"]}"' if p.get("example") else ""
                    md.append(f"- **{p.get('name', 'Principle')}:** {p.get('means', '')}{ex}".rstrip())
                else:
                    md.append(f"- {p}")
        for key, head in (("do", "Do"), ("dont", "Don't")):
            if voice.get(key):
                md += ["", f"### {head}", ""] + [f"- {x}" for x in voice[key]]
        md.append("")
    md += ["## Terminology", "", "| Use | Instead of | Meaning | Example |", "|---|---|---|---|"]
    for t in sorted(terms, key=lambda x: x["term"].lower()):
        md.append(f"| {t['term']} | {', '.join(t['avoid']) or '-'} | {t['definition'] or '-'} | {t['example'] or '-'} |")
    md += ["", "## How this sheet is enforced", "",
           "Run `copy_audit.py <files> --glossary " + Path(path).name + "`. It checks:", ""]
    md += [f"- `{r}`: {d}" for r, d in CHECKS]
    return "\n".join(md) + "\n"


def render(result: Dict[str, Any]) -> List[str]:
    head = [f"Sheet written to {result['written_to']}", ""] if result["written_to"] else []
    return head + ["Terminology and voice sheet (paste-ready markdown):", "", result["sheet"].rstrip()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Write a terminology and voice sheet from a glossary JSON and check it for contradictions.", epilog=EXIT_EPILOG)
    add_format(parser)
    parser.add_argument("glossary", help="glossary JSON: preferred term -> banned variants (optional _voice object)")
    parser.add_argument("--output", help="also write the sheet (markdown) to this file")
    args = parser.parse_args()
    raw = read_text(args.glossary)
    data, lines = parse(raw, args.glossary)
    terms = terms_of(data, args.glossary)
    voice = data.get("_voice", {})
    if "_voice" in data and not isinstance(voice, dict):
        raise InputError(f"{args.glossary}: '_voice' must be an object")
    findings = check(terms, voice, lines, args.glossary)
    not_read: List[str] = []
    if not voice:
        not_read.append("_voice: not supplied, the voice section is omitted (add tone, person, casing, principles)")
    undefined = [t["term"] for t in terms if not t["definition"]]
    if undefined:
        not_read.append(f"definition: missing for {len(undefined)} term(s), left blank in the sheet: {', '.join(undefined)}")
    bare = [t["term"] for t in terms if not t["avoid"]]
    if bare:
        not_read.append(f"banned variants: none for {', '.join(bare)}, so copy_audit.py cannot enforce them")
    text = sheet(terms, voice, args.glossary)
    if args.output:
        try:
            Path(args.output).write_text(text, encoding="utf-8")
        except OSError as exc:
            raise InputError(f"cannot write {args.output}: {exc}")
    result = {"sheet": text, "terms": len(terms), "written_to": args.output}
    report = build_report("voice_sheet", [args.glossary],
                          {"terms": len(terms), "banned variants": sum(len(t["avoid"]) for t in terms),
                           "voice section": "yes" if voice else "no"}, not_read, findings, result)
    return emit(report, args.format, render)


if __name__ == "__main__":
    run(main)
