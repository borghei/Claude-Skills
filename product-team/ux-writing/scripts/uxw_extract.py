"""
Extract interface strings, with file:line and context, from markup (HTML, JSX/TSX, Vue) or a
strings file (JSON, or a YAML subset). Not a command itself: copy_audit.py imports it.

`extract(path)` returns a Doc whose entries are Entry objects (kind: button, link, label, heading,
placeholder, error, empty, text). Unusable input raises uxw_cli.InputError.
"""

import re
from pathlib import Path

from uxw_cli import InputError, read_text
from uxw_markup import extract_markup
from uxw_model import Doc, Entry, Group  # noqa: F401  (re-exported)
from uxw_strings import extract_strings, json_leaves, parse_yaml_lite

MARKUP_EXT = {".html", ".htm", ".xhtml", ".vue", ".jsx", ".tsx", ".js", ".ts"}
CODE_EXT = {".jsx", ".tsx", ".js", ".ts"}


def extract(path: str) -> Doc:
    raw = read_text(path)
    ext, name = Path(path).suffix.lower(), path
    s = raw.lstrip()
    if ext == ".json":
        fmt = "json"
    elif ext in (".yml", ".yaml"):
        fmt = "yaml"
    elif ext in MARKUP_EXT:
        fmt = ext[1:] if ext in (".vue", ".jsx", ".tsx") else ("jsx" if ext in CODE_EXT else "html")
    elif s[:1] in "{[":
        fmt = "json"
    elif re.search(r"<[A-Za-z][^>]*>", raw):
        fmt = "html"
    else:
        fmt = "yaml"
    doc = Doc(path, fmt)
    if fmt in ("html", "vue", "jsx", "tsx"):
        extract_markup(raw, name, fmt, doc)
        if not doc.tags:
            raise InputError(f"{path}: no markup tags found; expected HTML, JSX/TSX, Vue, or a JSON/YAML strings file")
    else:
        if fmt == "json":
            leaves = json_leaves(raw, path)
        else:
            leaves, doc.skipped = parse_yaml_lite(raw)
        extract_strings(leaves, name, doc)
    if not doc.entries:
        raise InputError(f"{path}: no interface strings found")
    return doc
