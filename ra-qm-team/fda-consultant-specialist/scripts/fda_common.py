"""Shared helpers for the FDA consultant scripts (library, not a command).

Standard library only. Walks a project folder, reads text safely and builds the
verdict lines and JSON output the output standard asks for.
"""

import fnmatch
import json
import os
import re
import sys
from pathlib import Path

SKIP_DIRS = {"node_modules", "venv", ".venv", "__pycache__", ".git", "site-packages", "dist", "build"}
DOC_EXTS = {".md", ".txt", ".pdf", ".docx", ".doc", ".rst"}
TEXT_DOC_EXTS = {".md", ".txt", ".rst"}
MAX_READ_BYTES = 1_000_000


class InputError(Exception):
    """Unusable input: reported on one line, exit code 2."""


def resolve_dir(arg):
    p = Path(arg).expanduser()
    if not p.exists():
        raise InputError(f"directory not found: {arg}")
    if not p.is_dir():
        raise InputError(f"not a directory: {arg}")
    return p.resolve()


def iter_files(root, exts=None):
    """Yield (relative posix path, Path) for files under root, skipping vendor/hidden dirs."""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for fn in sorted(filenames):
            if fn.startswith("."):
                continue
            p = Path(dirpath) / fn
            if exts is not None and p.suffix.lower() not in exts:
                continue
            out.append((p.relative_to(root).as_posix(), p))
    return out


def read_text(path):
    try:
        if path.stat().st_size > MAX_READ_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def norm_stem(path):
    return re.sub(r"[-\s.]+", "_", Path(path).stem.lower())


def name_matches(path, patterns):
    """True when the file's normalised stem matches any glob pattern (e.g. 'capa*')."""
    stem = norm_stem(path)
    return any(fnmatch.fnmatch(stem, pat.lower()) for pat in patterns)


def suggested_name(pattern):
    return pattern.rstrip("*").rstrip("_") + ".md"


def emit(result, fmt, text_lines, findings_count):
    """Print the result and return the exit code (0 clean, 1 findings)."""
    if fmt == "json":
        print(json.dumps(result, indent=2))
    else:
        print("\n".join(text_lines))
    return 1 if findings_count else 0


def verdict_line(n):
    return "PASS: no findings" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    return 2
