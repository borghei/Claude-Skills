#!/usr/bin/env python3
"""Space Structure Analyzer - check a Confluence page tree for depth, sprawl and bad titles.

Input: JSON export {"space": "...", "pages": [{"id": "1", "title": "...", "parent_id": null}, ...]}

Usage:
    python3 space_structure_analyzer.py assets/sample_space.json
    python3 space_structure_analyzer.py space.json --format json
    python3 space_structure_analyzer.py --example     # input shape, DEMO DATA

Exit codes: 0 no findings, 1 findings, 2 unusable input.
All thresholds are internal heuristics (not vendor limits).
"""

import argparse
import sys
from collections import Counter

from cx_common import InputError, finding, print_findings, run

MAX_DEPTH = 4       # heuristic: levels below a root page
MAX_ROOTS = 10      # heuristic
MAX_CHILDREN = 15   # heuristic
PLACEHOLDER = {"test", "untitled", "new page", "temp", "tmp", "draft", "copy", "misc", "stuff", "todo"}


def analyze(data, pages):
    ids = {}
    for i, p in enumerate(pages):
        pid = p.get("id")
        if pid in (None, ""):
            raise InputError(f'pages[{i}] ("{p["title"]}") has no "id"')
        pid = str(pid)
        if pid in ids:
            raise InputError(f'duplicate page id "{pid}"')
        ids[pid] = p
    findings = []
    children, roots = {}, []
    for p in pages:
        par = p.get("parent_id")
        par = None if par in (None, "") else str(par)
        p["_par"] = par
        if par is None:
            roots.append(p)
        elif par not in ids:
            findings.append(finding("dangling-parent", f'"{p["title"]}" has parent_id "{par}"',
                                    "parent page is not in the export; counted as a root page",
                                    f'Re-export including page "{par}" or move "{p["title"]}" under a real parent'))
            roots.append(p)
        else:
            children.setdefault(par, []).append(p)

    depth, cyclic, dist = {}, [], Counter()
    for p in pages:
        d, cur, seen = 0, p, {str(p["id"])}
        while cur["_par"] in ids:
            cur = ids[cur["_par"]]
            if str(cur["id"]) in seen:
                cyclic.append(p["title"])
                d = None
                break
            seen.add(str(cur["id"]))
            d += 1
        if d is not None:
            depth[str(p["id"])] = d
            dist[d] += 1
    for t in cyclic:
        findings.append(finding("parent-cycle", f'"{t}" is its own ancestor', "parent_id chain loops",
                                f'Set a valid parent_id for "{t}"'))
    max_depth = max(depth.values(), default=0)
    for p in pages:
        d = depth.get(str(p["id"]))
        if d is not None and d > MAX_DEPTH:
            findings.append(finding("too-deep", f'"{p["title"]}" at level {d}', "page is nested too deep to browse",
                                    f'Move "{p["title"]}" up under a level-{MAX_DEPTH - 1} parent and link to it from the old parent',
                                    f"max {MAX_DEPTH} levels below root, heuristic"))
    if len(roots) > MAX_ROOTS:
        names = ", ".join(f'"{r["title"]}"' for r in roots[:6])
        findings.append(finding("root-sprawl", f"{len(roots)} root pages: {names}{', ...' if len(roots) > 6 else ''}",
                                "too many top-level pages clutter the sidebar",
                                "Group them under 5-7 parents by team, project or topic and move each root page under one",
                                f"max {MAX_ROOTS} root pages, heuristic"))
    for pid, kids in children.items():
        if len(kids) > MAX_CHILDREN:
            findings.append(finding("wide-page", f'"{ids[pid]["title"]}" has {len(kids)} children', "long flat child list",
                                    f'Add sub-parents under "{ids[pid]["title"]}" so each holds 5-10 pages',
                                    f"max {MAX_CHILDREN} children, heuristic"))
    for p in pages:
        t = p["title"].strip()
        if t.lower() in PLACEHOLDER or (len(t) < 5 and not t.isupper()):
            findings.append(finding("weak-title", f'"{t}" (id {p["id"]})', "placeholder or too-short title is unsearchable",
                                    f'Rename "{t}" to say what the page holds, e.g. "<Parent title>: <topic>"', "min 5 chars, heuristic"))
        elif len(t) > 60:
            findings.append(finding("long-title", f'"{t[:40]}..." ({len(t)} chars)', "title is truncated in navigation",
                                    "Shorten to under 60 characters and move detail into the body", "max 60 chars, heuristic"))
    counts = Counter(p["title"].strip().lower() for p in pages)
    for low, n in counts.items():
        if n > 1:
            ids_ = ", ".join(str(p["id"]) for p in pages if p["title"].strip().lower() == low)
            findings.append(finding("duplicate-title", f'"{low}" on {n} pages (ids {ids_})', "same title on several pages",
                                    "Keep one canonical page; merge or archive the others, or rename each to say how it differs"))
    return {"space": data.get("space", "(unnamed)"), "pages_read": len(pages), "root_pages": len(roots),
            "max_depth": max_depth, "depth_distribution": {str(k): v for k, v in sorted(dist.items())},
            "findings": findings}


def render(r):
    print(f"Space structure: {r['space']}  |  pages read: {r['pages_read']}  |  root pages: {r['root_pages']}  |  max depth: {r['max_depth']}")
    for d, n in r["depth_distribution"].items():
        print(f"  level {d}: {n:>4} {'#' * min(n, 40)}")
    print()
    print_findings(r)


EXAMPLE = {"_note": "DEMO DATA: input shape only", "space": "Engineering Team", "pages": [
    {"id": "1", "title": "Overview", "parent_id": None},
    {"id": "2", "title": "Team Members", "parent_id": "1"},
    {"id": "3", "title": "test", "parent_id": None}]}

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Analyze Confluence space structure.")
    ap.add_argument("input", nargs="?", help="path to the JSON export, or - for stdin")
    ap.add_argument("--space", dest="legacy", metavar="PATH", help="same as the positional input")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--example", action="store_true", help="print the input shape (DEMO DATA) and exit")
    args = ap.parse_args()
    as_json = args.json or args.format == "json"
    sys.exit(run(args.input or args.legacy, as_json, args.example, "--space", EXAMPLE, analyze, render))
