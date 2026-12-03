#!/usr/bin/env python3
"""miniyaml.py - tiny YAML-subset / JSON loader shared by the SOC 2 prep tools.

Library module, not a command. Supports nested maps, lists, scalars, inline
`{}` / `[]`, `#` comments. Input starting with `{` is parsed as JSON.
"""
from __future__ import annotations

import json
from typing import Any


def load(text: str) -> Any:
    """Return a dict, or raise ValueError when the text is not a mapping."""
    stripped = text.strip()
    if not stripped:
        raise ValueError("input is empty")
    if stripped.startswith("{"):
        try:
            doc = json.loads(stripped)
        except json.JSONDecodeError as e:
            raise ValueError(f"invalid JSON: {e}")
    else:
        doc = _parse(text)
    if not isinstance(doc, dict) or not doc:
        raise ValueError("input is not a YAML/JSON mapping with keys")
    return doc


def _parse(text: str) -> dict:
    lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        line = raw.split(" #", 1)[0] if " #" in raw else raw
        if line.lstrip().startswith("#"):
            continue
        line = line.rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        lines.append((indent, line[indent:]))
    if not lines:
        return {}
    result, _ = _block(lines, 0, lines[0][0])
    return result if isinstance(result, dict) else {}


def _block(lines, idx, indent):
    if idx >= len(lines) or lines[idx][0] < indent:
        return None, idx
    if lines[idx][1].startswith("- "):
        return _seq(lines, idx, lines[idx][0])
    return _map(lines, idx, lines[idx][0])


def _map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur, content = lines[idx]
        if cur < indent:
            break
        if cur > indent or ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        idx += 1
        if rest:
            out[key] = _scalar(rest)
        elif idx < len(lines) and lines[idx][0] > indent:
            value, idx = _block(lines, idx, lines[idx][0])
            out[key] = value if value is not None else {}
        else:
            out[key] = None
    return out, idx


def _seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur, content = lines[idx]
        if cur < indent or not content.startswith("- "):
            break
        rest = content[2:].strip()
        if rest and ":" in rest and not rest.startswith(('"', "'")):
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _map(synth, 0, indent + 2)
            out.append(value)
            idx = j
        else:
            out.append(_scalar(rest))
            idx += 1
    return out, idx


def _scalar(s: str):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    low = s.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    if low in ("null", "~", ""):
        return None
    if s == "{}":
        return {}
    if s == "[]":
        return []
    for cast in (int, float):
        try:
            return cast(s)
        except ValueError:
            pass
    return s
