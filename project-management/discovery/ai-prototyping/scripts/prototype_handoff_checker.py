#!/usr/bin/env python3
"""
prototype_handoff_checker.py - Gate a prototype-to-engineering handoff.

Validates that a handoff package carries what a prototype cannot: the
problem, success metrics, validated findings with evidence, a throwaway
list, testable acceptance criteria, and data / security / accessibility /
IP notes. Accepts the JSON schema in assets/handoff_complete.json or a
markdown handoff doc built from assets/handoff_template.md.

Stdlib only. Deterministic.

Usage:
    python3 prototype_handoff_checker.py --input handoff.json
    python3 prototype_handoff_checker.py --input handoff.md --strict
    python3 prototype_handoff_checker.py --input handoff.json --format json
    (--format text is the default; "markdown" is accepted as an alias)

Exit codes:
    0  handoff complete (warnings allowed unless --strict)
    1  findings: one or more blockers (or warnings under --strict)
    2  unusable input (missing file, invalid JSON, empty file, or a file with
       none of the handoff sections)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCHEMA = "pm/ai-prototyping/handoff-check/v1"
REQUIRED = {  # key -> (markdown heading keyword, why it matters)
    "problem": ("problem", "engineering must know what is being solved and for whom"),
    "success_metrics": ("metric", "without metrics nobody can tell if the build worked"),
    "validated_findings": ("finding", "the prototype's value is what it proved, not the screens"),
    "throwaway_list": ("throwaway", "unlabelled prototype code gets shipped by accident"),
    "acceptance_criteria": ("acceptance", "engineering builds to criteria, not to a demo"),
    "non_goals": ("non-goal", "prototype polish invites scope creep"),
    "data_privacy": ("privacy", "prototype tools may retain whatever data was pasted in"),
    "security": ("security", "generated code skips auth, input validation and secrets hygiene"),
    "accessibility": ("accessib", "generated UIs routinely miss keyboard, contrast and labels"),
}
OPTIONAL = {"constraints": "constraint", "risks": "risk", "ip_review": "licens",
            "prototype_link": "prototype link", "disposition": "disposition"}
SKIPPED_BY_DEFAULT = ("auth", "error", "accessib", "security", "performance", "data model")
PLACEHOLDER = re.compile(r"<(?:[A-Za-z][^<>]{2,}|\.\.\.)>")  # unfilled template text
TESTABLE = re.compile(r"\b(given|when|then|must|shall|within|at least|no more than|<|>|%|\d)",
                      re.I)


FIX = {
    "problem": "write 2-3 sentences: who, the pain, and the evidence (a number or a quote)",
    "success_metrics": "add [{\"name\": ..., \"baseline\": \"6 days\", \"target\": \"2 days\", \"window\": ...}]",
    "validated_findings": "add one finding per tested hypothesis: participants, result, threshold, status",
    "throwaway_list": "list what the prototype skipped: auth, error states, accessibility, security, performance, data model",
    "acceptance_criteria": "turn each passed task into Given/When/Then with a number",
    "non_goals": "list 2-3 things engineering must not build from the demo",
    "data_privacy": "state 'Real customer data used: yes/no' and, if yes, the written approval reference",
    "security": "state whether generated code is merged, where the repo lives, and which review applies",
    "accessibility": "state the baseline (e.g. WCAG 2.2 AA) and the known gaps",
}


def fail(msg: str) -> None:
    """Print a one-line unusable-input message and exit 2."""
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def parse_markdown(text: str) -> dict[str, Any]:
    """Map markdown H2/H3 sections onto the handoff keys by heading keyword."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^#{2,3}\s+(.*)", line)
        if m:
            current = m.group(1).strip().lower()
            sections.setdefault(current, [])
        elif current is not None and line.strip():
            sections[current].append(line.strip())
    doc: dict[str, Any] = {}
    for key, kw in {**{k: v[0] for k, v in REQUIRED.items()}, **OPTIONAL}.items():
        for head, body in sections.items():
            if kw in head and (key != "problem" or "non" not in head):
                items = [re.sub(r"^[-*]\s+(\[.\]\s+)?", "", b) for b in body
                         if not b.startswith("<!--") and not PLACEHOLDER.search(b)]
                doc[key] = items
                break
    return doc


def nonempty(v: Any) -> bool:
    """True when a field carries content."""
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return bool(v)
    return v is not None


def check(doc: dict[str, Any], from_markdown: bool) -> tuple[list[str], list[str]]:
    """Return (blockers, warnings) for a handoff document."""
    blockers: list[str] = []
    warnings: list[str] = []
    for key, (_, why) in REQUIRED.items():
        if not nonempty(doc.get(key)):
            blockers.append(f"{key} is missing or empty ({why}). Fix: {FIX[key]}")
    for key in OPTIONAL:
        if not nonempty(doc.get(key)):
            warnings.append(f"{key} is missing. Fix: add it if it applies, or write 'none' explicitly")

    prob = doc.get("problem")
    prob = " ".join(prob) if isinstance(prob, list) else str(prob or "")
    if prob and len(prob.split()) < 15:
        warnings.append(f"problem \"{prob[:60]}\" is under 15 words. Fix: name who, the pain, and the evidence")
    for i, m in enumerate(doc.get("success_metrics") or []):
        if isinstance(m, dict) and not (nonempty(m.get("baseline")) and nonempty(m.get("target"))):
            blockers.append(f"success_metrics[{i}] {json.dumps(m)[:90]} needs both a baseline and a "
                                "target. Fix: give each a number with a unit, e.g. baseline '6 days', target '2 days'")
    for i, f in enumerate(doc.get("validated_findings") or []):
        if isinstance(f, dict):
            if str(f.get("status", "")).lower() in ("open", "untested"):
                warnings.append(f"validated_findings[{i}] \"{str(f.get('hypothesis', ''))[:50]}\" is still open. "
                                "Fix: copy it into 'risks' with an owner and a date")
                continue
            if not f.get("participants"):
                blockers.append(f"validated_findings[{i}] \"{str(f.get('result', f.get('hypothesis', '')))[:70]}\" "
                                "has no participant count. Fix: record how many people were tested; "
                                "an anecdote from a demo is not a finding")
            if not nonempty(f.get("result")) or not nonempty(f.get("threshold")):
                blockers.append(f"validated_findings[{i}] \"{str(f.get('result', ''))[:70]}\" has no "
                                "result or no pre-set threshold. Fix: write 'N of M against a bar of X'")
    acs = doc.get("acceptance_criteria") or []
    untestable = [a for a in acs if isinstance(a, str) and not TESTABLE.search(a)]
    if untestable:
        warnings.append(f"{len(untestable)} acceptance criteria look untestable "
                        f"(e.g. \"{untestable[0][:60]}\"). Fix: add a Given/When/Then and a number, "
                        "e.g. 'opens in under 2 seconds on a mid-range device'")
    tl = " ".join(json.dumps(x) if not isinstance(x, str) else x
                  for x in doc.get("throwaway_list") or []).lower()
    missing = [s for s in SKIPPED_BY_DEFAULT if tl and s not in tl]
    if missing:
        warnings.append("throwaway list does not mention: " + ", ".join(missing)
                        + ". Fix: add a line for each, saying what engineering must build properly")

    dp = doc.get("data_privacy")
    if isinstance(dp, dict):
        if dp.get("real_customer_data_used") and not nonempty(dp.get("approval_ref")):
            blockers.append("real_customer_data_used is true with no approval_ref. Fix: add the written "
                            "data-owner approval reference, or delete the uploaded data and the tool's copy")
    elif from_markdown and dp:
        text = " ".join(dp)
        if re.search(r"real (customer )?data[^:]*:\s*yes", text, re.I) \
                and not re.search(r"approv\w*\s*(ref\w*)?\s*[:#]?\s*\w", text, re.I):
            blockers.append("real_customer_data_used is true with no approval_ref. Fix: add the written "
                            "data-owner approval reference, or delete the uploaded data and the tool's copy")
        elif not re.search(r"real (customer )?data[^:]*:\s*(yes|no)", text, re.I):
            warnings.append("data_privacy does not state 'Real customer data used: yes/no'. "
                            "Fix: add that line")
    disp = str(doc.get("disposition", "")).lower() if not from_markdown else \
        " ".join(doc.get("disposition") or []).lower()
    if disp and "throwaway" not in disp and "starting" not in disp:
        warnings.append(f"disposition \"{disp[:60]}\" must say 'throwaway' or 'starting point'. "
                            "Fix: state which one in a single sentence")
    return blockers, warnings


def render_markdown(res: dict[str, Any]) -> str:
    """Render the check result as markdown."""
    n = len(res["blockers"]) + (len(res["warnings"]) if res["strict"] else 0)
    verdict = "PASS" if res["passed"] else f"FIX {n} issue{'s' if n != 1 else ''}"
    out = [f"{verdict}: read {res['sections_found']} handoff sections from {res['input']}", "",
           f"# Prototype Handoff Check: {res['input']}", "",
           f"**Result:** {verdict} "
           f"({len(res['blockers'])} blockers, {len(res['warnings'])} warnings"
           f"{', strict' if res['strict'] else ''})", ""]
    if res["blockers"]:
        out += ["## Blockers", ""] + [f"- {b}" for b in res["blockers"]] + [""]
    if res["warnings"]:
        out += ["## Warnings", ""] + [f"- {w}" for w in res["warnings"]] + [""]
    if not res["passed"]:
        top = res["blockers"] + (res["warnings"] if res["strict"] else [])
        out += ["## Next actions", ""] + [f"{i}. {t}" for i, t in enumerate(top[:3], 1)] + [""]
    if res["passed"]:
        out.append("Handoff carries the problem, evidence and guardrails engineering needs.")
    return "\n".join(out) + "\n"


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(
        description="Validate a prototype-to-engineering handoff (JSON or markdown).",
        epilog="Exit codes: 0 pass, 1 findings, 2 unusable input.")
    ap.add_argument("--input", required=True, help="handoff .json or .md file")
    ap.add_argument("--strict", action="store_true", help="treat warnings as blockers")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                    help="output format (default: text; 'markdown' is an alias)")
    ap.add_argument("--json", dest="format", action="store_const", const="json",
                    help="alias for --format json")
    ap.add_argument("--output", help="write to this file instead of stdout")
    args = ap.parse_args()
    path = Path(args.input)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        fail(f"input file not found: {args.input}")
    except (OSError, UnicodeDecodeError) as exc:
        fail(f"cannot read {args.input}: {exc}")
    is_md = path.suffix.lower() in (".md", ".markdown")
    if is_md:
        doc = parse_markdown(raw)
    else:
        try:
            doc = json.loads(raw)
        except json.JSONDecodeError as exc:
            fail(f"invalid JSON in {args.input}: {exc}")
        if not isinstance(doc, dict):
            fail("top-level JSON must be an object")
    known = [k for k in list(REQUIRED) + list(OPTIONAL) if nonempty(doc.get(k))]
    if not raw.strip():
        fail(f"{args.input} is empty")
    if not known:
        fail(f"{args.input} has none of the handoff sections "
             f"({', '.join(list(REQUIRED)[:4])}, ...); "
             "start from assets/handoff_template.md")
    blockers, warnings = check(doc, is_md)
    passed = not blockers and not (args.strict and warnings)
    res = {"input": path.name, "format": "markdown" if is_md else "json", "strict": args.strict,
           "sections_found": len(known), "blockers": blockers, "warnings": warnings, "passed": passed}
    text = (json.dumps({"schema": SCHEMA, "generated_at": str(doc.get("as_of", "")),
                        "data": res}, indent=2) + "\n") if args.format == "json" \
        else render_markdown(res)
    try:
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    except OSError as exc:
        fail(f"cannot write output: {exc}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
