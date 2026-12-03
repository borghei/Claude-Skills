"""Shared helpers for the confluence-expert tools: input loading, output, exit codes.

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import json
import sys


class InputError(Exception):
    """The input cannot be analysed (missing, unreadable, empty, wrong shape)."""


def load_pages(path, name):
    """Read a JSON export and return (data, pages). `pages` is a non-empty list of objects."""
    if not path:
        raise InputError(f"no input given: pass the {name} export path (or - for stdin)")
    try:
        text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not text.strip():
        raise InputError(f"{path} is empty")
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("pages"), list):
        raise InputError('expected a JSON object with a "pages" list (run with --example for the shape)')
    pages = data["pages"]
    if not pages:
        raise InputError('"pages" is empty: nothing to analyse')
    for i, pg in enumerate(pages):
        if not isinstance(pg, dict):
            raise InputError(f"pages[{i}] is not an object")
        if not isinstance(pg.get("title"), str) or not pg["title"].strip():
            raise InputError(f'pages[{i}] has no "title"')
    return data, pages


def finding(rule, quote, message, fix, threshold=None):
    f = {"rule": rule, "input": quote, "message": message, "fix": fix}
    if threshold:
        f["threshold"] = threshold
    return f


def verdict_line(result):
    n = len(result["findings"])
    return "PASS: no findings" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def next_actions(findings, limit=3):
    """Top actions: one per rule, ordered by how many findings the rule has."""
    counts, first = {}, {}
    for f in findings:
        counts[f["rule"]] = counts.get(f["rule"], 0) + 1
        first.setdefault(f["rule"], f["fix"])
    ranked = sorted(counts, key=lambda r: -counts[r])[:limit]
    return [f"{first[r]} ({counts[r]} finding{'s' if counts[r] != 1 else ''}: {r})" for r in ranked]


def print_findings(result):
    for i, f in enumerate(result["findings"], 1):
        t = f" [{f['threshold']}]" if f.get("threshold") else ""
        print(f"  {i}. {f['rule']}: {f['message']}{t}")
        print(f"     input: {f['input']}")
        print(f"     fix:   {f['fix']}")
    if result["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{verdict_line(result)}")


def run(source, as_json, show_example, flag, example, analyze, render):
    """CLI entry point: `source` is the input path, `as_json` the output mode."""
    if show_example:
        print(json.dumps(example, indent=2))
        return 0
    try:
        data, pages = load_pages(source, flag.lstrip("-"))
        result = analyze(data, pages)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    result["findings"] = result.get("findings", [])
    result["next_actions"] = next_actions(result["findings"])
    result["verdict"] = verdict_line(result)
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        render(result)
    return 1 if result["findings"] else 0
