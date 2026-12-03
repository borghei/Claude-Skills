#!/usr/bin/env python3
"""
Impact Detector - which packages does a set of changed files affect?

Changed files come from --files, --ref (git diff against a ref, relative to the monorepo
root) or stdin (one path per line). Each file is mapped to its package; every package that
depends on it, directly or transitively, is affected too.

Exit codes: 0 the change is contained to the packages that own the changed files,
1 fan-out (other packages depend on a changed one, or a root config file changed) so more
than the edited packages must be re-tested, 2 unusable input (no changed files given,
bad directory, no workspace config, bad git ref).
"""

import argparse
import json
import os
import posixpath
import subprocess
import sys
from collections import deque
from typing import Dict, List, Optional, Set

from workspace import WorkspaceError, load_workspace, run_command

# Heuristic list of root-level files that change how every package builds or resolves.
ROOT_CONFIG_FILES = {
    "turbo.json", "pnpm-workspace.yaml", "lerna.json", "nx.json", "package.json",
    "tsconfig.json", "tsconfig.base.json", ".eslintrc.js", ".eslintrc.json",
    "jest.config.js", "vitest.config.ts", "pnpm-lock.yaml", "yarn.lock", "package-lock.json",
}


def norm(path: str) -> str:
    p = posixpath.normpath(path.replace("\\", "/").strip())
    return p[2:] if p.startswith("./") else p


def check_paths(files: List[str]) -> List[str]:
    """Reject empty entries and input that is clearly not a file path (JSON, prose)."""
    out = []
    for f in files:
        t = f.strip()
        if not t:
            raise WorkspaceError("empty file path given: pass real changed file paths, one per entry")
        if t[0] in "{[\"<" or not ("/" in t or "." in t):
            raise WorkspaceError(f"'{t[:40]}' does not look like a file path: pass relative paths such as packages/ui/src/index.ts")
        out.append(t)
    return out


def git_changed(root: str, ref: str) -> List[str]:
    def git(*args):
        return subprocess.run(["git", *args], capture_output=True, text=True, cwd=root, timeout=30)
    try:
        mb = git("merge-base", ref, "HEAD")
        base = mb.stdout.strip() if mb.returncode == 0 and mb.stdout.strip() else ref
        r = git("diff", "--relative", "--name-only", base)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        raise WorkspaceError(f"git unavailable: {e}")
    if r.returncode != 0:
        raise WorkspaceError(f"git diff against '{ref}' failed: {r.stderr.strip().splitlines()[0] if r.stderr.strip() else 'unknown error'}")
    return [l for l in r.stdout.splitlines() if l.strip()]


def detect(path: str, files: List[str]) -> dict:
    ws = load_workspace(path)
    pk = ws.packages
    by_path = sorted(((i["path"], n) for n, i in pk.items()), key=lambda x: -len(x[0]))
    direct: Dict[str, List[str]] = {}
    outside: List[str] = []
    root_cfg: List[str] = []
    for f in files:
        nf = norm(f)
        owner = next((n for p, n in by_path if p != "." and (nf == p or nf.startswith(p + "/"))), None)
        if owner:
            direct.setdefault(owner, []).append(nf)
            continue
        if "/" not in nf and nf in ROOT_CONFIG_FILES or nf.startswith(".github/"):
            root_cfg.append(nf)
        else:
            outside.append(nf)

    # BFS over dependents, remembering the first chain found for each package.
    chains: Dict[str, List[str]] = {}
    for src in sorted(direct):
        q = deque([[src]])
        seen = {src}
        while q:
            chain = q.popleft()
            for dep in sorted(ws.dependents.get(chain[-1], ())):
                if dep not in seen:
                    seen.add(dep)
                    q.append(chain + [dep])
                    if dep not in direct and dep not in chains:
                        chains[dep] = chain + [dep]
    transitive = sorted(chains)
    affected = sorted(set(direct) | set(transitive)) if not root_cfg else sorted(pk)
    unaffected = sorted(set(pk) - set(affected))

    findings = []
    for t in transitive:
        src = chains[t][0]
        findings.append({
            "rule": "dependent-affected", "severity": "fix",
            "evidence": f"{t} depends on changed {src} (via {' -> '.join(chains[t])}); changed: {', '.join(direct[src][:3])}",
            "threshold": "a package is affected when any package it depends on, directly or transitively, changes",
            "fix": f"run this package's checks too: {run_command(ws, [t])}",
        })
    for rc in root_cfg:
        findings.append({
            "rule": "root-config-changed", "severity": "fix",
            "evidence": rc,
            "threshold": "root config and lockfile edits affect every package (heuristic file list)",
            "fix": f"run the checks for the whole workspace: {run_command(ws, sorted(pk))}",
        })
    n = len(findings)
    return {
        "verdict": "PASS" if not n else f"FIX {n} package{'s need' if n != 1 else ' needs'} re-testing beyond the edited ones"
        if not root_cfg else "FIX root config changed: re-test all packages",
        "exit": 0 if not n else 1,
        "read": {"root": str(ws.root), "workspace_tool": ws.tool, "packages": len(pk), "changed_files": len(files),
                 "files_in_packages": sum(len(v) for v in direct.values()), "files_in_root_config": len(root_cfg),
                 "files_outside_any_package": len(outside), "unreadable_package_json": len(ws.unreadable)},
        "directly_affected": sorted(direct),
        "transitively_affected": transitive,
        "total_affected": affected,
        "unaffected": unaffected,
        "impact_chains": chains,
        "outside_any_package": outside,
        "findings": findings,
        "run_command": run_command(ws, affected),
        "warnings": ws.warnings + [f"unreadable: {u}" for u in ws.unreadable],
        "next_actions": ([f"run: {run_command(ws, affected)}"] if affected else []),
    }


def render_text(r: dict) -> str:
    rd = r["read"]
    L = [r["verdict"],
         f"Read: {rd['changed_files']} changed files ({rd['files_in_packages']} in packages, {rd['files_in_root_config']} root config, "
         f"{rd['files_outside_any_package']} outside any package) against {rd['packages']} packages ({rd['workspace_tool']})",
         f"Affected {len(r['total_affected'])} of {rd['packages']} packages"]
    L.append("\nDIRECTLY CHANGED: " + (", ".join(r["directly_affected"]) or "none"))
    if r["findings"]:
        L.append("\nFINDINGS")
        for i, f in enumerate(r["findings"], 1):
            L += [f"{i}. [{f['rule']}] {f['evidence']}", f"   rule: {f['threshold']}", f"   fix: {f['fix']}"]
    L.append("\nUNAFFECTED: " + (", ".join(r["unaffected"]) or "none"))
    if r["outside_any_package"]:
        L.append("OUTSIDE ANY PACKAGE (ignored): " + ", ".join(r["outside_any_package"][:10]))
    if r["run_command"]:
        L += ["\nRUN", "```", r["run_command"], "```"]
    if r["warnings"]:
        L.append("\nWARNINGS")
        L += [f"  ! {w}" for w in r["warnings"]]
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(description="Find the packages affected by changed files.",
                                epilog="Exit codes: 0 contained change, 1 fan-out to other packages, 2 unusable input.")
    p.add_argument("path", nargs="?", default=".", help="monorepo root (default: current directory)")
    p.add_argument("--files", nargs="+", help="changed file paths, relative to the monorepo root")
    p.add_argument("--ref", default=None, help="git ref to diff against (merge-base with HEAD), e.g. origin/main")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", dest="json_output", help="alias for --format json")
    p.add_argument("--affected-only", action="store_true", help="print only affected package names, one per line")
    if sys.argv[1:] and sys.argv[-1] == "--files":
        print("BLOCKED: --files needs at least one path", file=sys.stderr)
        sys.exit(2)
    a = p.parse_args()
    try:
        if a.files is not None:
            files = a.files
        elif a.ref:
            if not os.path.isdir(a.path):
                raise WorkspaceError(f"{a.path} is not a directory")
            files = git_changed(a.path, a.ref)
            if not files:
                print(f"PASS: no changed files compared to {a.ref}")
                sys.exit(0)
        elif not sys.stdin.isatty():
            files = [l.strip() for l in sys.stdin if l.strip()]
        else:
            files = []
        files = check_paths(files) if files else files
        if not files:
            raise WorkspaceError("no changed files given: pass --files, --ref or pipe a file list on stdin")
        r = detect(a.path, files)
    except WorkspaceError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    if a.json_output or a.format == "json":
        print(json.dumps(r, indent=2))
    elif a.affected_only:
        print("\n".join(r["total_affected"]))
    else:
        print(render_text(r))
    sys.exit(r["exit"])


if __name__ == "__main__":
    main()
