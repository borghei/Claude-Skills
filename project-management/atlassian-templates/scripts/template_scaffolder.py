#!/usr/bin/env python3
"""Template Scaffolder - turn a section spec into Confluence or Jira wiki markup.

Reads a JSON spec (name, optional metadata, sections) and prints paste-ready wiki
markup for a Confluence page template or a Jira description.

Usage:
    template_scaffolder.py spec.json --target confluence
    template_scaffolder.py --spec spec.json --target jira --format json
    template_scaffolder.py spec.json --output template.txt
    template_scaffolder.py --example          # prints the spec shape

Exit codes: 0 scaffold written, 2 unusable input (missing/invalid file, no sections,
unknown section type, section without a title). The scaffolder never finds "issues",
so it never exits 1.
"""

import argparse
import json
import re
import sys

SECTION_TYPES = ("heading", "table", "task_list", "expand", "info", "warning")
DEFAULT_CONTENT = "[Add content here]"


class SpecError(Exception):
    pass


def load_data(path):
    try:
        text = sys.stdin.read() if path == "-" else open(path, "r", encoding="utf-8").read()
    except UnicodeDecodeError:
        raise SpecError(f"{path} is not UTF-8 text (binary input?)")
    except OSError as exc:
        raise SpecError(f"cannot read {path}: {exc.strerror or exc}")
    try:
        return json.loads(text)
    except ValueError as exc:
        raise SpecError(f"{path} is not valid JSON ({exc})")


def md_to_wiki(text):
    """Convert the markdown bold the example specs use into wiki bold."""
    return re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)


def check_spec(spec):
    if not isinstance(spec, dict):
        raise SpecError("spec must be a JSON object with 'name' and 'sections'")
    name = spec.get("name")
    if not isinstance(name, str) or not name.strip():
        raise SpecError("spec has no 'name'")
    sections = spec.get("sections")
    if not isinstance(sections, list) or not sections:
        raise SpecError("spec has no 'sections' (a non-empty list is required)")
    for i, s in enumerate(sections, 1):
        if not isinstance(s, dict):
            raise SpecError(f"section {i} is not an object")
        if not isinstance(s.get("title"), str) or not s["title"].strip():
            raise SpecError(f"section {i} has no 'title'")
        t = s.get("type", "heading")
        if t not in SECTION_TYPES:
            raise SpecError(f"section {i} ('{s['title']}') has unknown type '{t}'; use one of {', '.join(SECTION_TYPES)}")
        if t == "table":
            h = s.get("headers")
            if not isinstance(h, list) or not h or not all(isinstance(x, str) for x in h):
                raise SpecError(f"table section {i} ('{s['title']}') needs a non-empty 'headers' list of strings")
            if not isinstance(s.get("rows", 2), int) or s.get("rows", 2) < 1:
                raise SpecError(f"table section {i} ('{s['title']}') needs 'rows' >= 1")
        if t == "task_list":
            it = s.get("items")
            if not isinstance(it, list) or not it or not all(isinstance(x, str) for x in it):
                raise SpecError(f"task_list section {i} ('{s['title']}') needs a non-empty 'items' list of strings")
        lvl = s.get("level", 2)
        if not isinstance(lvl, int) or not 1 <= lvl <= 6:
            raise SpecError(f"section {i} ('{s['title']}') has level {lvl!r}; use 1-6")
    meta = spec.get("metadata", {})
    if not isinstance(meta, dict):
        raise SpecError("'metadata' must be an object")


def render(spec, target):
    """Return (wiki_text, defaulted_section_titles)."""
    out, defaulted = [], []
    jira = target == "jira"
    meta = spec.get("metadata", {})
    if meta and not jira:
        lines = "\n".join(f"*{k}*: {v}" for k, v in meta.items())
        out.append(f"{{panel:title={spec['name']}|borderColor=#0052cc}}\n{lines}\n{{panel}}\n")
    if spec.get("include_toc", True) and not jira:
        out.append("{toc:maxLevel=3}\n")
    for s in spec["sections"]:
        t, title, level = s.get("type", "heading"), s["title"], s.get("level", 2)
        raw = s.get("content")
        if raw is None and t in ("heading", "expand", "info", "warning"):
            defaulted.append(title)
        content = md_to_wiki(raw if raw is not None else DEFAULT_CONTENT)
        if t == "expand" and not jira:
            out.append(f"{{expand:title={title}}}\n{content}\n{{expand}}\n")
            continue
        out.append(f"h{level}. {title}\n")
        if t == "table":
            heads = s["headers"]
            out.append("|| " + " || ".join(heads) + " ||")
            cell = "[Enter value]" if not jira else " "
            out.extend("| " + " | ".join([cell] * len(heads)) + " |" for _ in range(s.get("rows", 2)))
            out.append("")
        elif t == "task_list":
            out.append("\n".join(f"* [ ] {md_to_wiki(i)}" for i in s["items"]) + "\n")
        elif t in ("info", "warning", "expand"):
            macro = "info" if t == "expand" else t
            out.append(f"{{{macro}}}\n{content}\n{{{macro}}}\n")
        else:
            out.append(content + "\n")
    return "\n".join(out), defaulted


def print_example():
    print(json.dumps({
        "name": "Sprint Retrospective",
        "include_toc": True,
        "metadata": {"Sprint": "[Sprint Number]", "Team": "[Team Name]"},
        "sections": [
            {"type": "heading", "title": "What Went Well", "level": 2, "content": "- [Positive item]"},
            {"type": "table", "title": "Improvement Ideas", "headers": ["Idea", "Votes", "Owner"], "rows": 3},
            {"type": "task_list", "title": "Action Items", "items": ["[Action] - @owner - Due: [Date]"]},
        ],
    }, indent=2))


def main():
    p = argparse.ArgumentParser(description="Generate Confluence/Jira template scaffolds from a JSON spec.")
    p.add_argument("input", nargs="?", help="spec JSON file ('-' for stdin)")
    p.add_argument("--spec", "--input", dest="spec", help="spec JSON file (same as the positional argument)")
    p.add_argument("--target", choices=["confluence", "jira"], help="markup to produce (default confluence)")
    p.add_argument("--format", choices=["text", "json", "confluence", "jira"], default="text",
                   help="text|json output; confluence|jira kept as legacy aliases for --target")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write only the scaffold markup to this file")
    p.add_argument("--example", action="store_true", help="print the spec shape and exit")
    a = p.parse_args()
    if a.example:
        print_example()
        return 0
    path = a.spec or a.input
    if not path:
        p.error("a spec file is required (positional or --spec)")
    target = a.target or (a.format if a.format in ("confluence", "jira") else "confluence")
    as_json = a.json or a.format == "json"

    spec = load_data(path)
    check_spec(spec)
    content, defaulted = render(spec, target)
    if a.output:
        try:
            with open(a.output, "w", encoding="utf-8") as f:
                f.write(content)
        except OSError as exc:
            raise SpecError(f"cannot write {a.output}: {exc.strerror or exc}")
    result = {
        "verdict": "DONE", "name": spec["name"], "target": target, "input": path,
        "sections_read": len(spec["sections"]),
        "sections_with_default_placeholder": defaulted, "content": content,
    }
    if as_json:
        print(json.dumps(result, indent=2))
        return 0
    print(f"Template scaffold: {spec['name']}  ({target}, {len(spec['sections'])} sections read from {path})")
    if defaulted:
        print(f"Note: no content given for {', '.join(defaulted)}; inserted '{DEFAULT_CONTENT}'. Replace with real guidance.")
    print("=" * 60)
    print(content)
    print(f"DONE: {len(spec['sections'])} sections scaffolded for {target}" + (f", written to {a.output}" if a.output else ""))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SpecError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
