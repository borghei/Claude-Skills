"""Shared loading, validation and heuristics for the procurement-optimizer tools.

Not a command. Imported by the three analysers so they validate input the same way.
Bad input raises InputError, which the tools turn into a one-line message and exit 2.
"""

import argparse
import json
import os
from typing import Any, Dict, List, Optional

# HEURISTICS, not published benchmarks. Typical-cadence starting points chosen by the
# skill author; override per run with --min-utilization. Categories not listed fall back
# to DEFAULT_BENCHMARK and the report says so.
CATEGORY_BENCHMARK: Dict[str, float] = {
    "crm": 0.85, "chat": 0.85, "collaboration": 0.85, "developer-tools": 0.80,
    "security": 0.90, "support": 0.85, "product-analytics": 0.60, "design": 0.70,
    "finance": 0.80, "knowledge-base": 0.50, "legal": 0.55, "whiteboard": 0.40,
    "hr": 0.40,
}
DEFAULT_BENCHMARK = 0.70
# Heuristic buffer kept above active usage when sizing a seat reduction.
SAFETY_BUFFER = 1.12


class InputError(Exception):
    """Unusable input: missing file, bad JSON, wrong shape or inconsistent numbers."""


def add_input_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("input_path", nargs="?", metavar="INPUT",
                        help="Path to the spend inventory JSON (or use --input)")
    parser.add_argument("--input", dest="input_opt", metavar="PATH",
                        help="Path to the spend inventory JSON")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", dest="json_alias", action="store_true",
                        help="Alias for --format json")


def resolve_input(args: argparse.Namespace) -> str:
    path = args.input_opt or args.input_path
    if not path:
        raise InputError("no input given: pass the inventory path as INPUT or --input")
    return path


def wanted_format(args: argparse.Namespace) -> str:
    return "json" if args.json_alias else args.format


def number(tool: Dict[str, Any], field: str, label: str, errors: List[str],
           required: bool = True, integer: bool = False,
           minimum: float = 0.0) -> Optional[float]:
    """Return a validated number or None; append a problem to `errors` when invalid."""
    if field not in tool or tool[field] is None:
        if required:
            errors.append(f"{label}: missing '{field}'")
        return None
    v = tool[field]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        errors.append(f"{label}: '{field}' must be a number, got {v!r}")
        return None
    if v != v or v in (float("inf"), float("-inf")):
        errors.append(f"{label}: '{field}' is not finite")
        return None
    if integer and float(v) != int(v):
        errors.append(f"{label}: '{field}' must be a whole number, got {v!r}")
        return None
    if v < minimum:
        errors.append(f"{label}: '{field}' must be >= {minimum:g}, got {v!r}")
        return None
    return float(v)


def load_inventory(path: str, required: List[str]) -> Dict[str, Any]:
    """Read and validate the inventory. `required` lists per-tool numeric/text fields."""
    if not os.path.isfile(path):
        raise InputError(f"input file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            payload = json.load(fh)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InputError(f"{path} is not valid JSON ({exc})")
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not isinstance(payload, dict):
        raise InputError("input JSON must be an object with a 'tools' array")
    tools = payload.get("tools")
    if not isinstance(tools, list) or not tools:
        raise InputError("input JSON must contain a non-empty 'tools' array")

    errors: List[str] = []
    for i, tool in enumerate(tools):
        if not isinstance(tool, dict):
            errors.append(f"tools[{i}] must be an object")
            continue
        name = tool.get("name")
        if not isinstance(name, str) or not name.strip():
            errors.append(f"tools[{i}]: missing 'name'")
            label = f"tools[{i}]"
        else:
            label = name
        for field in required:
            if field in ("category", "criticality"):
                if not isinstance(tool.get(field), str) or not tool[field].strip():
                    errors.append(f"{label}: missing '{field}'")
            elif field == "seats_purchased":
                number(tool, field, label, errors, integer=True, minimum=1)
            elif field in ("seats_active_30d", "seats_assigned"):
                number(tool, field, label, errors, integer=True)
            else:
                number(tool, field, label, errors)
        if "seats_assigned" in tool and "seats_assigned" not in required:
            number(tool, "seats_assigned", label, errors, integer=True)
        p = tool.get("seats_purchased")
        for f in ("seats_active_30d", "seats_assigned"):
            v = tool.get(f)
            if (isinstance(p, (int, float)) and not isinstance(p, bool)
                    and isinstance(v, (int, float)) and not isinstance(v, bool) and v > p):
                errors.append(f"{label}: '{f}' ({v}) exceeds seats_purchased ({p})")
    hc = payload.get("headcount")
    if hc is not None and (isinstance(hc, bool) or not isinstance(hc, (int, float)) or hc <= 0):
        errors.append(f"headcount must be a positive number, got {hc!r}")
    cur = payload.get("currency")
    if cur is not None and not isinstance(cur, str):
        errors.append("currency must be a string")
    if errors:
        more = f" (+{len(errors) - 1} more)" if len(errors) > 1 else ""
        raise InputError(f"{errors[0]}{more}")
    return payload


def currency(payload: Dict[str, Any]) -> str:
    return payload.get("currency") or "(currency not stated)"


def benchmark_for(category: str, override: float) -> Dict[str, Any]:
    """Benchmark with provenance: override, category heuristic, or the default heuristic."""
    if override > 0:
        return {"value": override, "source": "--min-utilization override"}
    if category in CATEGORY_BENCHMARK:
        return {"value": CATEGORY_BENCHMARK[category],
                "source": "category heuristic (skill author, not a published benchmark)"}
    return {"value": DEFAULT_BENCHMARK,
            "source": f"default heuristic ('{category}' has no category benchmark)"}


def recommended_seats(active: int, purchased: int) -> int:
    return min(max(int(active * SAFETY_BUFFER + 0.999), 1), purchased)
