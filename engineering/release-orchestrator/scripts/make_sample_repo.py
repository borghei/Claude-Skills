#!/usr/bin/env python3
"""
Build a small throwaway git repository (plus a bare origin) to try the release tools on.

    python3 scripts/make_sample_repo.py --kind sound --out-dir demo
    python3 scripts/preflight_checker.py --repo demo/sound

--kind sound   clean tree, synced with origin/main, conventional commits since tag v1.0.0,
               one version in package.json and VERSION  -> every tool exits 0
--kind flawed  uncommitted edit, a committed credential-shaped string, a non-conventional commit,
               no .gitignore, package.json and VERSION disagree  -> preflight and version_bumper exit 1

Writes only inside --out-dir. Exit 0 on success, 2 when the directory cannot be used.
"""

import argparse
import os
import subprocess
import sys

ENV = {
    "GIT_AUTHOR_NAME": "Sample Dev", "GIT_AUTHOR_EMAIL": "dev@example.com",
    "GIT_COMMITTER_NAME": "Sample Dev", "GIT_COMMITTER_EMAIL": "dev@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


def git(cwd: str, *args: str) -> None:
    env = {**os.environ, **ENV}
    r = subprocess.run(["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *args],
                       cwd=cwd, env=env, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {r.stderr.strip()}")


def write(root: str, name: str, text: str) -> None:
    with open(os.path.join(root, name), "w", encoding="utf-8") as f:
        f.write(text)


def build(kind: str, out_dir: str) -> str:
    out_dir = os.path.abspath(out_dir)
    origin = os.path.join(out_dir, f"{kind}-origin.git")
    work = os.path.join(out_dir, kind)
    for d in (origin, work):
        if os.path.exists(d):
            raise RuntimeError(f"{d} already exists; choose an empty --out-dir")
    os.makedirs(origin)
    os.makedirs(work)
    git(origin, "init", "--bare", "-b", "main")
    git(work, "init", "-b", "main")
    git(work, "remote", "add", "origin", origin)
    write(work, "package.json", '{\n  "name": "sample-app",\n  "version": "1.0.0"\n}\n')
    write(work, "package-lock.json", '{"lockfileVersion": 3}\n')
    write(work, "VERSION", "1.0.0\n")
    write(work, "app.py", "print('hello')\n")
    if kind == "sound":
        write(work, ".gitignore", ".env\n.env.*\n*.pem\n*.key\n*.p12\n*.pfx\ncredentials.json\n"
                                  "service-account.json\nid_rsa\nid_ed25519\n.npmrc\n.pypirc\n")
    git(work, "add", "-A")
    git(work, "commit", "-m", "chore: initial release")
    git(work, "tag", "v1.0.0")
    write(work, "app.py", "print('hello, world')\n")
    git(work, "commit", "-am", "feat(app): greet the whole world")
    write(work, "app.py", "print('hello, world!')\n")
    git(work, "commit", "-am", "fix(app): add the missing exclamation mark")
    if kind == "flawed":
        key = "AKIA" + "IOSFODNN7EXAMPLE"
        write(work, "config.py", f"AWS_KEY = '{key}'\n")
        git(work, "add", "config.py")
        git(work, "commit", "-m", "added config stuff")
        write(work, "VERSION", "1.1.0\n")
    git(work, "push", "-u", "origin", "main")
    if kind == "flawed":
        write(work, "app.py", "print('half-finished edit')\n")  # uncommitted on purpose
    return work


def main() -> None:
    ap = argparse.ArgumentParser(description="Create a sample git repository for the release tools",
                                 epilog="Example: %(prog)s --kind sound --out-dir demo")
    ap.add_argument("--kind", choices=["sound", "flawed"], required=True)
    ap.add_argument("--out-dir", required=True, help="directory to create the repo in (created if missing)")
    args = ap.parse_args()
    try:
        os.makedirs(args.out_dir, exist_ok=True)
        work = build(args.kind, args.out_dir)
    except (OSError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(2)
    print(f"Created {args.kind} sample repository: {work}")


if __name__ == "__main__":
    main()
