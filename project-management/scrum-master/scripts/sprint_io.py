#!/usr/bin/env python3
"""Shared input and output helpers for the scrum-master tools (library, not a command)."""

import json
import math
from typing import Any, Dict, List, Tuple


class InputError(Exception):
    """Unusable input: the tool prints one line and exits 2."""


def load_object(path: str, sample: str = "sample_sprint_data.json") -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        raise InputError(f"file '{path}' not found")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read '{path}': {exc}")
    if not text.strip():
        raise InputError(f"'{path}' is empty")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON in '{path}': {exc}")
    if not isinstance(data, dict):
        raise InputError(f"top level must be a JSON object (see assets/{sample})")
    return data


def number(value: Any):
    """Return a finite float, or None for missing, non-numeric, boolean or NaN values."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return float(value)


def clean_sprints(data: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Keep sprint records that carry numeric sprint_number, planned_points (>0) and
    completed_points (>=0). Returns (records, notes about skipped records)."""
    raw = data.get("sprints")
    if not isinstance(raw, list):
        raise InputError("no 'sprints' list found (see assets/sample_sprint_data.json)")
    kept: List[Dict[str, Any]] = []
    notes: List[str] = []
    seen = set()
    for index, record in enumerate(raw, 1):
        label = f"sprints[{index}]"
        if not isinstance(record, dict):
            notes.append(f"{label}: skipped, not an object")
            continue
        missing = [k for k in ("sprint_number", "planned_points", "completed_points")
                   if number(record.get(k)) is None]
        if missing:
            notes.append(f"{label}: skipped, missing or non-numeric {', '.join(missing)}")
            continue
        if record["planned_points"] <= 0 or record["completed_points"] < 0:
            notes.append(f"{label}: skipped, planned_points must be > 0 and completed_points >= 0")
            continue
        if record["sprint_number"] in seen:
            notes.append(f"{label}: skipped, duplicate sprint_number {record['sprint_number']}")
            continue
        seen.add(record["sprint_number"])
        kept.append(record)
    if not kept:
        detail = "; ".join(notes[:3]) if notes else "the list is empty"
        raise InputError(f"no usable sprints ({detail})")
    return kept, notes


def finding(rule: str, quote: str, threshold: str, fix: str) -> Dict[str, str]:
    return {"rule": rule, "quote": quote, "threshold": threshold, "fix": fix}


def verdict(findings: List[Dict[str, str]]) -> str:
    return "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"


def render_findings(findings: List[Dict[str, str]], limit_actions: int = 3) -> List[str]:
    lines = ["FINDINGS", "-" * 30]
    if not findings:
        lines.append("None.")
        return lines
    for i, f in enumerate(findings, 1):
        lines.append(f"{i}. [{f['rule']}] {f['quote']}")
        lines.append(f"   Threshold: {f['threshold']}")
        lines.append(f"   Fix: {f['fix']}")
    lines.append("")
    lines.append(f"NEXT ACTIONS (top {min(limit_actions, len(findings))})")
    lines.append("-" * 30)
    for i, f in enumerate(findings[:limit_actions], 1):
        lines.append(f"{i}. {f['fix']}")
    return lines
