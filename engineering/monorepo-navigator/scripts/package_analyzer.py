#!/usr/bin/env python3
"""
Package Analyzer - inventory a monorepo and flag dependency version drift and cycles.

Reads the workspace config and every package.json under it. Findings (exit 1):
  * the same external dependency pinned to different specifiers in different packages
  * internal dependency cycles
  * package.json files matched by the workspace globs that cannot be parsed
Orphans, leaves and roots are reported as information only.

Exit codes: 0 clean, 1 findings, 2 unusable input (not a directory, no workspace config,
unreadable root package.json, no packages).
"""

import argparse
import json
import re
import sys
from typing import Dict, List, Tuple

from workspace import WorkspaceError, find_cycles, load_workspace

SKIP_PREFIX = ("workspace:", "catalog:", "link:", "file:", "git", "http", "npm:")


def _ver_key(spec: str) -> Tuple[int, ...]:
    m = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", spec)
    return tuple(int(x or 0) for x in m.groups()) if m else (0, 0, 0)


def analyze(path: str) -> dict:
    ws = load_workspace(path)
    pk = ws.packages

    usage: Dict[str, List[Tuple[str, str, str]]] = {}   # dep -> (package, spec, section)
    for name, info in pk.items():
        for sec in ("dependencies", "devDependencies", "optionalDependencies"):
            for dep, spec in info["sections"].get(sec, {}).items():
                if dep in pk or not isinstance(spec, str) or spec.startswith(SKIP_PREFIX):
                    continue
                usage.setdefault(dep, []).append((name, spec, sec))

    shared, findings = [], []
    for dep, users in sorted(usage.items()):
        if len({u[0] for u in users}) < 2:
            continue
        specs = sorted({u[1] for u in users})
        drift = len(specs) > 1
        shared.append({"name": dep, "used_by": sorted({u[0] for u in users}), "specifiers": specs, "drift": drift})
        if drift:
            target = max(specs, key=_ver_key)
            behind = [u for u in users if u[1] != target]
            quoted = "; ".join(f'{u[0]} "{u[1]}" ({u[2]})' for u in users)
            fixes = "; ".join(f'set "{dep}": "{target}" in {pk[u[0]]["path"]}/package.json ({u[2]})' for u in behind)
            findings.append({
                "rule": "version-drift", "severity": "fix",
                "evidence": f"{dep}: {quoted}",
                "threshold": "one specifier per external dependency across the workspace (internal heuristic)",
                "fix": f"{fixes}. Highest specifier chosen; confirm the newer major is acceptable first.",
            })

    for cyc in find_cycles(ws):
        a, b = cyc[-2], cyc[-1]
        sec = ws.edges[a][b]
        findings.append({
            "rule": "dependency-cycle", "severity": "fix",
            "evidence": " -> ".join(cyc),
            "threshold": "internal dependency graph must be acyclic (task runners cannot order a cycle)",
            "fix": f'remove "{b}" from {sec} in {pk[a]["path"]}/package.json, or move the code both sides need into a new package that both depend on.',
        })

    for u in ws.unreadable:
        findings.append({
            "rule": "unreadable-package-json", "severity": "fix", "evidence": u,
            "threshold": "every package.json matched by the workspace globs must parse as JSON",
            "fix": "fix the JSON syntax in that file (or exclude its folder with a '!' glob in the workspace config).",
        })

    depended = {d for e in ws.edges.values() for d in e}
    result = {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "exit": 0 if not findings else 1,
        "read": {
            "root": str(ws.root), "workspace_tool": ws.tool, "globs": ws.globs,
            "packages": len(pk), "unreadable_package_json": len(ws.unreadable),
            "internal_dependencies": sum(len(e) for e in ws.edges.values()),
        },
        "findings": findings,
        "packages": [{
            "name": n, "path": i["path"], "version": i["version"], "private": i["private"],
            "internal_deps": sorted(ws.edges[n]),
            "external_dep_count": sum(1 for s in ("dependencies", "devDependencies", "optionalDependencies")
                                      for d in i["sections"].get(s, {}) if d not in pk),
            "scripts": i["scripts"],
        } for n, i in sorted(pk.items())],
        "shared_external_deps": shared,
        "orphan_packages": sorted(n for n in pk if n not in depended and not ws.edges[n]),
        "leaf_packages": sorted(n for n in pk if not ws.edges[n]),
        "root_packages": sorted(n for n in pk if n not in depended),
        "warnings": ws.warnings,
    }
    nxt = []
    if findings:
        nxt.append("apply the fixes above, then re-run this command until it prints PASS")
        if any(f["rule"] == "version-drift" for f in findings):
            nxt.append("pin shared versions in one place (pnpm catalog or root overrides) so drift cannot return")
    result["next_actions"] = nxt[:3]
    return result


def render_text(r: dict, only_shared: bool, only_orphans: bool) -> str:
    L = [r["verdict"]]
    rd = r["read"]
    L.append(f"Read: {rd['packages']} packages via {rd['workspace_tool']} ({', '.join(rd['globs'])}); "
             f"{rd['internal_dependencies']} internal dependencies; {rd['unreadable_package_json']} unreadable package.json")
    if only_shared:
        L.append("")
        for d in r["shared_external_deps"]:
            L.append(f"{d['name']}: {', '.join(d['specifiers'])} ({len(d['used_by'])} packages)" + (" DRIFT" if d["drift"] else ""))
        if not r["shared_external_deps"]:
            L.append("No external dependency is used by more than one package.")
        return "\n".join(L)
    if only_orphans:
        L.append("")
        L.extend(r["orphan_packages"] or ["No orphan packages."])
        return "\n".join(L)
    if r["findings"]:
        L.append("\nFINDINGS")
        for i, f in enumerate(r["findings"], 1):
            L.append(f"{i}. [{f['rule']}] {f['evidence']}")
            L.append(f"   rule: {f['threshold']}")
            L.append(f"   fix: {f['fix']}")
    L.append("\nPACKAGES")
    for p in r["packages"]:
        deps = f"  internal: {', '.join(p['internal_deps'])}" if p["internal_deps"] else ""
        L.append(f"  {p['name']}@{p['version'] or '?'}  {p['path']}  external deps: {p['external_dep_count']}{deps}")
    L.append(f"\nLeaf packages (no internal deps): {', '.join(r['leaf_packages']) or 'none'}")
    L.append(f"Root packages (nothing depends on them): {', '.join(r['root_packages']) or 'none'}")
    L.append(f"Orphans (isolated, informational): {', '.join(r['orphan_packages']) or 'none'}")
    if r["warnings"]:
        L.append("\nWARNINGS")
        L.extend(f"  ! {w}" for w in r["warnings"])
    if r["next_actions"]:
        L.append("\nNEXT")
        L.extend(f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1))
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(description="Inventory a monorepo; flag dependency version drift and cycles.",
                                epilog="Exit codes: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("path", nargs="?", default=".", help="monorepo root (default: current directory)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_output", help="alias for --format json")
    p.add_argument("--only-shared", action="store_true", help="text mode: only shared external dependencies")
    p.add_argument("--only-orphans", action="store_true", help="text mode: only orphan packages")
    a = p.parse_args()
    try:
        r = analyze(a.path)
    except WorkspaceError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    if a.json_output or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print(render_text(r, a.only_shared, a.only_orphans))
    sys.exit(r["exit"])


if __name__ == "__main__":
    main()
