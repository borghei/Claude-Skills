#!/usr/bin/env python3
"""
worktree_validator.py - Validate worktree health across a git repository.

Checks for stale worktrees, missing directories, orphaned branches,
environment file parity, port map integrity, and lockfile consistency.

Usage:
    python3 scripts/worktree_validator.py [--repo PATH]
    python3 scripts/worktree_validator.py --format json
    python3 scripts/worktree_validator.py --checks stale,env,ports --stale-days 7

Exit codes:
    0  no errors or warnings (info notes allowed)
    1  at least one error or warning; every finding carries a fix
    2  unusable input (not a git repository, unknown check name, bad --stale-days)
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path


SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"

ALL_CHECKS = ["stale", "missing", "branch", "env", "ports", "lockfile"]

ENV_FILES = [".env", ".env.local", ".env.development", ".env.test"]
LOCKFILES = [
    "pnpm-lock.yaml", "package-lock.json", "yarn.lock",
    "requirements.txt", "Pipfile.lock", "go.sum", "Gemfile.lock",
]


def run_git(args, cwd=None):
    """Run a git command and return stdout, or None on failure."""
    try:
        result = subprocess.run(
            ["git"] + args,
            capture_output=True, text=True, cwd=cwd, timeout=30
        )
        return result.stdout.strip() if result.returncode == 0 else None
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return None


def get_repo_root(repo):
    """Path of the main worktree of the repository containing `repo`."""
    if not os.path.isdir(repo):
        print(f"BLOCKED: --repo '{repo}' is not a directory", file=sys.stderr)
        sys.exit(2)
    top = run_git(["rev-parse", "--show-toplevel"], cwd=repo)
    if not top:
        print(f"BLOCKED: '{repo}' is not inside a git repository (use --repo PATH)", file=sys.stderr)
        sys.exit(2)
    first = parse_worktrees(top)
    return first[0]["path"] if first else top


def default_branch(repo_root):
    """origin/HEAD, else main, else master, else None."""
    head = run_git(["symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD"], cwd=repo_root)
    if head:
        return head.split("/", 1)[-1]
    for cand in ("main", "master"):
        if run_git(["rev-parse", "--verify", "-q", cand], cwd=repo_root):
            return cand
    return None


def parse_worktrees(repo_root):
    """Parse worktree list into structured records."""
    raw = run_git(["worktree", "list", "--porcelain"], cwd=repo_root)
    if not raw:
        return []

    worktrees = []
    current = {}
    for line in raw.splitlines():
        if line.startswith("worktree "):
            if current:
                worktrees.append(current)
            current = {"path": line[len("worktree "):]}
        elif line.startswith("HEAD "):
            current["head"] = line[len("HEAD "):]
        elif line.startswith("branch "):
            current["branch"] = line[len("branch "):].replace("refs/heads/", "")
        elif line == "detached":
            current["branch"] = "(detached)"
            current["detached"] = True
        elif line == "bare":
            current["bare"] = True
    if current:
        worktrees.append(current)
    return worktrees


def get_env_keys(filepath):
    """Extract variable names from an env file, ignoring comments and blanks."""
    keys = set()
    try:
        with open(filepath, "r") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key = line.split("=", 1)[0].strip()
                    if key:
                        keys.add(key)
    except (OSError, UnicodeDecodeError):
        pass
    return keys


def check_stale(worktrees, repo_root, stale_days):
    """Check for worktrees older than the stale threshold."""
    findings = []
    for wt in worktrees:
        if wt["path"] == repo_root:
            continue
        if not os.path.isdir(wt["path"]):
            continue
        try:
            mtime = os.path.getmtime(wt["path"])
            age_days = int((time.time() - mtime) / 86400)
        except OSError:
            age_days = -1

        if age_days >= stale_days:
            findings.append({
                "check": "stale",
                "severity": SEVERITY_WARNING,
                "path": wt["path"],
                "branch": wt.get("branch", "?"),
                "age_days": age_days,
                "threshold": stale_days,
                "message": f"Worktree is {age_days} days old (threshold: {stale_days})",
            })
    return findings


def check_missing(worktrees, repo_root):
    """Check for worktrees whose directories no longer exist."""
    findings = []
    for wt in worktrees:
        if wt["path"] == repo_root:
            continue
        if not os.path.isdir(wt["path"]):
            findings.append({
                "check": "missing",
                "severity": SEVERITY_ERROR,
                "path": wt["path"],
                "branch": wt.get("branch", "?"),
                "message": "Worktree directory does not exist. Run 'git worktree prune'.",
            })
    return findings


def check_branch(worktrees, repo_root):
    """Check for orphaned branches (remote deleted) and detached HEADs."""
    findings = []
    # Get list of remote branches
    remote_raw = run_git(["branch", "-r", "--format=%(refname:short)"], cwd=repo_root)
    remote_branches = set()
    target = default_branch(repo_root)
    if remote_raw:
        remote_branches = {b.strip() for b in remote_raw.splitlines()}

    for wt in worktrees:
        if wt["path"] == repo_root:
            continue
        branch = wt.get("branch", "")

        if wt.get("detached"):
            findings.append({
                "check": "branch",
                "severity": SEVERITY_WARNING,
                "path": wt["path"],
                "branch": branch,
                "message": "Worktree is in detached HEAD state.",
            })
            continue

        if not branch:
            continue

        # Check if the branch has a remote tracking counterpart
        tracking = run_git(
            ["rev-parse", "--abbrev-ref", f"{branch}@{{upstream}}"], cwd=repo_root
        )
        if tracking and tracking not in remote_branches:
            findings.append({
                "check": "branch",
                "severity": SEVERITY_WARNING,
                "path": wt["path"],
                "branch": branch,
                "message": f"Upstream '{tracking}' no longer exists on remote.",
            })

        # Merged = the target contains every commit of the branch and has moved past it.
        # A fresh branch sitting on the target tip is new, not merged.
        if target and branch != target:
            c = run_git(["rev-list", "--left-right", "--count", f"{branch}...{target}"], cwd=repo_root)
            if c and len(c.split()) == 2 and c.split()[0] == "0" and int(c.split()[1]) > 0:
                findings.append({
                    "check": "branch",
                    "severity": SEVERITY_INFO,
                    "path": wt["path"],
                    "branch": branch,
                    "message": f"Branch '{branch}' is already merged into {target}. Consider removing this worktree.",
                })

    return findings


def check_env(worktrees, repo_root):
    """Validate env file parity between main repo and worktrees."""
    findings = []

    # Collect main repo env keys per file
    main_env = {}
    for env_file in ENV_FILES:
        main_path = os.path.join(repo_root, env_file)
        if os.path.isfile(main_path):
            main_env[env_file] = get_env_keys(main_path)

    if not main_env:
        findings.append({
            "check": "env",
            "severity": SEVERITY_INFO,
            "path": repo_root,
            "message": "No .env files found in main repo. Skipping parity check.",
        })
        return findings

    for wt in worktrees:
        if wt["path"] == repo_root:
            continue
        if not os.path.isdir(wt["path"]):
            continue

        for env_file, main_keys in main_env.items():
            wt_env_path = os.path.join(wt["path"], env_file)
            if not os.path.isfile(wt_env_path):
                findings.append({
                    "check": "env",
                    "severity": SEVERITY_WARNING,
                    "path": wt["path"],
                    "file": env_file,
                    "message": f"Missing {env_file} (present in main repo).",
                })
                continue

            wt_keys = get_env_keys(wt_env_path)
            missing_in_wt = main_keys - wt_keys
            extra_in_wt = wt_keys - main_keys

            if missing_in_wt:
                findings.append({
                    "check": "env",
                    "severity": SEVERITY_WARNING,
                    "path": wt["path"],
                    "file": env_file,
                    "missing_keys": sorted(missing_in_wt),
                    "message": f"{env_file} is missing {len(missing_in_wt)} key(s) present in main: {', '.join(sorted(missing_in_wt))}",
                })
            if extra_in_wt:
                findings.append({
                    "check": "env",
                    "severity": SEVERITY_INFO,
                    "path": wt["path"],
                    "file": env_file,
                    "extra_keys": sorted(extra_in_wt),
                    "message": f"{env_file} has {len(extra_in_wt)} extra key(s) not in main: {', '.join(sorted(extra_in_wt))}",
                })

    return findings


def check_ports(worktrees, repo_root):
    """Validate .worktree-ports.json integrity and uniqueness."""
    findings = []
    all_ports = {}  # port -> worktree path

    for wt in worktrees:
        if not os.path.isdir(wt["path"]):
            continue
        port_file = os.path.join(wt["path"], ".worktree-ports.json")
        if wt["path"] == repo_root:
            if not os.path.isfile(port_file):
                continue  # main repo may not have a port file
        if not os.path.isfile(port_file):
            if wt["path"] != repo_root:
                findings.append({
                    "check": "ports",
                    "severity": SEVERITY_WARNING,
                    "path": wt["path"],
                    "message": "Missing .worktree-ports.json file.",
                })
            continue

        try:
            with open(port_file, "r") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            findings.append({
                "check": "ports",
                "severity": SEVERITY_ERROR,
                "path": wt["path"],
                "message": f"Invalid .worktree-ports.json: {e}",
            })
            continue

        ports = data.get("ports", {})
        if not isinstance(ports, dict) or not ports:
            findings.append({
                "check": "ports",
                "severity": SEVERITY_ERROR,
                "path": wt["path"],
                "message": "Port map is empty or malformed in .worktree-ports.json.",
            })
            continue

        # Check for collisions with other worktrees
        for service, port in ports.items():
            if not isinstance(port, int):
                findings.append({
                    "check": "ports",
                    "severity": SEVERITY_ERROR,
                    "path": wt["path"],
                    "message": f"Port for '{service}' is not an integer: {port}",
                })
                continue
            key = f"{service}:{port}"
            if port in all_ports and all_ports[port] != wt["path"]:
                findings.append({
                    "check": "ports",
                    "severity": SEVERITY_ERROR,
                    "path": wt["path"],
                    "message": f"Port {port} ({service}) conflicts with {all_ports[port]}.",
                })
            all_ports[port] = wt["path"]

        # Validate branch matches
        recorded_branch = data.get("branch", "")
        actual_branch = wt.get("branch", "")
        if recorded_branch and actual_branch and not wt.get("detached") and recorded_branch != actual_branch:
            findings.append({
                "check": "ports",
                "severity": SEVERITY_WARNING,
                "path": wt["path"],
                "message": f"Branch mismatch: ports.json says '{recorded_branch}', git says '{actual_branch}'.",
            })

    return findings


def check_lockfile(worktrees, repo_root):
    """Check that lockfiles in worktrees match the main repo."""
    findings = []

    main_locks = {}
    for lf in LOCKFILES:
        main_path = os.path.join(repo_root, lf)
        if os.path.isfile(main_path):
            try:
                main_locks[lf] = os.path.getmtime(main_path)
            except OSError:
                pass

    for wt in worktrees:
        if wt["path"] == repo_root:
            continue
        if not os.path.isdir(wt["path"]):
            continue

        for lf, main_mtime in main_locks.items():
            wt_lf = os.path.join(wt["path"], lf)
            if not os.path.isfile(wt_lf):
                findings.append({
                    "check": "lockfile",
                    "severity": SEVERITY_INFO,
                    "path": wt["path"],
                    "file": lf,
                    "message": f"Lockfile {lf} not found (present in main repo).",
                })
                continue

            try:
                wt_mtime = os.path.getmtime(wt_lf)
            except OSError:
                continue

            # Lockfile in worktree is older than main
            if wt_mtime < main_mtime:
                findings.append({
                    "check": "lockfile",
                    "severity": SEVERITY_WARNING,
                    "path": wt["path"],
                    "file": lf,
                    "message": f"{lf} has an older modification time than the main repo copy (heuristic: mtime, not content). Dependencies may be out of sync.",
                })

    return findings


def add_fix(f, repo_root):
    """Attach the concrete command or edit that resolves a finding."""
    path, fl = f.get("path", ""), f.get("file", "")
    msg, check = f["message"], f["check"]
    if check == "stale":
        f["fix"] = f"python3 scripts/worktree_manager.py remove {path}   (or keep it and re-run with a larger --stale-days)"
    elif check == "missing":
        f["fix"] = "git worktree prune"
    elif check == "branch":
        if "detached" in msg:
            f["fix"] = f"git -C {path} switch -c <new-branch>   (or remove the worktree)"
        elif "merged" in msg:
            f["fix"] = f"python3 scripts/worktree_manager.py remove {path}"
        else:
            f["fix"] = f"git -C {path} branch --unset-upstream   (or git push -u origin {f.get('branch', '<branch>')})"
    elif check == "env":
        if f["severity"] == SEVERITY_INFO and "extra_keys" not in f:
            f["fix"] = "none needed unless worktrees should share env files; create a .env in the main repo"
        elif "missing_keys" in f:
            f["fix"] = "add " + ", ".join(f["missing_keys"]) + f" to {os.path.join(path, fl)}"
        elif "extra_keys" in f:
            f["fix"] = f"if unintended, remove {', '.join(f['extra_keys'])} from {os.path.join(path, fl)}"
        else:
            f["fix"] = f"cp {os.path.join(repo_root, fl)} {os.path.join(path, fl)}"
    elif check == "ports":
        if "Missing" in msg:
            f["fix"] = f"python3 scripts/port_allocator.py assign {os.path.basename(path)}"
        elif "conflicts" in msg:
            f["fix"] = f"python3 scripts/port_allocator.py release {os.path.basename(path)} && python3 scripts/port_allocator.py assign {os.path.basename(path)}"
        elif "Branch mismatch" in msg:
            f["fix"] = f"edit \"branch\" in {os.path.join(path, '.worktree-ports.json')} to the real branch"
        else:
            f["fix"] = f"delete {os.path.join(path, '.worktree-ports.json')} and run python3 scripts/port_allocator.py assign {os.path.basename(path)}"
    elif check == "lockfile":
        if "not found" in msg:
            f["fix"] = f"cp {os.path.join(repo_root, fl)} {os.path.join(path, fl)}   (then reinstall dependencies)"
        else:
            f["fix"] = f"git -C {path} merge {default_branch(repo_root) or 'main'}   (then reinstall dependencies)"
    return f


def run_checks(checks, worktrees, repo_root, stale_days):
    """Run the requested checks and return all findings."""
    findings = []
    dispatch = {
        "stale": lambda: check_stale(worktrees, repo_root, stale_days),
        "missing": lambda: check_missing(worktrees, repo_root),
        "branch": lambda: check_branch(worktrees, repo_root),
        "env": lambda: check_env(worktrees, repo_root),
        "ports": lambda: check_ports(worktrees, repo_root),
        "lockfile": lambda: check_lockfile(worktrees, repo_root),
    }
    for check in checks:
        if check in dispatch:
            findings.extend(dispatch[check]())
    return [add_fix(f, repo_root) for f in findings]


def main():
    parser = argparse.ArgumentParser(
        description="Validate worktree health: stale trees, missing branches, env parity, port conflicts."
    )
    parser.add_argument("--repo", default=".", help="repository to read (default: current directory)")
    parser.add_argument("--format", dest="fmt", choices=["text", "json"], default="text", help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--checks", type=str, default=",".join(ALL_CHECKS),
                        help=f"Comma-separated checks to run (default: {','.join(ALL_CHECKS)})")
    parser.add_argument("--stale-days", type=int, default=14,
                        help="Stale threshold in days, by directory mtime (default: 14, heuristic)")
    args = parser.parse_args()
    if args.json:
        args.fmt = "json"
    requested = [c.strip() for c in args.checks.split(",") if c.strip()]
    invalid = [c for c in requested if c not in ALL_CHECKS]
    if invalid or not requested:
        print(f"BLOCKED: unknown check(s): {', '.join(invalid) or '(none given)'}. Available: {', '.join(ALL_CHECKS)}", file=sys.stderr)
        sys.exit(2)
    if args.stale_days < 0:
        print("BLOCKED: --stale-days must be 0 or more", file=sys.stderr)
        sys.exit(2)

    repo_root = get_repo_root(args.repo)
    worktrees = parse_worktrees(repo_root)
    findings = run_checks(requested, worktrees, repo_root, args.stale_days)
    errors = [f for f in findings if f["severity"] == SEVERITY_ERROR]
    warnings = [f for f in findings if f["severity"] == SEVERITY_WARNING]
    infos = [f for f in findings if f["severity"] == SEVERITY_INFO]
    n = len(errors) + len(warnings)
    verdict = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"
    code = 0 if n == 0 else 1

    if args.fmt == "json":
        print(json.dumps({
            "verdict": verdict, "exit": code, "repo_root": repo_root,
            "read": {"worktrees": len(worktrees), "linked_worktrees": max(0, len(worktrees) - 1)},
            "checks_run": requested, "finding_count": len(findings),
            "errors": len(errors), "warnings": len(warnings), "info": len(infos), "findings": findings,
        }, indent=2))
        sys.exit(code)

    print(f"Repository: {repo_root}")
    print(f"Read {len(worktrees)} worktree(s) ({max(0, len(worktrees) - 1)} linked); checks: {', '.join(requested)}")
    for label, group in (("ERROR", errors), ("WARNING", warnings), ("INFO", infos)):
        for f in group:
            print(f"\n[{label}] {f['check']}: {f['message']}")
            print(f"    path:   {f['path']}")
            if "branch" in f:
                print(f"    branch: {f['branch']}")
            print(f"    fix:    {f['fix']}")
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s), {len(infos)} info note(s).")
    print(verdict)
    sys.exit(code)


if __name__ == "__main__":
    main()
