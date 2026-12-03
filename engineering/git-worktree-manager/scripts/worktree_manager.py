#!/usr/bin/env python3
"""
worktree_manager.py - List, create, remove and clean up git worktrees.

Reads the repository given by --repo (default: the current directory) and reports, per
worktree: branch, dirty state, directory age, whether the branch is merged, and ahead/behind.

Usage:
    python3 scripts/worktree_manager.py list [--repo PATH] [--format json]
    python3 scripts/worktree_manager.py create feature/auth --base main
    python3 scripts/worktree_manager.py remove ../wt-auth [--force]
    python3 scripts/worktree_manager.py cleanup --stale-days 14 --dry-run

Exit codes:
    0  nothing needs action / operation succeeded
    1  findings (missing, merged or stale worktrees; a failed git operation; a dirty tree skipped)
    2  unusable input (not a git repository, no subcommand, bad value)
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SCRIPT = "python3 scripts/worktree_manager.py"


def git(args, cwd=None):
    """Run git; return (returncode, stdout, stderr). returncode -1 when git cannot run."""
    try:
        r = subprocess.run(["git"] + args, capture_output=True, text=True, cwd=cwd, timeout=30)
        return r.returncode, r.stdout.strip(), r.stderr.strip()
    except (subprocess.TimeoutExpired, FileNotFoundError, NotADirectoryError) as e:
        return -1, "", str(e)


def run_git(args, cwd=None):
    """stdout on success, None on failure."""
    rc, out, _ = git(args, cwd)
    return out if rc == 0 else None


def die(msg, code=2):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(code)


def get_repo_root(repo):
    """Path of the main worktree of the repository containing `repo`."""
    if not os.path.isdir(repo):
        die(f"--repo '{repo}' is not a directory")
    top = run_git(["rev-parse", "--show-toplevel"], cwd=repo)
    if not top:
        die(f"'{repo}' is not inside a git repository (use --repo PATH)")
    wts = parse_worktree_list_porcelain(top)
    return wts[0]["path"] if wts else top


def parse_worktree_list_porcelain(repo_root):
    raw = run_git(["worktree", "list", "--porcelain"], cwd=repo_root)
    if raw is None:
        return []
    worktrees, current = [], {}
    for line in raw.splitlines():
        if line.startswith("worktree "):
            if current:
                worktrees.append(current)
            current = {"path": line[len("worktree "):]}
        elif line.startswith("HEAD "):
            current["head"] = line[len("HEAD "):]
        elif line.startswith("branch "):
            current["branch"] = line[len("branch "):].replace("refs/heads/", "", 1)
        elif line == "detached":
            current["branch"] = "(detached HEAD)"
            current["detached"] = True
        elif line == "bare":
            current["bare"] = True
    if current:
        worktrees.append(current)
    return worktrees


def default_branch(repo_root, requested=None):
    """The branch merges are measured against: --target, origin/HEAD, main, master, else None."""
    if requested:
        if not run_git(["rev-parse", "--verify", "-q", requested], cwd=repo_root):
            die(f"--target '{requested}' does not exist in this repository; pick an existing branch, e.g. main")
        return requested
    head = run_git(["symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=repo_root)
    if head:
        return head.split("/", 1)[-1]
    for cand in ("main", "master"):
        if run_git(["rev-parse", "--verify", "-q", cand], cwd=repo_root):
            return cand
    return None


def get_worktree_status(wt_path):
    porcelain = run_git(["status", "--porcelain"], cwd=wt_path)
    if porcelain is None:
        return "unknown"
    return "dirty" if porcelain else "clean"


def get_worktree_age_days(wt_path):
    """Days since the worktree directory was last modified (a heuristic: only top-level changes count)."""
    try:
        return max(0, int((time.time() - os.path.getmtime(wt_path)) / 86400))
    except OSError:
        return -1


def counts(branch, other, cwd):
    """(ahead, behind) of branch relative to other, or None when git cannot tell."""
    out = run_git(["rev-list", "--left-right", "--count", f"{branch}...{other}"], cwd=cwd)
    if out and len(out.split()) == 2:
        a, b = out.split()
        return int(a), int(b)
    return None


def enrich_worktree(wt, repo_root, target):
    path = wt.get("path", "")
    wt["is_main"] = (path == repo_root)
    wt["exists"] = os.path.isdir(path)
    wt["status"] = get_worktree_status(path) if wt["exists"] else "missing"
    wt["age_days"] = get_worktree_age_days(path) if wt["exists"] else -1
    wt["merged"] = False
    wt["ahead"] = wt["behind"] = None
    wt["compared_to"] = None
    branch = wt.get("branch", "")
    if branch and not wt.get("detached") and not wt["is_main"]:
        up = run_git(["rev-parse", "--abbrev-ref", f"{branch}@{{upstream}}"], cwd=repo_root)
        ref = up or target
        if ref:
            c = counts(branch, ref, repo_root)
            if c:
                wt["ahead"], wt["behind"] = c
                wt["compared_to"] = ref
        # Merged = the target already contains every commit of the branch AND has moved past it.
        # A fresh branch sitting on the target tip is not "merged", it is new.
        if target and branch != target:
            c = counts(branch, target, repo_root)
            wt["merged"] = bool(c and c[0] == 0 and c[1] > 0)
    return wt


def reasons_for(wt, stale_days):
    out = []
    if wt.get("merged"):
        out.append("merged")
    if wt.get("exists") and wt.get("age_days", 0) >= stale_days:
        out.append(f"stale ({wt['age_days']}d, threshold {stale_days}d)")
    if not wt.get("exists"):
        out.append("missing")
    return out


def fix_for(wt):
    if not wt.get("exists"):
        return f"git worktree prune   # {wt['path']} no longer exists"
    return f"{SCRIPT} remove {wt['path']}"


def emit(args, payload, text_lines, code):
    if args.fmt == "json":
        payload["exit"] = code
        print(json.dumps(payload, indent=2))
    else:
        print("\n".join(text_lines))
    sys.exit(code)


def cmd_list(args):
    repo_root = get_repo_root(args.repo)
    target = default_branch(repo_root, args.target)
    wts = [enrich_worktree(w, repo_root, target) for w in parse_worktree_list_porcelain(repo_root)]
    findings = []
    for w in wts:
        if w["is_main"]:
            continue
        for r in reasons_for(w, args.stale_days):
            findings.append({"path": w["path"], "branch": w.get("branch", "?"), "issue": r, "fix": fix_for(w)})
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    payload = {"verdict": verdict, "repo": repo_root, "target": target,
               "read": {"worktrees": len(wts), "target_branch_found": target is not None},
               "worktrees": wts, "findings": findings}
    lines = [f"Repository: {repo_root}  (merge target: {target or 'not found'})",
             f"{'Path':<45} {'Branch':<28} {'Status':<8} {'Age':<5} Flags", "-" * 105]
    for w in wts:
        age = f"{w['age_days']}d" if w["age_days"] >= 0 else "?"
        flags = []
        if w["is_main"]:
            flags.append("MAIN")
        if w["merged"]:
            flags.append("MERGED")
        if w.get("detached"):
            flags.append("DETACHED")
        if not w["exists"]:
            flags.append("MISSING")
        if w["ahead"] is None and not w["is_main"] and not w.get("detached"):
            flags.append("ahead/behind unknown")
        elif w["ahead"] is not None:
            flags.append(f"+{w['ahead']}/-{w['behind']} vs {w['compared_to']}")
        p = w["path"] if len(w["path"]) <= 44 else "..." + w["path"][-41:]
        b = w.get("branch", "?")
        b = b if len(b) <= 27 else b[:24] + "..."
        lines.append(f"{p:<45} {b:<28} {w['status']:<8} {age:<5} {', '.join(flags)}")
    dirty = sum(1 for w in wts if w["status"] == "dirty")
    lines.append(f"\nRead {len(wts)} worktree(s); {dirty} dirty.")
    for f in findings:
        lines.append(f"  - {f['path']} [{f['branch']}]: {f['issue']}\n    fix: {f['fix']}")
    lines.append(verdict)
    emit(args, payload, lines, 0 if not findings else 1)


def cmd_create(args):
    repo_root = get_repo_root(args.repo)
    branch = args.branch
    if not run_git(["check-ref-format", "--branch", branch], cwd=repo_root):
        die(f"'{branch}' is not a valid branch name")
    short = re.sub(r"[^a-z0-9-]", "-", re.sub(r".*/", "", branch).lower())
    wt_name = f"wt-{short}"
    wt_path = str(Path(repo_root).parent / wt_name)
    if os.path.exists(wt_path):
        emit(args, {"verdict": f"BLOCKED: path exists", "path": wt_path},
             [f"BLOCKED: path already exists: {wt_path}", f"fix: {SCRIPT} remove {wt_path}  (or pick another branch name)"], 1)
    exists = run_git(["rev-parse", "--verify", "-q", branch], cwd=repo_root) is not None
    if exists:
        rc, _, err = git(["worktree", "add", wt_path, branch], cwd=repo_root)
    else:
        if not run_git(["rev-parse", "--verify", "-q", args.base], cwd=repo_root):
            die(f"base branch '{args.base}' does not exist (use --base)")
        rc, _, err = git(["worktree", "add", wt_path, "-b", branch, args.base], cwd=repo_root)
    if rc != 0:
        emit(args, {"verdict": "BLOCKED: git failed", "error": err},
             [f"BLOCKED: git worktree add failed: {err}"], 1)
    info = {"verdict": "PASS", "action": "created", "path": wt_path, "branch": branch,
            "base": None if exists else args.base, "name": wt_name, "existing_branch": exists,
            "next": [f"cd {wt_path}", f"python3 scripts/port_allocator.py assign {wt_name} --branch {branch}"]}
    emit(args, info, [f"Worktree created: {wt_path}", f"  Branch: {branch}" + (" (existing)" if exists else f" (from {args.base})"),
                      f"Next: cd {wt_path}", f"Next: python3 scripts/port_allocator.py assign {wt_name} --branch {branch}", "PASS"], 0)


def cmd_remove(args):
    repo_root = get_repo_root(args.repo)
    wt_path = os.path.realpath(args.path)
    if wt_path == os.path.realpath(repo_root):
        die("cannot remove the main worktree")
    known = {os.path.realpath(w["path"]) for w in parse_worktree_list_porcelain(repo_root)}
    if wt_path not in known:
        die(f"'{args.path}' is not a worktree of {repo_root} (see: {SCRIPT} list)")
    if not args.force and os.path.isdir(wt_path) and get_worktree_status(wt_path) == "dirty":
        emit(args, {"verdict": "BLOCKED: dirty", "path": wt_path, "status": "dirty"},
             [f"BLOCKED: {wt_path} has uncommitted changes.",
              f"fix: commit or stash them, or re-run with --force to discard: {SCRIPT} remove {wt_path} --force"], 1)
    git_args = ["worktree", "remove"] + (["--force"] if args.force else []) + [wt_path]
    rc, _, err = git(git_args, cwd=repo_root)
    if rc != 0:
        emit(args, {"verdict": "BLOCKED: git failed", "error": err}, [f"BLOCKED: git worktree remove failed: {err}"], 1)
    emit(args, {"verdict": "PASS", "action": "removed", "path": wt_path, "forced": args.force},
         [f"Worktree removed: {wt_path}", "Note: the branch is kept; delete it with git branch -d if it is merged.", "PASS"], 0)


def cmd_cleanup(args):
    repo_root = get_repo_root(args.repo)
    target = default_branch(repo_root, args.target)
    wts = [enrich_worktree(w, repo_root, target) for w in parse_worktree_list_porcelain(repo_root)]
    cands = []
    for w in wts:
        if w["is_main"]:
            continue
        rs = reasons_for(w, args.stale_days)
        if rs:
            w["cleanup_reasons"] = rs
            w["safe_to_remove"] = w["status"] != "dirty"
            cands.append(w)
    removed, skipped, failed = [], [], []
    if not args.dry_run:
        for c in cands:
            if not c["exists"]:
                continue  # handled by prune
            if not c["safe_to_remove"]:
                skipped.append(c["path"])
                continue
            rc, _, err = git(["worktree", "remove", c["path"]], cwd=repo_root)
            (removed if rc == 0 else failed).append(c["path"] if rc == 0 else {"path": c["path"], "error": err})
        git(["worktree", "prune"], cwd=repo_root)
    if args.dry_run:
        code = 1 if cands else 0
    else:
        code = 1 if (skipped or failed) else 0
    verdict = ("PASS" if code == 0 else f"FIX {len(cands) if args.dry_run else len(skipped) + len(failed)} worktree(s)")
    payload = {"verdict": verdict, "dry_run": args.dry_run, "stale_threshold_days": args.stale_days, "target": target,
               "read": {"worktrees": len(wts)}, "candidates": cands, "removed": removed,
               "skipped_dirty": skipped, "failed": failed}
    lines = [f"Read {len(wts)} worktree(s); stale threshold {args.stale_days}d (heuristic: directory mtime); merge target: {target or 'not found'}."]
    for c in cands:
        lines.append(f"  {c['path']} [{c.get('branch', '?')}]: {', '.join(c['cleanup_reasons'])}"
                     f" -> {'safe to remove' if c['safe_to_remove'] else 'DIRTY, will be skipped'}")
        lines.append(f"    fix: {fix_for(c)}")
    if args.dry_run:
        lines.append(f"Dry run: {len(cands)} candidate(s). Re-run without --dry-run to remove the safe ones." if cands
                     else "Dry run: no candidates.")
    else:
        lines += [f"  removed: {p}" for p in removed]
        lines += [f"  skipped (dirty): {p}  -> commit or stash, then: {SCRIPT} remove {p}" for p in skipped]
        lines += [f"  failed: {f['path']}: {f['error']}" for f in failed]
        lines.append(f"Removed {len(removed)}; pruned missing-directory metadata.")
    lines.append(verdict)
    emit(args, payload, lines, code)


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=argparse.SUPPRESS, help="repository to read (default: current directory)")
    common.add_argument("--format", dest="fmt", choices=["text", "json"], default=argparse.SUPPRESS,
                        help="output format (default: text)")
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="alias for --format json")
    parser = argparse.ArgumentParser(description="Manage git worktrees: list, create, remove, and cleanup.", parents=[common])
    parser.set_defaults(repo=".", fmt="text", json=False)
    sub = parser.add_subparsers(dest="command", help="Available commands")
    sp = sub.add_parser("list", parents=[common], help="List all worktrees with status")
    sp.add_argument("--target", default=None, help="branch merges are measured against (default: origin/HEAD, main or master)")
    sp.add_argument("--stale-days", type=int, default=14, help="flag worktrees untouched for N days (default: 14, heuristic)")
    sp = sub.add_parser("create", parents=[common], help="Create a new worktree")
    sp.add_argument("branch", help="Branch name for the worktree")
    sp.add_argument("--base", default="main", help="Base branch for a new branch (default: main)")
    sp = sub.add_parser("remove", parents=[common], help="Remove a worktree")
    sp.add_argument("path", help="Path to the worktree to remove")
    sp.add_argument("--force", action="store_true", help="Force removal even if dirty")
    sp = sub.add_parser("cleanup", parents=[common], help="Clean up stale/merged worktrees")
    sp.add_argument("--stale-days", type=int, default=14, help="Stale after N days (default: 14, heuristic)")
    sp.add_argument("--target", default=None, help="branch merges are measured against")
    sp.add_argument("--dry-run", action="store_true", help="Show candidates without removing")
    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.json:
        args.fmt = "json"
    if not args.command:
        parser.print_help(sys.stderr)
        sys.exit(2)
    if getattr(args, "stale_days", 1) < 0:
        die("--stale-days must be 0 or more")
    {"list": cmd_list, "create": cmd_create, "remove": cmd_remove, "cleanup": cmd_cleanup}[args.command](args)


if __name__ == "__main__":
    main()
