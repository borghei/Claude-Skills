"""Shared helpers for the commercial-policy tools: a small YAML reader and a strict deal-CSV reader.

Imported by the three commands; not a command itself. Stdlib only.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any


class InputError(Exception):
    """Unusable input: the caller prints one line and exits 2."""


# --------------------------------------------------------------------------- YAML (subset)

def parse_yaml(text: str) -> dict[str, Any]:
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
    result, _ = _parse_block(lines, 0, 0)
    return result if isinstance(result, dict) else {}


def _parse_block(lines, idx, indent):
    if idx >= len(lines):
        return None, idx
    first_indent = lines[idx][0]
    if first_indent < indent:
        return None, idx
    if lines[idx][1].startswith("- "):
        return _parse_seq(lines, idx, first_indent)
    return _parse_map(lines, idx, first_indent)


def _parse_map(lines, idx, indent):
    out: dict[str, Any] = {}
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent:
            break
        if cur_indent > indent or ":" not in content:
            idx += 1
            continue
        key, _, rest = content.partition(":")
        key = key.strip().strip('"').strip("'")
        rest = rest.strip()
        if rest:
            out[key] = _scalar(rest)
            idx += 1
        else:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out[key] = value if value is not None else {}
            else:
                out[key] = {}
    return out, idx


def _parse_seq(lines, idx, indent):
    out: list[Any] = []
    while idx < len(lines):
        cur_indent, content = lines[idx]
        if cur_indent < indent or not content.startswith("- "):
            break
        rest = content[2:].strip()
        if not rest:
            idx += 1
            if idx < len(lines) and lines[idx][0] > indent:
                value, idx = _parse_block(lines, idx, lines[idx][0])
                out.append(value if value is not None else {})
            else:
                out.append(None)
        elif ":" in rest:
            synth = [(indent + 2, rest)]
            j = idx + 1
            while j < len(lines) and lines[j][0] > indent:
                synth.append(lines[j])
                j += 1
            value, _ = _parse_map(synth, 0, indent + 2)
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
    for conv in (int, float):
        try:
            return conv(s)
        except ValueError:
            pass
    return s


def load_yaml_file(path: str, what: str) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {what} {path}: {e}")
    data = parse_yaml(text)
    if not data:
        raise InputError(f"{what} {path} has no key: value pairs (empty or not YAML)")
    return data


# --------------------------------------------------------------------------- deals CSV

NUMERIC = {
    "acv": (0.0, None, "must be above 0"),
    "discount_pct": (0.0, 100.0, "must be between 0 and 100"),
    "payment_terms_days": (0.0, 730.0, "must be between 0 and 730 days"),
    "contract_length_months": (1.0, 240.0, "must be between 1 and 240 months"),
    "liability_cap_multiplier": (0.0, 100.0, "must be between 0 and 100 (x annual fees)"),
}
FLAGS = ("mfn_requested", "custom_legal_terms", "custom_sla", "approval_recorded")
TRUE = {"yes", "true", "1", "y"}
FALSE = {"no", "false", "0", "n", ""}


def read_deals(path: str, required: tuple[str, ...]) -> tuple[list[dict[str, Any]], list[dict[str, str]], list[str]]:
    """Return (rows, invalid, columns). Blank numeric cells are None (missing), never a default.

    Blank flag cells count as "no" (the usual CRM export), any other non-yes/no value is invalid.
    Invalid rows are reported, not silently coerced. Raises InputError for an unusable file.
    """
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            raw_rows = list(reader)
            header = [h.strip().lower() for h in (reader.fieldnames or []) if h is not None]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise InputError(f"cannot read deals CSV {path}: {e}")
    if not header:
        raise InputError(f"{path} is empty: expected a CSV with a header row")
    missing = [c for c in required if c not in header]
    if missing:
        raise InputError(f"{path} lacks required column(s): {', '.join(missing)} (found: {', '.join(header)})")
    if not raw_rows:
        raise InputError(f"{path} has a header but no deal rows")

    rows: list[dict[str, Any]] = []
    invalid: list[dict[str, str]] = []
    for n, raw in enumerate(raw_rows, start=2):
        rec = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k is not None}
        deal_id = rec.get("deal_id") or f"row{n}"
        out: dict[str, Any] = {"deal_id": deal_id, "line": n, "segment": rec.get("segment") or None}
        problems: list[str] = []
        for col, (lo, hi, msg) in NUMERIC.items():
            if col not in header:
                out[col] = None
                continue
            cell = rec.get(col, "")
            if cell == "":
                out[col] = None
                continue
            try:
                val = float(cell.replace(",", "").replace("$", ""))
            except ValueError:
                problems.append(f"{col}={cell!r} is not a number")
                out[col] = None
                continue
            bad = (val < lo) or (hi is not None and val > hi) or (col in ("acv", "contract_length_months") and val < lo)
            if col == "acv" and val <= 0:
                bad = True
            if bad:
                problems.append(f"{col}={cell!r} {msg}")
                out[col] = None
            else:
                out[col] = val
        for col in FLAGS:
            if col not in header:
                out[col] = None
                continue
            cell = rec.get(col, "").lower()
            if cell in TRUE:
                out[col] = True
            elif cell in FALSE:
                out[col] = False
            else:
                problems.append(f"{col}={rec.get(col)!r} is not yes/no")
                out[col] = None
        if problems:
            invalid.append({"deal_id": deal_id, "line": str(n), "problem": "; ".join(problems)})
        else:
            rows.append(out)
    return rows, invalid, header
