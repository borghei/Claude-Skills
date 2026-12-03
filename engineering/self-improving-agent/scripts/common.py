"""Shared helpers for the self-improving-agent scripts: input loading, --format handling, exit codes.

Exit codes used by every command: 0 clean, 1 findings to act on, 2 unusable input.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone


def die(message):
    """Print a one-line message and exit 2 (unusable input)."""
    print(f"BLOCKED: {message}", file=sys.stderr)
    sys.exit(2)


def add_format(parser, nested=False):
    """Add --format text|json and the legacy --json alias. Use nested=True on subparsers."""
    default = argparse.SUPPRESS if nested else None
    parser.add_argument("--format", choices=["text", "json"], default=default,
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_const", const="json", dest="format", default=default,
                        help="Alias for --format json")


def finish(args, result, text, code):
    """Print the result in the requested format and exit with the given code."""
    if (getattr(args, "format", None) or "text") == "json":
        print(json.dumps({**result, "exit_code": code}, indent=2, default=str))
    else:
        print(text)
    sys.exit(code)


def read_text(path):
    """Read a UTF-8 text file or exit 2 with a one-line reason."""
    if not os.path.exists(path):
        die(f"input file not found: {path}")
    if not os.path.isfile(path):
        die(f"not a file: {path}")
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return handle.read()
    except (OSError, UnicodeDecodeError) as exc:
        die(f"cannot read {path}: {exc}")


def load_records(path, require="outcome"):
    """Load JSONL (or a JSON array) of objects that carry the `require` key.

    Returns (records, skipped_line_numbers). Exits 2 when the file is empty or nothing is usable.
    """
    text = read_text(path)
    if not text.strip():
        die(f"{path} is empty")
    items, skipped = [], []
    stripped = text.strip()
    if stripped.startswith("["):
        try:
            raw = json.loads(stripped)
        except ValueError as exc:
            die(f"{path} is not valid JSON: {exc}")
        if not isinstance(raw, list):
            die(f"{path}: expected a JSON array of objects")
        items = list(enumerate(raw, 1))
    else:
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            try:
                items.append((number, json.loads(line)))
            except ValueError:
                skipped.append(number)
    records = []
    for number, obj in items:
        if isinstance(obj, dict) and (require is None or require in obj):
            records.append(obj)
        else:
            skipped.append(number)
    if not records:
        die(f"{path}: no usable entries ({len(skipped)} lines skipped; "
            f"each entry must be a JSON object with an '{require}' field)")
    return records, skipped


def parse_ts(value):
    """Parse an ISO timestamp to a naive UTC datetime, or None when it is missing or unparseable."""
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def as_number(value, default=0):
    """Coerce a field to a number; booleans and non-numbers fall back to the default."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    return value
