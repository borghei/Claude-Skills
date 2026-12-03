#!/usr/bin/env python3
"""Template Validator - check a Jira/Confluence template definition against eleven quality checks.

Usage:
    template_validator.py template.json
    template_validator.py --template template.json --format json
    template_validator.py --example          # prints the input shape

Exit codes: 0 every check passes, 1 at least one check fails, 2 unusable input
(missing file, invalid JSON, not an object, or no template fields at all).

Weights are an internal heuristic, not an external benchmark. The 12-month freshness
window is also a house rule. "has_example" and "has_dynamic_content" are author
declarations; dynamic content is additionally detected in section text.
"""

import argparse
import json
import re
import sys
from datetime import datetime

KNOWN_KEYS = {"name", "owner", "description", "sections", "version", "last_updated", "labels",
              "has_example", "has_dynamic_content"}
PLACEHOLDER = re.compile(r"\[(?!\s*[xX ]?\s*\])[^\]]+\]")  # [Something], not a [ ] checkbox
DYNAMIC = re.compile(r"\{[a-z][\w-]*(?::[^}]*)?\}|\{\{[^}]+\}\}|\bjql\b|currentUser\(\)", re.I)
EMPTY_WORDS = {"", "tbd", "todo", "n/a", "na", "-"}


class InputError(Exception):
    pass


def load_data(path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, "r", encoding="utf-8").read()
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text (binary input?)")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON ({exc})")
    if not isinstance(data, dict):
        raise InputError("template must be a JSON object")
    if not KNOWN_KEYS & set(data):
        raise InputError("no template fields found (expected name, owner, description, sections, ...); run --example")
    for key in ("name", "owner", "description", "version", "last_updated", "as_of"):
        if key in data and data[key] is not None and not isinstance(data[key], str):
            raise InputError(f"'{key}' must be a string, got {type(data[key]).__name__}")
    for key in ("has_example", "has_dynamic_content"):
        if key in data and data[key] is not None and not isinstance(data[key], bool):
            raise InputError(f"'{key}' must be true or false")
    labels = data.get("labels")
    if labels is not None and (not isinstance(labels, list) or not all(isinstance(x, str) for x in labels)):
        raise InputError("'labels' must be a list of strings")
    secs = data.get("sections")
    if secs is not None:
        if not isinstance(secs, list):
            raise InputError("'sections' must be a list of objects")
        for i, s in enumerate(secs, 1):
            if not isinstance(s, dict):
                raise InputError(f"section {i} is not an object")
            if not isinstance(s.get("title"), str) or not s["title"].strip():
                raise InputError(f"section {i} has no string 'title'")
            if "content" in s and s["content"] is not None and not isinstance(s["content"], str):
                raise InputError(f"section {i} 'content' must be a string")
    return data


def validate_template(data):
    name = str(data.get("name") or "")
    owner = str(data.get("owner") or "")
    desc = str(data.get("description") or "")
    sections = [s for s in (data.get("sections") or []) if isinstance(s, dict)]
    titles = [str(s.get("title", "?")) for s in sections]
    labels = [str(x) for x in (data.get("labels") or [])]
    checks = []

    def add(cid, weight, text, passed, detail, fix):
        checks.append({"check": cid, "weight": weight, "description": text, "passed": bool(passed),
                       "detail": detail, "fix": None if passed else fix})

    add("name", 10, "Descriptive name (more than 5 characters)", len(name.strip()) > 5, f"name = '{name}'",
        f"Set \"name\": \"{(name.strip() or 'Team') + ' Template'}\" (say what the page is for).")
    add("owner", 10, "Designated owner", owner.strip(), f"owner = '{owner}'",
        "Set \"owner\": \"<person or team that maintains it>\".")
    short = f"Use this template to <purpose>; covers {', '.join(titles[:3])}." if titles else "Use this template to <purpose>."
    add("description", 10, "Usage description (more than 20 characters)", len(desc.strip()) > 20,
        f"description = '{desc}' ({len(desc.strip())} chars)", f"Set \"description\": \"{short}\"")
    add("sections", 15, "Three or more sections", len(sections) >= 3, f"{len(sections)} section(s): {', '.join(titles) or 'none'}",
        f"Add {max(3 - len(sections), 1)} more section(s); {'a retro needs e.g. What went well / Challenges / Action items' if not sections else 'split the content into separate headed sections'}.")
    with_instr = [t for s, t in zip(sections, titles)
                  if s.get("has_instructions") is True or PLACEHOLDER.search(str(s.get("content", "")))]
    without = [t for t in titles if t not in with_instr]
    add("instructions", 15, "At least half of the sections carry inline instructions or [placeholders]",
        bool(sections) and len(with_instr) >= len(sections) / 2,
        f"{len(with_instr)}/{len(sections)} sections; missing: {', '.join(without) or 'none'}",
        "Put a bracketed prompt in each section's content, e.g. \"[What happened and why it matters]\": "
        + (", ".join(without[:3]) or "all sections") + ".")
    empties = [t for s, t in zip(sections, titles) if str(s.get("content", "")).strip().lower() in EMPTY_WORDS]
    add("content", 5, "No section is empty or 'TBD'", not empties,
        f"empty/TBD: {', '.join(empties) or 'none'}", "Replace the empty content with a prompt or example text in: " + ", ".join(empties) + ".")
    add("example", 10, "A completed example exists", data.get("has_example") is True,
        f"has_example = {data.get('has_example')!r}", "Add one filled-in page and set \"has_example\": true.")
    found = [t for s, t in zip(sections, titles) if DYNAMIC.search(str(s.get("content", "")))]
    dyn = data.get("has_dynamic_content") is True or bool(found)
    add("dynamic", 10, "Uses dynamic content (macros, dates, Jira queries)", dyn,
        f"declared = {data.get('has_dynamic_content')!r}; macros found in: {', '.join(found) or 'no section'}",
        "Add a macro such as {date} or a {jira:jql=project = KEY AND sprint in openSprints()} block, then set \"has_dynamic_content\": true.")
    ver = str(data.get("version") or "")
    add("version", 5, "Version number tracked", ver.strip(), f"version = '{ver}'", "Set \"version\": \"1.0\".")
    lu = str(data.get("last_updated") or "")
    fresh, detail, fix = False, f"last_updated = '{lu}'", None
    if not lu:
        fix = "Set \"last_updated\": \"YYYY-MM-DD\"."
        detail += " (missing)"
    else:
        try:
            upd = datetime.strptime(lu, "%Y-%m-%d")
            as_of = datetime.strptime(str(data["as_of"]), "%Y-%m-%d") if data.get("as_of") else datetime.now()
            days = (as_of - upd).days
            fresh = days <= 365
            detail += f", {days} days before {as_of:%Y-%m-%d}"
            fix = f"Review the content and set \"last_updated\": \"{as_of:%Y-%m-%d}\" (limit 365 days, internal rule)."
        except ValueError:
            fix = "last_updated must be YYYY-MM-DD."
            detail += " (not a date)"
    add("freshness", 10, "Updated within 12 months", fresh, detail, fix)
    add("labels", 5, "Categorisation labels", labels, f"labels = {labels}", "Add at least one label, e.g. \"labels\": [\"retro\"].")

    total = sum(c["weight"] for c in checks)
    earned = sum(c["weight"] for c in checks if c["passed"])
    failed = [c for c in checks if not c["passed"]]
    failed.sort(key=lambda c: -c["weight"])
    return {
        "template_name": name, "checks_passed": len(checks) - len(failed), "checks_total": len(checks),
        "score": round(earned / total * 100, 1), "score_note": "weights are an internal heuristic",
        "verdict": "PASS" if not failed else f"FIX {len(failed)} issues",
        "results": checks,
        "next_actions": [f"{c['check']}: {c['fix']}" for c in failed[:3]],
    }


def print_report(r):
    print(f"Template validation: {r['template_name'] or '(unnamed)'}")
    print("=" * 55)
    print(f"Checks: {r['checks_passed']}/{r['checks_total']} passed   weighted score {r['score']:.0f}/100 ({r['score_note']})")
    for c in r["results"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['description']}  ({c['detail']})")
        if c["fix"]:
            print(f"         fix: {c['fix']}")
    if r["next_actions"]:
        print("\nNext actions (highest weight first):")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def print_example():
    print(json.dumps({
        "name": "Sprint Retrospective Template", "owner": "Jane Smith",
        "description": "Standard template for sprint retrospective meetings.",
        "version": "2.1", "last_updated": "2026-02-15", "as_of": "2026-03-21",
        "labels": ["sprint", "retro"], "has_example": True, "has_dynamic_content": True,
        "sections": [{"title": "What Went Well", "content": "- [Positive item]", "has_instructions": True}],
    }, indent=2))


def main():
    p = argparse.ArgumentParser(description="Validate a template definition against eleven quality checks.")
    p.add_argument("input", nargs="?", help="template JSON file ('-' for stdin)")
    p.add_argument("--template", "--input", dest="template", help="template JSON file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = p.parse_args()
    if a.example:
        print_example()
        return 0
    path = a.template or a.input
    if not path:
        p.error("a template file is required (positional or --template)")
    r = validate_template(load_data(path))
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 0 if r["checks_passed"] == r["checks_total"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
