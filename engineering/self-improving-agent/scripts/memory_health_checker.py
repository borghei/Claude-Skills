#!/usr/bin/env python3
"""Check memory system health: line counts, stale entries, contradictions.

Scans MEMORY.md and related files for health issues including line limit
violations, stale references, duplicate entries, and promotion candidates.
Produces an actionable health report.

Usage:
    python memory_health_checker.py --memory ./MEMORY.md
    python memory_health_checker.py --memory ./MEMORY.md --rules ./.claude/rules/
    python memory_health_checker.py --memory ./MEMORY.md --json
"""

import argparse
import os
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

from common import add_format, die, finish

# Limits below are internal heuristics (200 lines matches how much of an index Claude Code loads).
MEMORY_LINE_LIMIT = 200
TOPIC_FILE_LINE_LIMIT = 100
STALE_AGE_DAYS = 90
PROMOTION_THRESHOLD = 3
# Index-style memory (Claude Code auto-memory): "- [Title](topic.md) — hook", one pointer per line
INDEX_LINE = re.compile(r"^\s*[-*]\s*\[([^\]]+)\]\(([^)\s]+\.md)\)")


def load_topic_entries(path, lines):
    """Turn index pointer lines into entries read from the linked topic files (frontmatter + body)."""
    entries, base = [], Path(path).parent
    for i, line in enumerate(lines, 1):
        m = INDEX_LINE.match(line)
        if not m:
            continue
        target = base / m.group(2)
        entry = {"title": m.group(1).strip(), "start_line": i, "end_line": i, "content_lines": [],
                 "metadata": {}, "topic_file": str(target)}
        if not target.is_file():
            entry["metadata"]["broken_pointer"] = m.group(2)
        else:
            body = target.read_text(encoding="utf-8").split("\n")
            if body and body[0].strip() == "---" and "---" in [b.strip() for b in body[1:]]:
                end = 1 + [b.strip() for b in body[1:]].index("---")
                for fm in body[1:end]:
                    key, _, value = fm.partition(":")
                    if value:
                        entry["metadata"][key.strip().lower()] = value.strip()
                body = body[end + 1:]
            entry["content_lines"] = body
            entry["age_days"] = (datetime.now() - datetime.fromtimestamp(target.stat().st_mtime)).days
        entries.append(entry)
    return entries


def load_memory_file(path):
    """Load and parse a memory file into structured entries."""
    if not os.path.exists(path):
        return {"path": path, "exists": False, "lines": 0, "entries": []}

    content = Path(path).read_text(encoding="utf-8")
    lines = content.split("\n")
    entries = []
    current_entry = None

    for i, line in enumerate(lines, 1):
        # Detect entry headers (## Learning: or ## heading)
        if line.startswith("## "):
            if current_entry:
                current_entry["end_line"] = i - 1
                entries.append(current_entry)
            current_entry = {
                "title": line.lstrip("# ").strip(),
                "start_line": i,
                "end_line": None,
                "content_lines": [],
                "metadata": {},
            }
        elif current_entry:
            current_entry["content_lines"].append(line)
            # Extract metadata from key-value lines
            kv_match = re.match(r"\*\*(\w[\w\s]*)\*\*:\s*(.+)", line)
            if kv_match:
                key = kv_match.group(1).strip().lower()
                value = kv_match.group(2).strip()
                current_entry["metadata"][key] = value

    if current_entry:
        current_entry["end_line"] = len(lines)
        entries.append(current_entry)
    entries += load_topic_entries(path, lines)

    return {
        "path": str(path),
        "exists": True,
        "lines": len(lines),
        "entries": entries,
    }


def load_rules(rules_dir):
    """Load existing promoted rules for comparison."""
    rules = []
    rules_path = Path(rules_dir)
    if not rules_path.exists():
        return rules

    for rule_file in rules_path.glob("*.md"):
        content = rule_file.read_text(encoding="utf-8")
        rules.append({
            "file": str(rule_file),
            "content": content,
            "tokens": set(re.findall(r"[a-zA-Z_]{3,}", content.lower())),
        })

    return rules


def classify_entry(entry, existing_rules, all_entries):
    """Classify a memory entry into PROMOTE, CONSOLIDATE, STALE, KEEP, or EXTRACT."""
    title = entry["title"].lower()
    metadata = entry["metadata"]
    content_text = " ".join(entry["content_lines"]).lower()
    entry_tokens = set(re.findall(r"[a-zA-Z_]{3,}", content_text))

    issues = []
    classification = "KEEP"

    # Check recurrence for promotion
    recurrence_str = metadata.get("recurrence", "")
    recurrence_count = 0
    match = re.search(r"(\d+)", recurrence_str)
    if match:
        recurrence_count = int(match.group(1))

    if recurrence_count >= PROMOTION_THRESHOLD:
        classification = "PROMOTE"
        issues.append(f"Recurrence {recurrence_count} meets promotion threshold ({PROMOTION_THRESHOLD})")

    # Check for explicit action metadata
    action = metadata.get("action", "").upper()
    if action == "PROMOTE":
        classification = "PROMOTE"
    elif action == "EXTRACT":
        classification = "EXTRACT"

    # Index pointers: a missing topic file is stale; an old one is worth a re-check
    if metadata.get("broken_pointer"):
        issues.append(f"Pointer to missing topic file: {metadata['broken_pointer']}")
        classification = "STALE"
    elif entry.get("age_days", 0) > STALE_AGE_DAYS:
        issues.append(f"Topic file unchanged for {entry['age_days']} days; check it still holds")

    # Check for stale entries (references to deleted files, old dates)
    confidence = metadata.get("confidence", "").lower()
    if confidence == "low":
        issues.append("Low confidence entry")
        if classification == "KEEP":
            classification = "STALE"

    # Check for duplicates / consolidation candidates
    for other in all_entries:
        if other is entry:
            continue
        other_tokens = set(re.findall(r"[a-zA-Z_]{3,}", " ".join(other["content_lines"]).lower()))
        if entry_tokens and other_tokens:
            overlap = len(entry_tokens & other_tokens) / max(len(entry_tokens | other_tokens), 1)
            if overlap > 0.6:
                if classification in ("KEEP", "STALE"):
                    classification = "CONSOLIDATE"
                issues.append(f"Similar to entry: {other['title'][:40]}")
                break

    # Check if already promoted (redundant in memory)
    for rule in existing_rules:
        overlap = len(entry_tokens & rule["tokens"]) / max(len(entry_tokens | rule["tokens"]), 1)
        if overlap > 0.5:
            classification = "STALE"
            issues.append(f"Already promoted to: {rule['file']}")
            break

    return {
        "title": entry["title"],
        "start_line": entry["start_line"],
        "classification": classification,
        "recurrence": recurrence_count,
        "issues": issues,
        "fix": fix_for(classification, entry, metadata),
    }


def fix_for(classification, entry, metadata):
    line = entry["start_line"]
    if classification == "STALE" and metadata.get("broken_pointer"):
        return (f"Delete line {line} of the index, or create {metadata['broken_pointer']} with the lesson it should hold.")
    if classification == "STALE":
        return f"Delete or rewrite '{entry['title'][:40]}' (line {line}); it is low-confidence or already promoted."
    if classification == "CONSOLIDATE":
        return f"Merge '{entry['title'][:40]}' (line {line}) into the entry it duplicates, then delete one."
    if classification == "PROMOTE":
        return (f"python3 scripts/rule_promoter.py --memory <MEMORY.md> --entry-title \"{entry['title'][:40]}\" --dry-run")
    if classification == "EXTRACT":
        return f"Move '{entry['title'][:40]}' into its own skill, then remove it from memory."
    return ""


def check_constraints(memory_data, topic_files):
    """Check system-wide constraints."""
    violations = []

    if memory_data["lines"] > MEMORY_LINE_LIMIT:
        violations.append({
            "type": "line_limit",
            "file": memory_data["path"],
            "current": memory_data["lines"],
            "limit": MEMORY_LINE_LIMIT,
            "severity": "high",
        })

    for tf in topic_files:
        if tf["lines"] > TOPIC_FILE_LINE_LIMIT:
            violations.append({
                "type": "line_limit",
                "file": tf["path"],
                "current": tf["lines"],
                "limit": TOPIC_FILE_LINE_LIMIT,
                "severity": "medium",
            })

    return violations


def run_health_check(memory_path, rules_dir, topic_dir):
    """Run complete health check."""
    memory_data = load_memory_file(memory_path)
    if not memory_data["exists"]:
        return {
            "status": "NO_MEMORY",
            "message": f"No memory file found at {memory_path}",
        }

    # Load topic files
    topic_files = []
    if topic_dir and os.path.isdir(topic_dir):
        for tf in Path(topic_dir).glob("*.md"):
            topic_files.append(load_memory_file(tf))

    # Load rules
    existing_rules = load_rules(rules_dir) if rules_dir else []

    # Classify entries
    classifications = []
    for entry in memory_data["entries"]:
        cls = classify_entry(entry, existing_rules, memory_data["entries"])
        classifications.append(cls)

    # Count by classification
    counts = defaultdict(int)
    for c in classifications:
        counts[c["classification"]] += 1

    # Check constraints
    violations = check_constraints(memory_data, topic_files)

    # Determine health status
    if violations and any(v["severity"] == "high" for v in violations):
        health_status = "CRITICAL"
    elif violations or any(n for cls, n in counts.items() if cls != "KEEP"):
        health_status = "NEEDS_ATTENTION"
    else:
        health_status = "HEALTHY"

    return {
        "status": health_status,
        "memory_file": {
            "path": memory_data["path"],
            "lines": memory_data["lines"],
            "line_limit": MEMORY_LINE_LIMIT,
            "entry_count": len(memory_data["entries"]),
        },
        "topic_files": [{"path": tf["path"], "lines": tf["lines"]} for tf in topic_files],
        "classifications": classifications,
        "counts": dict(counts),
        "constraint_violations": violations,
        "existing_rules": len(existing_rules),
        "findings": [c for c in classifications if c["classification"] != "KEEP"] + violations,
    }


def format_human(result):
    """Format health check result for human output."""
    output = []
    output.append("=" * 60)
    output.append("MEMORY HEALTH CHECK")
    output.append("=" * 60)

    if result["status"] == "NO_MEMORY":
        output.append(f"  {result['message']}")
        return "\n".join(output)

    mf = result["memory_file"]
    output.append(f"  Status:         {result['status']}")
    output.append(f"  Memory file:    {mf['path']}")
    output.append(f"  Lines:          {mf['lines']}/{mf['line_limit']}")
    output.append(f"  Entries:        {mf['entry_count']}")
    output.append(f"  Existing rules: {result['existing_rules']}")
    output.append("")

    # Classification summary
    output.append("ENTRY CLASSIFICATIONS")
    output.append("-" * 60)
    counts = result["counts"]
    order = ["PROMOTE", "CONSOLIDATE", "STALE", "KEEP", "EXTRACT", "CONTRADICTION"]
    for cls in order:
        count = counts.get(cls, 0)
        if count > 0:
            marker = {"PROMOTE": ">>", "STALE": "xx", "CONSOLIDATE": "==", "EXTRACT": "->", "KEEP": "  "}.get(cls, "  ")
            output.append(f"  {marker} {cls:<15} {count}")
    output.append("")

    # Detailed classifications
    actionable = [c for c in result["classifications"] if c["classification"] != "KEEP"]
    if actionable:
        output.append("ACTIONABLE ENTRIES")
        output.append("-" * 60)
        for c in actionable:
            output.append(f"  [{c['classification']}] Line {c['start_line']}: {c['title'][:50]}")
            for issue in c["issues"]:
                output.append(f"    - {issue}")
            if c["fix"]:
                output.append(f"    Fix: {c['fix']}")
        output.append("")

    # Constraint violations
    if result["constraint_violations"]:
        output.append("CONSTRAINT VIOLATIONS")
        output.append("-" * 60)
        for v in result["constraint_violations"]:
            output.append(f"  [{v['severity'].upper()}] {v['file']}: {v['current']} lines (limit: {v['limit']})")
            output.append(f"    Fix: move detail into topic files so {os.path.basename(v['file'])} stays under {v['limit']} lines")
        output.append("")

    return "\n".join(output)


def main():
    parser = argparse.ArgumentParser(
        description="Check memory system health: line counts, stale entries, duplicates, broken pointers.",
        epilog="Exit codes: 0 healthy, 1 findings, 2 unusable input. "
               "Example: python3 memory_health_checker.py --memory ./MEMORY.md --rules ./.claude/rules/",
    )
    parser.add_argument("--memory", required=True, help="Path to MEMORY.md file")
    parser.add_argument("--rules", default=None, help="Path to rules directory (.claude/rules/)")
    parser.add_argument("--topics", default=None, help="Path to topic memory files directory")
    add_format(parser)
    args = parser.parse_args()

    if not os.path.isfile(args.memory):
        die(f"memory file not found: {args.memory}")
    for flag, value in (("--rules", args.rules), ("--topics", args.topics)):
        if value and not os.path.isdir(value):
            die(f"{flag} is not a directory: {value}")
    result = run_health_check(args.memory, args.rules, args.topics)
    if result["memory_file"]["entry_count"] == 0:
        die(f"{args.memory} has no '## ' entries and no '- [Title](file.md)' pointers; nothing to check")

    n = len(result["findings"])
    text = format_human(result)
    text += f"\n  Read {result['memory_file']['lines']} lines, {result['memory_file']['entry_count']} entries.\n"
    text += f"\nFIX {n} issue{'s' if n != 1 else ''}" if n else "\nPASS"
    finish(args, result, text, 1 if n else 0)


if __name__ == "__main__":
    main()
