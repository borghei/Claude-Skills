#!/usr/bin/env python3
"""
Release Notes Generator

Generates formatted release notes from structured JSON input.
Groups entries by category, formats into markdown or JSON output,
and flags entries that may need user-benefit rewriting.

Usage:
    python release_notes_generator.py --input changes.json --product-name "App" --version "2.0.0"
    python release_notes_generator.py --demo --product-name "App" --version "1.0.0"
    python release_notes_generator.py --input changes.json --format json --product-name "App" --version "2.0.0"

Input JSON format:
    {
        "entries": [
            {
                "title": "Dashboard caching",
                "description": "Dashboards now load up to 3x faster",
                "type": "improvement",
                "ticket_id": "PROJ-123"
            }
        ]
    }

Supported types: feature, improvement, bugfix, breaking, deprecation
"""

import argparse
import json
import sys
import re
from datetime import date
from typing import Any

# --- Constants ---

VALID_TYPES = {"feature", "improvement", "bugfix", "breaking", "deprecation"}

CATEGORY_MAP = {
    "feature": "New Features",
    "improvement": "Improvements",
    "bugfix": "Bug Fixes",
    "breaking": "Breaking Changes",
    "deprecation": "Deprecations",
}

CATEGORY_ORDER = ["feature", "improvement", "bugfix", "breaking", "deprecation"]

# Internal heuristics (not an external benchmark): patterns that suggest an entry is written
# for engineers rather than users. Each rule carries the fix to apply.
TECHNICAL_RULES = [
    ("engineering verb", re.compile(r"\b(?:refactor|implement|migrat|instrument|backport)\w*\b", re.IGNORECASE),
     "replace with what the user can now do or no longer suffers"),
    ("CamelCase identifier", re.compile(r"\b[A-Z][a-z]+[A-Z]\w+\b"),
     "name the screen or feature the user sees, not the class"),
    ("snake_case identifier", re.compile(r"\b\w+_\w+\b"),
     "name the setting as it is labelled in the product"),
    ("acronym", re.compile(r"\b(API|SDK|CLI|OAuth|SAML|SSO|JWT|gRPC|REST)\b"),
     "keep only if the audience is developers; otherwise say what it lets the user do"),
    ("internal term", re.compile(r"\b(null|undefined|exception|handler|module|endpoint|schema)\b", re.IGNORECASE),
     "describe the symptom or benefit in plain words"),
]

HYPE_RE = re.compile(
    r"\b(revolutionary|game[- ]changing|next[- ]generation|cutting[- ]edge|powered by ai|seamless(?:ly)?|supercharg\w*)\b",
    re.IGNORECASE)
ACTION_RE = re.compile(r"\b(update|use|switch|replace|migrate|move|upgrade|change|run|install|re-?authenticate|set|enable|disable)\b", re.IGNORECASE)
DATE_RE = re.compile(r"(\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{4}\b|\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\w* \d{1,2},? \d{4}\b|\bv?\d+\.\d+(?:\.\d+)?\b|\bin (?:this|the next) release\b|\bimmediately\b)", re.IGNORECASE)
MIN_WORDS = 5

DEMO_DATA: dict[str, Any] = {
    "entries": [
        {
            "title": "Team Workspaces",
            "description": "Create shared workspaces where your team can collaborate on projects in real time",
            "type": "feature",
            "ticket_id": "PROJ-201",
        },
        {
            "title": "Bulk CSV Import",
            "description": "Import up to 10,000 records at once using the new CSV bulk import tool",
            "type": "feature",
            "ticket_id": "PROJ-198",
        },
        {
            "title": "Faster Dashboard Loading",
            "description": "Dashboards now load up to 3x faster thanks to optimized data retrieval",
            "type": "improvement",
            "ticket_id": "PROJ-187",
        },
        {
            "title": "Improved Search Relevance",
            "description": "Search results now prioritize exact matches and recent items, making it easier to find what you need",
            "type": "improvement",
            "ticket_id": "PROJ-192",
        },
        {
            "title": "Export Date Range Fix",
            "description": "Report exports no longer fail when the selected date range includes days with no data",
            "type": "bugfix",
            "ticket_id": "PROJ-205",
        },
        {
            "title": "Notification Delivery Fix",
            "description": "Email notifications for overdue tasks are now delivered reliably within 5 minutes",
            "type": "bugfix",
            "ticket_id": "PROJ-210",
        },
        {
            "title": "API v2 Migration",
            "description": "The /v1/users endpoint has been replaced by /v2/users. Update your integrations before 30 June 2026.",
            "type": "breaking",
            "ticket_id": "PROJ-180",
        },
        {
            "title": "Legacy CSV Import",
            "description": "The single-record CSV import wizard will be removed in v4.0. Use the new bulk import tool instead.",
            "type": "deprecation",
            "ticket_id": "PROJ-199",
        },
    ]
}


def validate_entries(entries: list[dict]) -> list[str]:
    errors = []
    for i, entry in enumerate(entries):
        for k in ("title", "description"):
            if k in entry and not isinstance(entry[k], str):
                errors.append(f"Entry {i}: '{k}' must be text")
        if any(not isinstance(entry.get(k, ""), str) for k in ("title", "description")):
            continue
        if "title" not in entry or not entry["title"].strip():
            errors.append(f"Entry {i}: missing or empty 'title'")
        if "description" not in entry or not entry["description"].strip():
            errors.append(f"Entry {i}: missing or empty 'description'")
        if "type" not in entry:
            errors.append(f"Entry {i}: missing 'type'")
        elif not isinstance(entry["type"], str) or entry["type"] not in VALID_TYPES:
            errors.append(
                f"Entry {i}: invalid type '{entry['type']}'. "
                f"Valid types: {', '.join(sorted(VALID_TYPES))}"
            )
    return errors


def check_entry(entry: dict) -> list[dict]:
    """Return findings for one entry: each quotes the input, names the rule, gives a fix."""
    desc = entry["description"].strip()
    out = []
    for name, pattern, fix in TECHNICAL_RULES:
        found = sorted({m if isinstance(m, str) else m[0] for m in pattern.findall(desc)})
        if found:
            out.append({"rule": f"technical language ({name})", "quote": ", ".join(found),
                        "fix": fix})
    for m in sorted({h.lower() for h in HYPE_RE.findall(desc)}):
        out.append({"rule": "marketing hype", "quote": m,
                    "fix": "replace with the specific behavior, the plans it is on, and how to turn it off"})
    if len(desc.split()) < MIN_WORDS:
        out.append({"rule": f"description under {MIN_WORDS} words", "quote": desc,
                    "fix": "say what changed for the user and why it matters"})
    if entry["type"] in ("breaking", "deprecation"):
        if not ACTION_RE.search(desc):
            out.append({"rule": f"{entry['type']} entry without an action", "quote": desc,
                        "fix": "add what the user must do, e.g. 'Switch to <replacement> before <date>.'"})
        if not DATE_RE.search(desc):
            out.append({"rule": f"{entry['type']} entry without a date or version", "quote": desc,
                        "fix": "add when it takes effect, e.g. 'before 30 June 2026' or 'in v4.0'"})
    return out


def group_entries(entries: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {t: [] for t in CATEGORY_ORDER}
    for entry in entries:
        entry_type = entry["type"]
        groups[entry_type].append(entry)
    return groups


def verdict_line(n: int, entries: int) -> str:
    if n == 0:
        return "PASS: no findings"
    return f"FIX {n} finding{'s' if n != 1 else ''} in {entries} entr{'y' if entries == 1 else 'ies'}"


def format_markdown(
    groups: dict[str, list[dict]],
    product_name: str,
    version: str,
    release_date: str,
    findings: dict[str, list[dict]],
    demo: bool = False,
) -> str:
    lines = []
    if demo:
        lines.append("DEMO DATA (built-in sample entries, not your changes)")
        lines.append("")
    lines.append(f"# {product_name} v{version} Release Notes")
    lines.append("")
    lines.append(f"**Release Date:** {release_date}")
    lines.append("")
    lines.append("---")

    for entry_type in CATEGORY_ORDER:
        entries = groups[entry_type]
        if not entries:
            continue

        lines.append("")
        category_name = CATEGORY_MAP[entry_type]
        lines.append(f"## {category_name}")
        lines.append("")

        if entry_type == "breaking":
            lines.append("> **Action Required:** The following changes require updates on your end.")
            lines.append("")
        elif entry_type == "deprecation":
            lines.append("> **Planned Removal:** The following features will be removed in a future release.")
            lines.append("")

        for entry in entries:
            ticket = f" ({entry['ticket_id']})" if entry.get("ticket_id") else ""
            lines.append(f"- **{entry['title']}** -- {entry['description']}{ticket}")

        lines.append("")

    if findings:
        lines.append("---")
        lines.append("")
        lines.append("## Findings before you publish")
        lines.append("")
        for title, fs in findings.items():
            lines.append(f"- **{title}**")
            for f in fs:
                lines.append(f"  - {f['rule']}: \"{f['quote']}\" -> fix: {f['fix']}")
        lines.append("")

    n = sum(len(v) for v in findings.values())
    lines.append(verdict_line(n, len(findings)))
    lines.append("")

    return "\n".join(lines)


def format_json(
    groups: dict[str, list[dict]],
    product_name: str,
    version: str,
    release_date: str,
    findings: dict[str, list[dict]],
    demo: bool = False,
) -> str:
    output = {
        "product_name": product_name,
        "version": version,
        "release_date": release_date,
        "categories": {},
        "demo": demo,
        "entries_read": sum(len(v) for v in groups.values()),
        "verdict": verdict_line(sum(len(v) for v in findings.values()), len(findings)),
        "findings": findings,
    }

    for entry_type in CATEGORY_ORDER:
        entries = groups[entry_type]
        if entries:
            output["categories"][CATEGORY_MAP[entry_type]] = [
                {
                    "title": e["title"],
                    "description": e["description"],
                    "ticket_id": e.get("ticket_id", ""),
                }
                for e in entries
            ]

    return json.dumps(output, indent=2)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate formatted release notes from structured JSON input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Input JSON format:\n"
            '  { "entries": [\n'
            '    { "title": "...", "description": "...", "type": "feature", "ticket_id": "PROJ-1" }\n'
            "  ]}\n\n"
            "Supported types: feature, improvement, bugfix, breaking, deprecation\n\n"
            "Examples:\n"
            '  %(prog)s --input changes.json --product-name "Acme" --version "2.0.0"\n'
            '  %(prog)s --demo --product-name "Acme" --version "1.0.0"\n'
            '  %(prog)s --input changes.json --format json --product-name "Acme" --version "2.0.0"\n\n'
            "Exit codes: 0 notes written and clean, 1 notes written but entries have findings (jargon, hype,\nbreaking change without action/date), 2 missing file, invalid JSON, wrong shape or invalid entries."
        ),
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="Path to the JSON file (same as --input)")
    parser.add_argument(
        "--input",
        type=str,
        help="Path to JSON file containing release entries",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run with built-in demo data",
    )
    parser.add_argument(
        "--product-name",
        type=str,
        required=True,
        help="Product name for the release notes header",
    )
    parser.add_argument(
        "--version",
        type=str,
        required=True,
        help="Version string (e.g., 2.5.0)",
    )
    parser.add_argument(
        "--format",
        type=str,
        choices=["text", "json"],
        default="text",
        help="Output format: 'text' for markdown (default), 'json' for structured JSON",
    )
    parser.add_argument(
        "--date",
        type=str,
        default=None,
        help="Release date YYYY-MM-DD (default: today; pass it so the notes are reproducible)",
    )

    def _one_line_error(message: str) -> None:
        print(f"error: {message} (run with --help for usage)", file=sys.stderr)
        sys.exit(2)

    parser.error = _one_line_error  # type: ignore[method-assign]
    args = parser.parse_args()
    args.input = args.input or args.input_pos

    if not args.input and not args.demo:
        parser.error("provide an input file (or --input <file>) or --demo")
    if not args.product_name.strip():
        parser.error("--product-name must not be empty")
    if not args.version.strip():
        parser.error("--version must not be empty")

    if args.demo and not args.input:
        data = DEMO_DATA
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                data = json.load(f)
        except OSError as e:
            print(f"error: cannot read {args.input}: {e.strerror or e}", file=sys.stderr)
            sys.exit(2)
        except ValueError as e:
            print(f"error: invalid JSON in {args.input}: {e}", file=sys.stderr)
            sys.exit(2)

    entries = data.get("entries") if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries or not all(isinstance(e, dict) for e in entries):
        print("error: input must be a JSON object with a non-empty 'entries' list of objects", file=sys.stderr)
        sys.exit(2)
    if args.date:
        try:
            date.fromisoformat(args.date)
        except ValueError:
            print(f"error: --date must be YYYY-MM-DD, got {args.date!r}", file=sys.stderr)
            sys.exit(2)

    errors = validate_entries(entries)
    if errors:
        print("error: invalid entries: " + "; ".join(errors), file=sys.stderr)
        sys.exit(2)

    findings: dict[str, list[dict]] = {}
    for entry in entries:
        fs = check_entry(entry)
        if fs:
            findings.setdefault(entry["title"], []).extend(fs)

    groups = group_entries(entries)
    release_date = args.date or date.today().isoformat()

    if args.format == "json":
        output = format_json(groups, args.product_name, args.version, release_date, findings, args.demo)
    else:
        output = format_markdown(groups, args.product_name, args.version, release_date, findings, args.demo)

    print(output)
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    try:
        main()
    except (TypeError, ValueError, AttributeError, KeyError) as exc:  # field of the wrong type
        print(f"error: input has a field of the wrong type: {exc}", file=sys.stderr)
        sys.exit(2)
