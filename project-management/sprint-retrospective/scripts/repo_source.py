#!/usr/bin/env python3
"""Library module: resolve a --repo argument to a usable git work tree.

Accepts a path to a repository, or to a `.bundle` file (made with `git bundle create`), which is
cloned locally into a temporary directory. No network is used. Imported by velocity_analyzer.py,
contributor_insights.py and code_churn_analyzer.py; it is not a command.
"""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile


def resolve_repo(path: str) -> str:
    """Return a work-tree path for `path`; exit 2 with a one-line message if it is unusable."""
    if os.path.isfile(path):
        tmp = tempfile.mkdtemp(prefix="retro-bundle-")
        atexit.register(shutil.rmtree, tmp, True)
        r = subprocess.run(["git", "clone", "--quiet", path, tmp + "/repo"],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            print(f"Error: '{path}' is a file but not a readable git bundle", file=sys.stderr)
            sys.exit(2)
        return tmp + "/repo"
    if not os.path.isdir(path):
        print(f"Error: '{path}' does not exist", file=sys.stderr)
        sys.exit(2)
    return path
