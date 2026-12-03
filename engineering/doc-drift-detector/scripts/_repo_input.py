"""Shared input helpers for the git-based tools (library module, not a command).

A repository argument may be a git checkout or a ``.bundle`` file (``git bundle create``).
A bundle is cloned into a temporary directory so the tools can be run on a frozen history.
"""

import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from typing import Optional, Tuple


class InputError(Exception):
    """Unusable input; the message is shown to the user (exit code 2)."""


def resolve_repo(path: str) -> Tuple[str, Optional[str]]:
    """Return (repo_dir, tmp_dir_to_delete_or_None). Raises InputError."""
    abs_path = os.path.abspath(path)
    if os.path.isfile(abs_path):
        if not abs_path.endswith(".bundle"):
            raise InputError(f"{abs_path} is a file; pass a git checkout directory or a .bundle file")
        tmp = tempfile.mkdtemp(prefix="docdrift-")
        dest = os.path.join(tmp, "repo")
        try:
            res = subprocess.run(["git", "clone", "-q", abs_path, dest],
                                 capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            shutil.rmtree(tmp, ignore_errors=True)
            raise InputError(f"cannot run git to read {abs_path}: {exc}")
        if res.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            raise InputError(f"{abs_path} is not a valid git bundle")
        return dest, tmp
    if not os.path.isdir(abs_path):
        raise InputError(f"{abs_path} is not a directory")
    # .git is a directory in a normal clone and a file in a worktree or submodule.
    if not os.path.exists(os.path.join(abs_path, ".git")):
        raise InputError(f"{abs_path} is not a git repository (no .git)")
    return abs_path, None


def parse_as_of(value: Optional[str]) -> datetime:
    """Reference 'now' for age calculations: --as-of YYYY-MM-DD, or the real current time."""
    if not value:
        return datetime.now(timezone.utc)
    try:
        return datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        raise InputError(f"--as-of must be YYYY-MM-DD, got '{value}'")
