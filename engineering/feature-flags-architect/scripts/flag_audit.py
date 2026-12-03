#!/usr/bin/env python3
"""
flag_audit.py — Audit feature flag references in a codebase.

Scans source files for flag-system SDK calls, extracts flag keys, optionally
cross-references against a flag-system export (JSON), and produces a debt
report with per-flag categorization and recommended actions.

Stdlib only. Text, markdown and JSON output.

Exit codes: 0 no flag debt, 1 debt found, 2 unusable input (bad path, nothing
scanned, unreadable or empty export, bad pattern or date).

Usage:
    python3 flag_audit.py --path ./src --flag-export ./flags.json
    python3 flag_audit.py --path ./src/checkout.ts --flag-export ./flags.json --format json
    python3 flag_audit.py --path . --owner-team growth-eng --format markdown
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# Patterns that match flag-system SDK calls across common providers.
# Each pattern captures the flag key as group 1.
SDK_CALL_PATTERNS = [
    # LaunchDarkly: client.variation("flag-key", ...), boolVariation(...), etc.
    re.compile(r"""(?:ld_?client|client)\.(?:bool_?|string_?|int_?|json_?|number_?)?variation\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    re.compile(r"""(?:ld_?client|client)\.(?:bool|string|int|json|number)Variation\(\s*["']([\w\.\-_]+)["']"""),
    # OpenFeature: client.getBooleanValue("flag-key", default, ctx)
    re.compile(r"""client\.get(?:Boolean|String|Integer|Number|Object)(?:Value|Details)\(\s*["']([\w\.\-_]+)["']"""),
    # Generic: flags.is_enabled("flag-key"), flag_client.evaluate("flag-key"), etc.
    re.compile(r"""(?:flags?|feature_?flags?|flag_?client|ff)\.(?:is_?enabled|evaluate|get_?variant|get_?value|variation|check)\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    # Statsig: Statsig.checkGate("gate-key"), getConfig("config-key")
    re.compile(r"""Statsig\.(?:check_?gate|get_?config|get_?experiment|get_?layer)\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    # Unleash: unleash.isEnabled("flag-key")
    re.compile(r"""unleash\.(?:is_?enabled|getVariant)\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    # Generic decorator: @feature_flag("flag-key")
    re.compile(r"""@(?:feature_?flag|flag|require_?flag|require_?entitlement)\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    # Homegrown and hook helpers: getFlag("x"), isFeatureEnabled("x"), useFlag("x"), get_feature_flag("x")
    re.compile(r"""\b(?:get|use|is|has)_?(?:feature_?)?flag(?:_?enabled|_?value)?\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    re.compile(r"""\bis_?feature_?enabled\(\s*["']([\w\.\-_]+)["']""", re.IGNORECASE),
    # OpenFeature React hooks: useBooleanFlagValue("x", false)
    re.compile(r"""\buse(?:Boolean|String|Number|Object)Flag(?:Value|Details)\(\s*["']([\w\.\-_]+)["']"""),
]

# Patterns for flag-key constants: SIGNUP_V2_FLAG = "flag.key.here"
CONSTANT_PATTERN = re.compile(
    r"""^\s*([A-Z][A-Z0-9_]*(?:FLAG|_FLAG|_KEY|_FF|FF_KEY))\s*[:=]\s*["']([\w\.\-_]+)["']""",
    re.MULTILINE,
)

# File extensions to scan
SCAN_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".java", ".kt", ".rb", ".rs", ".cs", ".php", ".scala"}

# Directories to skip
SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "env", ".env", "__pycache__", "dist", "build", "target", ".next", ".nuxt", "coverage", ".pytest_cache", ".mypy_cache"}


@dataclass
class FlagReference:
    path: str
    line: int
    flag_key: str
    matched_pattern: str
    context_snippet: str


@dataclass
class FlagRecord:
    """A single flag's status across code and (optionally) the control plane."""
    key: str
    type_declared: str = "unknown"
    owner: str = ""
    owner_status: str = "unknown"
    current_value_prod: str = "unknown"
    days_at_current_value: int | None = None
    code_references: list[dict[str, Any]] = field(default_factory=list)
    in_code: bool = False
    in_control_plane: bool = False
    category: str = "unknown"
    recommendation: str = ""
    removal_complexity: str = "unknown"


class _OneLineParser(argparse.ArgumentParser):
    """Argument errors print one line and exit 2 (no usage dump)."""

    def error(self, message):
        print(f"error: {message}", file=sys.stderr)
        sys.exit(2)


def parse_args() -> argparse.Namespace:
    p = _OneLineParser(
        description="Audit feature flag references in a codebase",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--path", required=True, help="Directory or single source file to scan")
    p.add_argument(
        "--flag-export",
        help="Optional path to flag-system export JSON. If provided, cross-references code refs against the control plane to find dead/stranded flags.",
    )
    p.add_argument(
        "--format",
        choices=["text", "json", "markdown", "human"],
        default="text",
        help="Output format (default: text; 'human' is an alias of text)",
    )
    p.add_argument("--json", action="store_true", help="Alias for --format json")
    p.add_argument("--output", help="Output file path. If omitted, writes to stdout.")
    p.add_argument(
        "--owner-team",
        help="Filter results to a specific owner team (matches owner field in flag-export)",
    )
    p.add_argument(
        "--as-of", help="Date (YYYY-MM-DD) to measure flag age from (default: today)",
    )
    p.add_argument(
        "--pattern", action="append", default=[],
        help="Extra regex for your SDK; group 1 must capture the flag key. Repeatable.",
    )
    p.add_argument(
        "--include-active",
        action="store_true",
        help="Include active/healthy flags in the report (default: only debt/issues)",
    )
    return p.parse_args()


def should_skip_dir(dirname: str) -> bool:
    return dirname in SKIP_DIRS or dirname.startswith(".")


def _rel(path: Path) -> str:
    try:
        return os.path.relpath(path)
    except ValueError:
        return str(path)


def scan_file(path: Path) -> list[FlagReference]:
    """Scan a single file for flag SDK calls and constant definitions."""
    refs: list[FlagReference] = []
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeDecodeError):
        return refs

    # Build a lookup of constant name → flag key so we can resolve indirect refs
    constants: dict[str, str] = {}
    for m in CONSTANT_PATTERN.finditer(text):
        constants[m.group(1)] = m.group(2)

    lines = text.splitlines()

    for pattern in SDK_CALL_PATTERNS:
        for m in pattern.finditer(text):
            line_no = text[: m.start()].count("\n") + 1
            flag_key = m.group(1)
            snippet = lines[line_no - 1].strip() if 0 < line_no <= len(lines) else ""
            refs.append(
                FlagReference(
                    path=_rel(path),
                    line=line_no,
                    flag_key=flag_key,
                    matched_pattern=pattern.pattern[:60] + "...",
                    context_snippet=snippet[:200],
                )
            )

    # Also resolve constants used as flag keys (single-pass heuristic)
    for const_name, flag_key in constants.items():
        # Find usages of the constant
        usage_pattern = re.compile(rf"\b{re.escape(const_name)}\b")
        for m in usage_pattern.finditer(text):
            # Skip the definition line itself
            line_no = text[: m.start()].count("\n") + 1
            snippet = lines[line_no - 1].strip() if 0 < line_no <= len(lines) else ""
            if "=" in snippet and snippet.split("=")[0].strip() == const_name:
                continue
            refs.append(
                FlagReference(
                    path=_rel(path),
                    line=line_no,
                    flag_key=flag_key,
                    matched_pattern=f"constant {const_name}",
                    context_snippet=snippet[:200],
                )
            )

    return refs


def scan_codebase(root: Path) -> tuple[list[FlagReference], int]:
    """Scan a file or directory. Returns (de-duplicated references, files scanned)."""
    all_refs: list[FlagReference] = []
    files = 0
    if root.is_file():
        candidates = [root] if root.suffix in SCAN_EXTENSIONS else []
    else:
        candidates = []
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if not should_skip_dir(d)]
            candidates += [Path(dirpath) / fn for fn in filenames if Path(fn).suffix in SCAN_EXTENSIONS]
    for c in candidates:
        files += 1
        all_refs.extend(scan_file(c))
    seen: set[tuple[str, int, str]] = set()
    unique: list[FlagReference] = []
    for r in all_refs:
        k = (r.path, r.line, r.flag_key)
        if k not in seen:
            seen.add(k)
            unique.append(r)
    return unique, files


def load_flag_export(export_path: Path) -> list[dict[str, Any]]:
    """
    Load a flag-system export. Supports several common shapes:
    - {"flags": [...]} (LaunchDarkly export)
    - {"items": [...]} (generic)
    - [...] (bare list)
    Each item should have at minimum: key/name, value/state, optionally type/tags/owner/lastModified.
    """
    data = json.loads(export_path.read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in ("flags", "items", "features", "data", "results"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError("could not find a flag list in the export (tried a bare list and the keys flags, items, features, data, results)")


HAVE_EXPORT = False  # set when --flag-export is given; orphan checks need it
AS_OF: datetime | None = None  # set by --as-of so ages are reproducible


def normalize_flag_record(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a flag-export entry into a canonical shape."""
    key = raw.get("key") or raw.get("name") or raw.get("id") or ""
    # Type
    tag_list = raw.get("tags", []) or []
    type_declared = "unknown"
    if "kind" in raw:
        type_declared = str(raw["kind"]).lower()
    for t in tag_list:
        for type_name in ("release", "ops", "experiment", "permission", "entitlement"):
            if type_name in str(t).lower():
                type_declared = "permission" if "entitlement" in str(t).lower() else type_name
                break
    # Current value
    current_value = raw.get("currentValue") or raw.get("value") or raw.get("state") or "unknown"
    if isinstance(current_value, dict):
        # nested form: {"prod": {"value": X}}
        if "prod" in current_value or "production" in current_value:
            current_value = current_value.get("prod") or current_value.get("production")
        if isinstance(current_value, dict):
            current_value = current_value.get("value", "unknown")
    # Days at value
    days = None
    last_mod = raw.get("lastModified") or raw.get("updated_at") or raw.get("modifiedAt")
    if last_mod:
        try:
            if isinstance(last_mod, (int, float)):
                # Unix timestamp (ms or s)
                ts = last_mod / 1000 if last_mod > 10**11 else last_mod
                dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            else:
                # ISO 8601
                dt = datetime.fromisoformat(str(last_mod).replace("Z", "+00:00"))
            days = ((AS_OF or datetime.now(timezone.utc)) - dt).days
        except (ValueError, TypeError):
            days = None
    # Owner
    owner = raw.get("owner") or raw.get("maintainer") or ""
    if isinstance(owner, dict):
        owner = owner.get("name") or owner.get("email") or owner.get("team") or ""
    return {
        "key": key,
        "type_declared": type_declared,
        "owner": str(owner),
        "current_value_prod": str(current_value),
        "days_at_current_value": days,
    }


def _value_state(value: str) -> str:
    """Return 'on', 'off', 'partial' or 'unknown' for a control-plane value."""
    v = value.strip().lower().rstrip("%")
    if v in ("true", "on", "enabled"):
        return "on"
    if v in ("false", "off", "disabled"):
        return "off"
    try:
        n = float(v)
    except ValueError:
        return "unknown"
    if n == 100 or (value.strip().lower() == "1"):
        return "on"
    if n == 0:
        return "off"
    return "partial"


STALE_DAYS = 30        # heuristic: a release flag untouched at 0/100% this long is stranded
CONFIG_DAYS = 180      # heuristic: a non-ops flag unchanged this long is configuration


def categorize(record: FlagRecord) -> tuple[str, str, str]:
    """
    Return (category, recommendation, removal_complexity).

    Categories:
      dead_unreferenced — in control plane, not in code
      orphan_reference  — in code, not in control plane
      stranded_at_0     — release flag off/0% for > 30 days (heuristic)
      stranded_at_100   — release flag on/100% for > 30 days (heuristic)
      permanent_should_be_config — non-ops flag unchanged > 180 days (heuristic)
      ghost_owner       — in control plane with no owner recorded
      active_healthy    — everything else
    """
    in_code = bool(record.code_references)
    in_cp = record.in_control_plane
    days = record.days_at_current_value
    state = _value_state(record.current_value_prod)
    type_ = record.type_declared.lower()
    k = record.key

    if in_cp and not in_code:
        return ("dead_unreferenced", f"Delete `{k}` in the flag console: no code reads it.", "trivial")

    if in_code and not in_cp and not HAVE_EXPORT:
        return ("active_healthy", "No flag export given, so this read cannot be checked against the control plane.", "n/a")

    if in_code and not in_cp:
        loc = record.code_references[0]
        return ("orphan_reference", f"`{k}` ({loc['path']}:{loc['line']}) is read in code but missing from the export, so it serves its default. Create it in the console or fix the key.", "low")

    if days is not None:
        if type_ == "release" and state == "on" and days > STALE_DAYS:
            return ("stranded_at_100", f"Release flag `{k}` at 100% for {days} days (> {STALE_DAYS}, heuristic). Delete the flag and keep the enabled branch at the reads listed below.", "medium")
        if type_ == "release" and state == "off" and days > STALE_DAYS:
            return ("stranded_at_0", f"Release flag `{k}` at 0% for {days} days (> {STALE_DAYS}, heuristic). Ship it with a ramp or delete flag and code.", "low")
        if type_ != "ops" and days > CONFIG_DAYS:
            return ("permanent_should_be_config", f"`{k}` ({type_}) unchanged {days} days (> {CONFIG_DAYS}, heuristic). Move the value to config or entitlements and delete the flag.", "medium")

    if not record.owner.strip():
        return ("ghost_owner", f"`{k}` has no owner in the export. Set an owner in the flag console.", "low")

    return ("active_healthy", "Active and healthy. No action.", "n/a")


def build_records(
    code_refs: list[FlagReference],
    flag_export: list[dict[str, Any]] | None,
    owner_filter: str | None,
) -> dict[str, FlagRecord]:
    by_key: dict[str, FlagRecord] = {}
    other_owner_keys: set[str] = set()
    if flag_export and owner_filter:
        for raw in flag_export:
            if isinstance(raw, dict):
                n = normalize_flag_record(raw)
                if n["key"] and n["owner"] != owner_filter:
                    other_owner_keys.add(n["key"])

    # Code references first
    for ref in code_refs:
        if ref.flag_key in other_owner_keys:
            continue
        rec = by_key.setdefault(ref.flag_key, FlagRecord(key=ref.flag_key))
        rec.in_code = True
        rec.code_references.append(
            {"path": ref.path, "line": ref.line, "snippet": ref.context_snippet}
        )

    # Then control-plane records
    if flag_export:
        for raw in flag_export:
            if not isinstance(raw, dict):
                continue
            norm = normalize_flag_record(raw)
            if owner_filter and norm["owner"] != owner_filter:
                continue
            key = norm["key"]
            if not key:
                continue
            rec = by_key.setdefault(key, FlagRecord(key=key))
            rec.in_control_plane = True
            rec.type_declared = norm["type_declared"]
            rec.owner = norm["owner"]
            rec.current_value_prod = norm["current_value_prod"]
            rec.days_at_current_value = norm["days_at_current_value"]

    # Categorize
    for rec in by_key.values():
        rec.category, rec.recommendation, rec.removal_complexity = categorize(rec)

    return by_key


PRIORITY = ["dead_unreferenced", "stranded_at_100", "stranded_at_0",
            "permanent_should_be_config", "ghost_owner", "orphan_reference"]


def debt_items(records: dict[str, FlagRecord]) -> list[FlagRecord]:
    return sorted((r for r in records.values() if r.category != "active_healthy"),
                  key=lambda r: (PRIORITY.index(r.category) if r.category in PRIORITY else 99, r.key))


def verdict(records: dict[str, FlagRecord]) -> str:
    n = len(debt_items(records))
    return f"FIX {n} flag{'s' if n != 1 else ''} with debt" if n else "PASS: no flag debt found"


def next_actions(records: dict[str, FlagRecord]) -> list[str]:
    """At most three actions, one per category, highest-priority category first."""
    out: list[str] = []
    for cat in PRIORITY:
        items = [r for r in debt_items(records) if r.category == cat]
        if items:
            keys = ", ".join(f"`{r.key}`" for r in items[:3])
            out.append(f"{cat} ({len(items)}): {items[0].recommendation} Flags: {keys}.")
        if len(out) == 3:
            break
    return out


def build_summary(records: dict[str, FlagRecord], info: dict[str, Any]) -> dict[str, Any]:
    by_cat: dict[str, int] = {}
    for r in records.values():
        by_cat[r.category] = by_cat.get(r.category, 0) + 1
    return {
        "total_flags": len(records),
        "flags_in_code": sum(1 for r in records.values() if r.in_code),
        "flags_in_control_plane": sum(1 for r in records.values() if r.in_control_plane),
        "by_category": by_cat,
        "recommended_immediate_removals": by_cat.get("dead_unreferenced", 0),
        "recommended_after_review": (
            by_cat.get("stranded_at_100", 0) + by_cat.get("stranded_at_0", 0)
            + by_cat.get("permanent_should_be_config", 0) + by_cat.get("ghost_owner", 0)
        ),
        "flags_with_unknown_age": sum(1 for r in records.values() if r.in_control_plane and r.days_at_current_value is None),
        "read": info,
    }


def read_line(info: dict[str, Any]) -> str:
    parts = [f"{info['files_scanned']} source file(s) scanned, {info['code_references']} flag read(s) found"]
    if info.get("export_entries") is not None:
        parts.append(f"{info['export_entries']} export entr{'y' if info['export_entries'] == 1 else 'ies'} read"
                     + (f", {info['export_unusable']} unusable (not an object or no key)" if info["export_unusable"] else ""))
    else:
        parts.append("no flag export given (dead and stranded checks skipped)")
    return "; ".join(parts)


def render_json(records, include_active, info) -> str:
    items = [r for r in records.values() if include_active or r.category != "active_healthy"]
    items.sort(key=lambda r: (r.category, r.key))
    out = {
        "verdict": verdict(records),
        "summary": build_summary(records, info),
        "next_actions": next_actions(records),
        "flags": [asdict(r) for r in items],
    }
    return json.dumps(out, indent=2, default=str)


def render_markdown(records, include_active, info) -> str:
    summary = build_summary(records, info)
    out: list[str] = ["# Feature Flag Audit Report", "", f"_Read: {read_line(info)}._", "", "## Summary", ""]
    out.append(f"- **Total flags tracked**: {summary['total_flags']}")
    out.append(f"- **Flags in code**: {summary['flags_in_code']}")
    out.append(f"- **Flags in control plane**: {summary['flags_in_control_plane']}")
    out.append(f"- **Immediate removals (zero risk)**: {summary['recommended_immediate_removals']}")
    out.append(f"- **Removals after review**: {summary['recommended_after_review']}")
    if summary["flags_with_unknown_age"]:
        out.append(f"- **Age unknown (no lastModified in export)**: {summary['flags_with_unknown_age']}; stale checks skipped for these")
    out += ["", "### By category", "", "| Category | Count |", "|----------|-------|"]
    for cat, n in sorted(summary["by_category"].items(), key=lambda kv: -kv[1]):
        out.append(f"| {cat} | {n} |")
    out.append("")
    items = [r for r in records.values() if include_active or r.category != "active_healthy"]
    if items:
        out += ["## Debt items", ""]
        for cat in PRIORITY + (["active_healthy"] if include_active else []):
            cat_items = sorted((r for r in items if r.category == cat), key=lambda r: r.key)
            if not cat_items:
                continue
            out += [f"### {cat} ({len(cat_items)})", "",
                    "| Flag | Type | Owner | Current | Days | Refs | Fix |",
                    "|------|------|-------|---------|------|------|-----|"]
            for r in cat_items:
                days = str(r.days_at_current_value) if r.days_at_current_value is not None else "unknown"
                out.append(f"| `{r.key}` | {r.type_declared} | {r.owner[:30] or 'none'} | {r.current_value_prod[:15]} | {days} | {len(r.code_references)} | {r.recommendation} |")
            out.append("")
    acts = next_actions(records)
    if acts:
        out += ["## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(acts, 1)] + [""]
    out.append(verdict(records))
    return "\n".join(out)


def render_text(records, include_active, info) -> str:
    summary = build_summary(records, info)
    lines = ["FEATURE FLAG AUDIT", "=" * 60, f"Read: {read_line(info)}", "",
             f"Total flags:                  {summary['total_flags']}",
             f"In code:                      {summary['flags_in_code']}",
             f"In control plane:             {summary['flags_in_control_plane']}",
             f"Immediate removal candidates: {summary['recommended_immediate_removals']}",
             f"After-review candidates:      {summary['recommended_after_review']}"]
    if summary["flags_with_unknown_age"]:
        lines.append(f"Age unknown:                  {summary['flags_with_unknown_age']} (stale checks skipped)")
    lines += ["", "By category:"]
    for cat, n in sorted(summary["by_category"].items(), key=lambda kv: -kv[1]):
        lines.append(f"  {cat:<35} {n}")
    items = [r for r in records.values() if include_active or r.category != "active_healthy"]
    items.sort(key=lambda r: (PRIORITY.index(r.category) if r.category in PRIORITY else 99, r.key))
    for r in items:
        days = r.days_at_current_value if r.days_at_current_value is not None else "unknown"
        lines += [f"\n[{r.category}] {r.key}",
                  f"  Type: {r.type_declared}   Owner: {r.owner or 'none'}   Value(prod): {r.current_value_prod}   Days at value: {days}",
                  f"  Fix:  {r.recommendation}"]
        for ref in r.code_references[:3]:
            lines.append(f"    @ {ref['path']}:{ref['line']}  {ref['snippet'][:80]}")
        if len(r.code_references) > 3:
            lines.append(f"    ... and {len(r.code_references) - 3} more reads")
    acts = next_actions(records)
    if acts:
        lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(acts, 1)]
    lines += ["", verdict(records)]
    return "\n".join(lines)


def fail(msg: str) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return 2


def main() -> int:
    args = parse_args()
    if args.json:
        args.format = "json"
    if args.format == "human":
        args.format = "text"

    for extra in args.pattern:
        try:
            pat = re.compile(extra)
        except re.error as exc:
            return fail(f"invalid --pattern {extra!r}: {exc}")
        if pat.groups < 1:
            return fail(f"--pattern {extra!r} needs a capture group for the flag key")
        SDK_CALL_PATTERNS.append(pat)
    global AS_OF
    if args.as_of:
        try:
            AS_OF = datetime.fromisoformat(args.as_of).replace(tzinfo=timezone.utc)
        except ValueError:
            return fail(f"invalid --as-of {args.as_of!r} (use YYYY-MM-DD)")
    if not args.path.strip():
        return fail("--path is empty; give a source file or directory")
    root = Path(args.path).resolve()
    if not root.exists():
        return fail(f"path not found: {root}")

    code_refs, files = scan_codebase(root)

    flag_export = None
    export_unusable = 0
    if args.flag_export:
        try:
            flag_export = load_flag_export(Path(args.flag_export))
        except (OSError, ValueError, UnicodeDecodeError) as exc:  # JSONDecodeError is a ValueError
            return fail(f"cannot read flag export {args.flag_export}: {exc}")
        usable = [r for r in flag_export if isinstance(r, dict) and normalize_flag_record(r)["key"]]
        export_unusable = len(flag_export) - len(usable)
        if not usable:
            return fail(f"flag export {args.flag_export} has no entries with a key")
        if args.owner_team and not any(normalize_flag_record(r)["owner"] == args.owner_team for r in usable):
            return fail(f"no export entry has owner {args.owner_team!r}")
    elif files == 0:
        return fail(f"no source files with a known extension under {root} and no --flag-export: nothing to audit")

    info = {"files_scanned": files, "code_references": len(code_refs),
            "export_entries": len(flag_export) if flag_export is not None else None,
            "export_unusable": export_unusable}
    if not code_refs and flag_export is None:
        return fail(f"scanned {files} file(s) and found no flag reads; pass --pattern for your SDK or --flag-export")

    global HAVE_EXPORT
    HAVE_EXPORT = flag_export is not None
    records = build_records(code_refs, flag_export, args.owner_team)

    if args.format == "json":
        out = render_json(records, args.include_active, info)
    elif args.format == "markdown":
        out = render_markdown(records, args.include_active, info)
    else:
        out = render_text(records, args.include_active, info)

    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
        print(verdict(records))
    else:
        print(out)

    return 1 if debt_items(records) else 0


if __name__ == "__main__":
    sys.exit(main())
