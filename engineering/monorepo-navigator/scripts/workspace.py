#!/usr/bin/env python3
"""Shared workspace loader for the monorepo-navigator tools (library, not a command).

Detects the workspace config (pnpm-workspace.yaml, then root package.json "workspaces",
then lerna.json), loads every matching package.json and resolves internal dependencies.
Raises WorkspaceError (exit 2 in the tools) when the input is not a usable workspace root.
There is no default glob list: a directory without a workspace config is rejected rather
than guessed at.
"""

import glob
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

DEP_SECTIONS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")


class WorkspaceError(Exception):
    """Unusable input: not a directory, no workspace config, no packages."""


class Workspace:
    def __init__(self, root: Path):
        self.root = root
        self.tool = "unknown"
        self.globs: List[str] = []
        self.packages: Dict[str, dict] = {}   # name -> info
        self.unreadable: List[str] = []       # package.json paths that failed to parse
        self.warnings: List[str] = []
        # name -> {dep_name: section} for internal edges
        self.edges: Dict[str, Dict[str, str]] = {}
        self.dependents: Dict[str, Set[str]] = {}

    def rel(self, p: Path) -> str:
        return p.parent.relative_to(self.root).as_posix() or "."


def _read_json(path: Path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _parse_pnpm(path: Path) -> List[str]:
    globs, in_pkgs = [], False
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            s = line.split(" #")[0].strip()
            if not s or s.startswith("#"):
                continue
            if re.match(r"^packages\s*:\s*$", line.rstrip()):
                in_pkgs = True
                continue
            if in_pkgs:
                if s.startswith("- "):
                    globs.append(s[2:].strip().strip("'\""))
                elif not line.startswith((" ", "\t", "-")):
                    break
    return globs


def _detect(ws: Workspace) -> None:
    root = ws.root
    pnpm = root / "pnpm-workspace.yaml"
    if pnpm.is_file():
        ws.tool = "pnpm"
        try:
            ws.globs = _parse_pnpm(pnpm)
        except (OSError, UnicodeDecodeError) as e:
            raise WorkspaceError(f"cannot read {pnpm.name}: {e}")
        if not ws.globs:
            raise WorkspaceError("pnpm-workspace.yaml has no 'packages:' entries")
        return
    rootpkg = root / "package.json"
    if rootpkg.is_file():
        try:
            data = _read_json(rootpkg)
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
            raise WorkspaceError(f"root package.json is not valid JSON: {e}")
        if not isinstance(data, dict):
            raise WorkspaceError("root package.json is not a JSON object")
        w = data.get("workspaces")
        if isinstance(w, list):
            ws.tool, ws.globs = "npm/yarn", [str(x) for x in w]
            return
        if isinstance(w, dict) and isinstance(w.get("packages"), list):
            ws.tool, ws.globs = "yarn", [str(x) for x in w["packages"]]
            return
    lerna = root / "lerna.json"
    if lerna.is_file():
        try:
            data = _read_json(lerna)
        except (json.JSONDecodeError, OSError, UnicodeDecodeError) as e:
            raise WorkspaceError(f"lerna.json is not valid JSON: {e}")
        ws.tool = "lerna"
        ws.globs = [str(x) for x in (data.get("packages") if isinstance(data, dict) and data.get("packages") else ["packages/*"])]
        return
    raise WorkspaceError(
        "no workspace config found (need pnpm-workspace.yaml, a package.json with "
        "\"workspaces\", or lerna.json); refusing to guess package locations")


def load_workspace(path: str) -> Workspace:
    root = Path(path).resolve()
    if not root.is_dir():
        raise WorkspaceError(f"{path} is not a directory")
    ws = Workspace(root)
    _detect(ws)

    include = [g for g in ws.globs if not g.startswith("!")]
    exclude = [g[1:] for g in ws.globs if g.startswith("!")]
    excluded: Set[str] = set()
    for g in exclude:
        for m in glob.glob(str(root / g / "package.json"), recursive=True):
            excluded.add(m)
    seen: Set[str] = set()
    raw: Dict[str, dict] = {}
    for g in include:
        for m in sorted(glob.glob(str(root / g / "package.json"), recursive=True)):
            if m in seen or m in excluded or "node_modules" in Path(m).parts:
                continue
            seen.add(m)
            pj = Path(m)
            rel = ws.rel(pj)
            try:
                data = _read_json(pj)
                if not isinstance(data, dict):
                    raise ValueError("not a JSON object")
            except (json.JSONDecodeError, OSError, UnicodeDecodeError, ValueError) as e:
                ws.unreadable.append(f"{rel}/package.json: {e}")
                continue
            name = data.get("name")
            if not isinstance(name, str) or not name:
                ws.warnings.append(f"{rel}/package.json has no name; skipped")
                continue
            if name in raw:
                ws.warnings.append(f"duplicate package name {name} at {rel} (first seen at {raw[name]['path']}); skipped")
                continue
            raw[name] = {
                "name": name, "path": rel, "version": str(data.get("version", "")) or None,
                "private": bool(data.get("private", False)),
                "scripts": sorted((data.get("scripts") or {}).keys()) if isinstance(data.get("scripts"), dict) else [],
                "sections": {s: dict(data.get(s) or {}) for s in DEP_SECTIONS if isinstance(data.get(s), dict)},
            }
    if not raw:
        extra = f" ({len(ws.unreadable)} package.json unreadable: {ws.unreadable[0]})" if ws.unreadable else ""
        raise WorkspaceError(f"workspace config ({ws.tool}: {', '.join(ws.globs)}) matched no packages{extra}")

    names = set(raw)
    for name, info in raw.items():
        edges: Dict[str, str] = {}
        for sec, deps in info["sections"].items():
            for dep in deps:
                if dep in names and dep != name and dep not in edges:
                    edges[dep] = sec
        ws.edges[name] = edges
        for dep in edges:
            ws.dependents.setdefault(dep, set()).add(name)
    ws.packages = raw
    return ws


def find_cycles(ws: Workspace) -> List[List[str]]:
    """Return each dependency cycle once, as a closed path [a, b, a]."""
    cycles: List[List[str]] = []
    keys = set()
    visited: Set[str] = set()
    stack: List[str] = []
    on: Set[str] = set()

    def dfs(n: str) -> None:
        visited.add(n)
        on.add(n)
        stack.append(n)
        for d in sorted(ws.edges.get(n, {})):
            if d not in visited:
                dfs(d)
            elif d in on:
                cyc = stack[stack.index(d):]
                i = cyc.index(min(cyc))
                key = tuple(cyc[i:] + cyc[:i])
                if key not in keys:
                    keys.add(key)
                    cycles.append(cyc + [d])
        stack.pop()
        on.discard(n)

    for n in sorted(ws.packages):
        if n not in visited:
            dfs(n)
    return cycles


def run_command(ws: Workspace, names: List[str], script: str = "test") -> str:
    """Paste-ready command that runs `script` in the given packages for this workspace tool."""
    if not names:
        return ""
    if ws.tool == "pnpm":
        return "pnpm " + " ".join(f"--filter {n}" for n in names) + f" run {script}"
    if ws.tool == "lerna":
        return "npx lerna run " + script + " " + " ".join(f"--scope {n}" for n in names)
    if ws.tool == "yarn":
        return " && ".join(f"yarn workspace {n} run {script}" for n in names)
    return "npm run " + script + " " + " ".join(f"--workspace {n}" for n in names)
