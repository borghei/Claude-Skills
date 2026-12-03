#!/usr/bin/env python3
"""
make_sample_repo.py - Build a small throwaway git repository with linked worktrees, so the
other tools can be tried without touching a real project.

Usage:
    python3 scripts/make_sample_repo.py --out-dir wt-demo --scenario flawed
    python3 scripts/worktree_validator.py --repo wt-demo/repo

Scenarios:
    sound   one healthy feature worktree, matching .env, unique ports, no orphaned allocations
    flawed  a missing worktree directory, a merged branch, a detached HEAD, a stale tree, an .env
            missing a key, two worktrees on the same port and an orphaned port allocation

Exit codes:
    0  repository built (the worktrees are printed)
    2  unusable input (--out-dir exists and is not empty, git unavailable)
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ENV = {"GIT_AUTHOR_NAME": "Sample", "GIT_AUTHOR_EMAIL": "sample@example.invalid",
       "GIT_COMMITTER_NAME": "Sample", "GIT_COMMITTER_EMAIL": "sample@example.invalid",
       "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}


def git(cwd, *args):
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env={**os.environ, **ENV})
    if r.returncode != 0:
        print(f"BLOCKED: git {' '.join(args)} failed: {r.stderr.strip()}", file=sys.stderr)
        sys.exit(2)
    return r.stdout.strip()


def ports_file(wt, name, branch, index, bump=None):
    ports = {"app": 3000 + index * 10, "database": 5432 + index * 10,
             "redis": 6379 + index * 10, "api": 8000 + index * 10}
    if bump:
        ports.update(bump)
    (wt / ".worktree-ports.json").write_text(json.dumps(
        {"worktree": name, "branch": branch, "index": index, "ports": ports}, indent=2) + "\n")
    return ports


def build(out, scenario):
    repo = out / "repo"
    repo.mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    (repo / "package-lock.json").write_text("{}\n")
    (repo / ".env").write_text("DATABASE_URL=x\nAPI_KEY=y\nPORT=3000\n")
    (repo / "README.md").write_text("sample\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    # local files that real projects keep out of git; excluding them keeps worktrees "clean"
    (repo / ".git" / "info" / "exclude").write_text(".env\n.worktree-ports.json\n.worktree-ports-registry.json\n")
    registry = {"version": 1, "stride": 10,
                "base_ports": {"app": 3000, "database": 5432, "redis": 6379, "api": 8000}, "allocations": {}}

    def add_wt(name, branch, index, env=None, bump=None):
        wt = out / name
        git(repo, "worktree", "add", "-q", str(wt), "-b", branch, "main")
        shutil.copy(repo / "package-lock.json", wt / "package-lock.json")
        (wt / ".env").write_text(env if env is not None else (repo / ".env").read_text())
        (wt / f"{name}.txt").write_text("work\n")
        git(wt, "add", f"{name}.txt")
        git(wt, "commit", "-q", "-m", f"work on {branch}")
        ports = ports_file(wt, name, branch, index, bump)
        registry["allocations"][name] = {"index": index, "branch": branch, "ports": ports}
        return wt

    add_wt("wt-auth", "feat/auth", 1)
    if scenario == "flawed":
        # merged: the branch lands on main, then main moves on
        add_wt("wt-done", "feat/done", 2)
        git(repo, "merge", "-q", "--no-ff", "feat/done", "-m", "merge done")
        (repo / "CHANGELOG.md").write_text("x\n")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", "move main on")
        # .env missing keys, and a port clash with wt-auth
        add_wt("wt-billing", "feat/billing", 3, env="DATABASE_URL=x\n", bump={"app": 3010})
        # detached HEAD
        add_wt("wt-detached", "feat/detached", 4)
        git(out / "wt-detached", "checkout", "-q", "--detach")
        # stale: untouched for 40 days
        stale = add_wt("wt-old", "feat/old", 5)
        old = time.time() - 40 * 86400
        os.utime(stale, (old, old))
        # directory deleted by hand
        add_wt("wt-gone", "feat/gone", 6)
        shutil.rmtree(out / "wt-gone")
        # allocation whose worktree never existed
        registry["allocations"]["wt-ghost"] = {
            "index": 7, "branch": "feat/ghost",
            "ports": {"app": 3070, "database": 5502, "redis": 6449, "api": 8070}}
    (repo / ".worktree-ports-registry.json").write_text(json.dumps(registry, indent=2) + "\n")
    return repo


def main():
    ap = argparse.ArgumentParser(description="Build a throwaway git repository with worktrees for trying the tools.")
    ap.add_argument("--out-dir", required=True, help="directory to create (must not exist or be empty)")
    ap.add_argument("--scenario", choices=["sound", "flawed"], default="sound")
    args = ap.parse_args()
    out = Path(args.out_dir).resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        print(f"BLOCKED: {out} exists and is not empty", file=sys.stderr)
        sys.exit(2)
    if shutil.which("git") is None:
        print("BLOCKED: git is not installed", file=sys.stderr)
        sys.exit(2)
    out.mkdir(parents=True, exist_ok=True)
    repo = build(out, args.scenario)
    print(f"Built {args.scenario} sample repository (generated, not your data):")
    print(git(repo, "worktree", "list"))
    print(f"Try: python3 scripts/worktree_validator.py --repo {repo}")


if __name__ == "__main__":
    main()
