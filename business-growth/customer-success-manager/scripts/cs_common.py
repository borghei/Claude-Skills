#!/usr/bin/env python3
"""Shared helpers for the customer-success tools (library module, not a command).

Input loading, exit-code contract and tolerant numeric reads. Exit codes used by
every tool: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import math
import sys
from typing import Any, Dict, List, Optional, Tuple


def die(message: str) -> None:
    """Print a one-line BLOCKED message to stderr and exit 2."""
    print(f"BLOCKED: {message}", file=sys.stderr)
    sys.exit(2)


def add_standard_args(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Add the input/--format/--json arguments shared by every tool."""
    parser.epilog = "Exit codes: 0 clean, 1 findings to act on, 2 unusable input."
    parser.add_argument("input_file", nargs="?", help="JSON file with a top-level 'customers' list")
    parser.add_argument("--input", dest="input_opt", help="same as the positional input file")
    parser.add_argument("--format", choices=["text", "json"], default="text", dest="fmt",
                        help="output format (default: text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    return parser


def parse_args(parser: argparse.ArgumentParser) -> Tuple[argparse.Namespace, str]:
    args = parser.parse_args()
    path = args.input_opt or args.input_file
    if not path:
        die("no input file given (pass it positionally or with --input)")
    if args.json:
        args.fmt = "json"
    return args, path


def load_customers(path: str) -> List[Dict[str, Any]]:
    """Read and validate the input file; exit 2 on anything unusable."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = handle.read()
    except OSError as exc:
        die(f"cannot read {path}: {exc.strerror or exc}")
    except UnicodeDecodeError:
        die(f"{path} is not UTF-8 text")
    try:
        data = json.loads(raw)
    except ValueError as exc:
        die(f"{path} is not valid JSON: {exc}")
    customers = data if isinstance(data, list) else (data.get("customers") if isinstance(data, dict) else None)
    if not isinstance(customers, list):
        die(f"{path} needs a top-level 'customers' list")
    if not customers:
        die(f"{path} has an empty 'customers' list")
    for index, record in enumerate(customers, 1):
        if not isinstance(record, dict):
            die(f"customers[{index}] in {path} is not an object")
    return customers


class Section:
    """Tolerant reader for one nested object. Missing values stay missing."""

    def __init__(self, customer: Dict[str, Any], name: str, invalid: List[str]):
        raw = customer.get(name)
        if raw is not None and not isinstance(raw, dict):
            invalid.append(f"{name}={raw!r} (expected an object)")
            raw = None
        self.data: Dict[str, Any] = raw or {}
        self.name = name
        self.invalid = invalid

    def has_any(self) -> bool:
        return bool(self.data)

    def num(self, key: str) -> Optional[float]:
        value = self.data.get(key)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            self.invalid.append(f"{self.name}.{key}={value!r} (expected a number)")
            return None
        return float(value)

    def flag(self, key: str) -> Optional[bool]:
        value = self.data.get(key)
        if value is None:
            return None
        if not isinstance(value, bool):
            self.invalid.append(f"{self.name}.{key}={value!r} (expected true/false)")
            return None
        return value

    def text(self, key: str) -> Optional[str]:
        value = self.data.get(key)
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            self.invalid.append(f"{self.name}.{key}={value!r} (expected text)")
            return None
        return value.strip().lower()


def top_number(customer: Dict[str, Any], key: str, invalid: List[str]) -> Optional[float]:
    value = customer.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        invalid.append(f"{key}={value!r} (expected a number)")
        return None
    return float(value)


def ident(customer: Dict[str, Any], index: int) -> Tuple[str, str]:
    cid = customer.get("customer_id")
    name = customer.get("name")
    cid = str(cid) if cid not in (None, "") else f"record-{index}"
    name = str(name) if name not in (None, "") else cid
    return cid, name


def clamp(value: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, value))


def money(value: float) -> str:
    return f"${value:,.0f}"
