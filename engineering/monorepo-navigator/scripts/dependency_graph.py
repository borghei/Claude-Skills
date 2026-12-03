#!/usr/bin/env python3
"""
Dependency Graph - Mermaid diagram of internal package dependencies, with cycle detection.

Exit codes: 0 graph produced and acyclic, 1 circular dependencies found, 2 unusable input
(not a directory, no workspace config, no packages, --focus package not found).
"""

import argparse
import json
import re
import sys
from collections import deque
from typing import Dict, List, Set

from workspace import WorkspaceError, find_cycles, load_workspace


def _collect(start: str, nxt: Dict[str, Set[str]], depth: int) -> Set[str]:
    seen = {start}
    q = deque([(start, 0)])
    while q:
        cur, d = q.popleft()
        if 0 <= depth <= d:
            continue
        for n in nxt.get(cur, ()):
            if n not in seen:
                seen.add(n)
                q.append((n, d + 1))
    return seen


def build(path: str, focus, depth: int, direction: str, orientation: str, categories: bool) -> dict:
    ws = load_workspace(path)
    pk = ws.packages
    keep = set(pk)
    if focus:
        if focus not in pk:
            raise WorkspaceError(f"--focus package '{focus}' not found; known packages: {', '.join(sorted(pk))}")
        keep = {focus}
        if direction in ("deps", "both"):
            keep |= _collect(focus, {n: set(e) for n, e in ws.edges.items()}, depth)
        if direction in ("dependents", "both"):
            keep |= _collect(focus, ws.dependents, depth)

    edges = sorted((a, b) for a in keep for b in ws.edges[a] if b in keep)
    cat = {n: (pk[n]["path"].split("/")[0] if "/" in pk[n]["path"] else "root") for n in keep}
    ids: Dict[str, str] = {}
    used: Set[str] = set()
    for n in sorted(keep):
        base = re.sub(r"\W", "_", n.lstrip("@")) or "pkg"
        nid, i = base, 2
        while nid in used:
            nid, i = f"{base}_{i}", i + 1
        used.add(nid)
        ids[n] = nid
    indeg = {n: sum(1 for a, b in edges if b == n) for n in keep}
    outdeg = {n: sum(1 for a, b in edges if a == n) for n in keep}

    def node(n: str, pad: str) -> str:
        shape = f'{ids[n]}("{n}")' if outdeg[n] == 0 and indeg[n] > 0 else f'{ids[n]}["{n}"]'
        return pad + shape

    lines = [f"graph {orientation}"]
    if categories and len(set(cat.values())) > 1:
        for c in sorted(set(cat.values())):
            lines.append("    subgraph " + re.sub(r"\W", "_", c))
            lines += [node(n, "        ") for n in sorted(keep) if cat[n] == c]
            lines.append("    end")
    else:
        lines += [node(n, "    ") for n in sorted(keep)]
    lines.append("")
    lines += [f"    {ids[a]} --> {ids[b]}" for a, b in edges]
    mermaid = "\n".join(lines)

    cycles = [c for c in find_cycles(ws) if set(c) <= keep]
    findings = []
    for c in cycles:
        a, b = c[-2], c[-1]
        findings.append({
            "rule": "dependency-cycle", "severity": "fix",
            "evidence": " -> ".join(c),
            "threshold": "internal dependency graph must be acyclic (task runners cannot order a cycle)",
            "fix": f'remove "{b}" from {ws.edges[a][b]} in {pk[a]["path"]}/package.json, or extract the shared code into a new package both depend on.',
        })
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} circular dependenc{'y' if len(findings) == 1 else 'ies'}",
        "exit": 0 if not findings else 1,
        "read": {"root": str(ws.root), "workspace_tool": ws.tool, "packages_in_workspace": len(pk),
                 "packages_shown": len(keep), "edges_shown": len(edges),
                 "unreadable_package_json": len(ws.unreadable), "focus": focus},
        "findings": findings,
        "mermaid": mermaid,
        "packages": [{"name": n, "path": pk[n]["path"], "category": cat[n], "internal_deps": sorted(d for d in ws.edges[n] if d in keep),
                      "dependents": sorted(d for d in ws.dependents.get(n, ()) if d in keep)} for n in sorted(keep)],
        "warnings": ws.warnings + [f"unreadable: {u}" for u in ws.unreadable],
        "next_actions": ["break the cycle(s) above, then re-run until PASS"] if findings else [],
    }


def render_text(r: dict) -> str:
    rd = r["read"]
    L = [r["verdict"],
         f"Read: {rd['packages_in_workspace']} packages via {rd['workspace_tool']}; showing {rd['packages_shown']} packages, {rd['edges_shown']} edges"
         + (f" (focus {rd['focus']})" if rd["focus"] else "")]
    if r["findings"]:
        L.append("\nFINDINGS")
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['rule']}] {f['evidence']}", f"   rule: {f['threshold']}", f"   fix: {f['fix']}"]
    L.append("\nPACKAGE CONNECTIVITY")
    for p in r["packages"]:
        L.append(f"  {p['name']:36s} deps={len(p['internal_deps'])} dependents={len(p['dependents'])}")
    L += ["\n```mermaid", r["mermaid"], "```"]
    if r["warnings"]:
        L.append("\nWARNINGS")
        L += [f"  ! {w}" for w in r["warnings"]]
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(description="Mermaid dependency graph of internal packages, with cycle detection.",
                                epilog="Exit codes: 0 acyclic, 1 cycles found, 2 unusable input.")
    p.add_argument("path", nargs="?", default=".", help="monorepo root (default: current directory)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_output", help="alias for --format json")
    p.add_argument("--mermaid-only", action="store_true", help="print only the Mermaid source (exit code still reflects cycles)")
    p.add_argument("--orientation", choices=["TD", "LR", "BT", "RL"], default="TD")
    p.add_argument("--focus", default=None, help="package name to center the graph on")
    p.add_argument("--depth", type=int, default=-1, help="max hops from --focus (-1 unlimited)")
    p.add_argument("--direction", choices=["deps", "dependents", "both"], default="both")
    p.add_argument("--no-categories", action="store_true", help="no subgraphs per top-level folder")
    a = p.parse_args()
    try:
        r = build(a.path, a.focus, a.depth, a.direction, a.orientation, not a.no_categories)
    except WorkspaceError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    if a.json_output or a.format == "json":
        print(json.dumps(r, indent=2))
    elif a.mermaid_only:
        print(r["mermaid"])
    else:
        print(render_text(r))
    sys.exit(r["exit"])


if __name__ == "__main__":
    main()
