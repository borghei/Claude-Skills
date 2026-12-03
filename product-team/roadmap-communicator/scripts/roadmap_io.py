#!/usr/bin/env python3
"""roadmap_io.py - shared loading and validation helpers (library, not a command)."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

BANDS = ("commit", "plan", "aspire", "strategic intent")
BAND_ALIASES = {"strategic": "strategic intent"}
WINDOWS = ("Now", "Next", "Later")


class InputError(Exception):
    """Unusable input; the message is printed as one line, exit 2."""


def parse_date(s: Any) -> date | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def norm_band(v: Any) -> str | None:
    if not isinstance(v, str):
        return None
    v = v.strip().lower()
    v = BAND_ALIASES.get(v, v)
    return v if v in BANDS else None


def load_json(path: str, label: str = "input") -> Any:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise InputError(f"cannot read {label} {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError(f"{label} {path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{label} {path} is empty")
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{label} {path} is not valid JSON: {e}")


def load_roadmap(path: str, label: str = "roadmap") -> dict[str, Any]:
    data = load_json(path, label)
    if not isinstance(data, dict):
        raise InputError(f"{label} {path}: top level must be a JSON object")
    themes = data.get("themes")
    if not isinstance(themes, list) or not themes:
        raise InputError(f'{label} {path}: needs a non-empty "themes" list')
    count = 0
    for t in themes:
        if not isinstance(t, dict):
            raise InputError(f"{label} {path}: every theme must be an object")
        inits = t.get("initiatives")
        if inits is None:
            continue
        if not isinstance(inits, list) or not all(isinstance(i, dict) for i in inits):
            raise InputError(f'{label} {path}: "initiatives" must be a list of objects')
        count += len(inits)
    if count == 0:
        raise InputError(f"{label} {path}: no initiatives found under any theme")
    return data


def emit(text: str, output: str | None) -> None:
    if output:
        Path(output).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {output}")
    else:
        print(text)
