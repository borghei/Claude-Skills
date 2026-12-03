"""Shared helpers for the sales-engineer tools (library module, not a command)."""

import json
import sys
from typing import Any


def block(message: str) -> None:
    """Print a one-line BLOCKED message to stderr and exit 2 (unusable input)."""
    print(f"BLOCKED: {message}", file=sys.stderr)
    sys.exit(2)


def load_json_object(path: str) -> dict[str, Any]:
    """Read a JSON file that must hold an object; exit 2 with one line otherwise."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        block(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        block(f"cannot read {path}: {exc}")
    if not text.strip():
        block(f"{path} is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        block(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(data, dict):
        block(f"{path} must hold a JSON object, found {type(data).__name__}")
    return data


def top3(actions: list[str]) -> list[str]:
    """At most three next actions, in the order given (callers rank by impact)."""
    return actions[:3]
