#!/usr/bin/env python3
"""Analyze pattern frequency and promote memory entries to permanent rules.

Validates promotion criteria for memory entries and generates rule text
suitable for CLAUDE.md or .claude/rules/ files. Supports dry-run mode
to preview changes before applying.

Usage:
    python rule_promoter.py --memory ./MEMORY.md --entry-title "Use pnpm" --target claude-md --dry-run
    python rule_promoter.py --memory ./MEMORY.md --entry-title "Use pnpm" --target rules-dir --apply
    python rule_promoter.py --memory ./MEMORY.md --list-candidates
    python rule_promoter.py --memory ./MEMORY.md --list-candidates --format json

Exit codes: 0 entry meets the bar / no candidates, 1 entry blocked or candidates listed,
2 unusable input (missing file, no '## ' entries, unknown or ambiguous title, --apply without a target).
Nothing is written unless --apply is given; --dry-run (the default behaviour) states that explicitly.
"""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from common import add_format, die, finish, read_text


PROMOTION_CRITERIA = {
    "min_recurrence": 3,
    "required_confidence": ["high", "medium"],
    "forbidden_actions": ["EXTRACT"],
}

RULE_TEMPLATES = {
    "coding-convention": "**{rule}** -- {reason}",
    "tool-preference": "**{rule}** -- {reason}",
    "project-architecture": "- {rule} ({reason})",
    "debugging-pattern": "When debugging: {rule} ({reason})",
    "style-guide": "- {rule}",
    "default": "- {rule} -- {reason}",
}


def load_memory(path):
    """Load memory file and parse entries."""
    content = read_text(path)
    lines = content.split("\n")
    entries = []
    current = None

    for i, line in enumerate(lines, 1):
        if line.startswith("## "):
            if current:
                current["end_line"] = i - 1
                current["content"] = "\n".join(current["raw_lines"])
                entries.append(current)
            current = {
                "title": line.lstrip("# ").strip(),
                "start_line": i,
                "end_line": None,
                "raw_lines": [],
                "metadata": {},
            }
        elif current:
            current["raw_lines"].append(line)
            kv = re.match(r"\*\*(\w[\w\s]*)\*\*:\s*(.+)", line)
            if kv:
                current["metadata"][kv.group(1).strip().lower()] = kv.group(2).strip()

    if current:
        current["end_line"] = len(lines)
        current["content"] = "\n".join(current["raw_lines"])
        entries.append(current)

    if not entries:
        if re.search(r"(?m)^\s*[-*]\s*\[[^\]]+\]\([^)]+\.md\)", content):
            die(f"{path} is an index of pointers to topic files; this tool promotes '## ' section entries only. "
                "Move the topic file's rule into CLAUDE.md or .claude/rules/ by hand, then remove the pointer")
        die(f"{path} has no '## ' entries to promote")

    return content, lines, entries


def get_recurrence(entry):
    """Recurrence count from the entry's '**Recurrence**: N' line, or None when it is not recorded."""
    match = re.search(r"(\d+)", entry["metadata"].get("recurrence", ""))
    return int(match.group(1)) if match else None


def validate_promotion(entry):
    """Check an entry against the promotion bar. Missing fields are blockers, never defaults."""
    reasons, fixes = [], []
    recurrence = get_recurrence(entry)
    if recurrence is None:
        reasons.append("No '**Recurrence**: N' line, so how often it recurred is unknown")
        fixes.append("Add '**Recurrence**: N' with the number of sessions where this came up")
    elif recurrence < PROMOTION_CRITERIA["min_recurrence"]:
        reasons.append(f"Recurrence {recurrence} < minimum {PROMOTION_CRITERIA['min_recurrence']}")
        fixes.append(f"Wait until it recurs {PROMOTION_CRITERIA['min_recurrence'] - recurrence} more time(s), "
                     "or promote by hand on an explicit user instruction")

    confidence = entry["metadata"].get("confidence", "").lower()
    if not confidence:
        reasons.append("No '**Confidence**: high|medium' line")
        fixes.append("Add '**Confidence**: high' or 'medium' once you have verified the lesson")
    elif confidence not in PROMOTION_CRITERIA["required_confidence"]:
        reasons.append(f"Confidence '{confidence}' not in required: {PROMOTION_CRITERIA['required_confidence']}")
        fixes.append("Verify the lesson again and raise Confidence, or leave it in memory")

    action = entry["metadata"].get("action", "").upper()
    if action in PROMOTION_CRITERIA["forbidden_actions"]:
        reasons.append(f"Action '{action}' is marked for extraction, not promotion")
        fixes.append("Extract it into its own skill instead (skills/extract.md)")

    blocked = bool(reasons)
    if len(entry["title"]) > 100:
        reasons.append("Title is over 100 characters -- consider making it more concise")
    return {
        "valid": not blocked,
        "reasons": reasons,
        "fixes": fixes,
        "recurrence": recurrence,
        "confidence": confidence,
    }


def generate_rule_text(entry, category="default"):
    """Generate formatted rule text from a memory entry."""
    title = entry["title"]
    # Extract the core rule from the title
    # Remove "Learning: " prefix if present
    rule = re.sub(r"^Learning:\s*", "", title, flags=re.IGNORECASE).strip()

    reason = entry["metadata"].get("root cause", "")
    if not reason:
        reason = entry["metadata"].get("correct approach", "")
    if not reason:
        # Try to extract from content
        for line in entry["raw_lines"]:
            if "because" in line.lower() or "reason" in line.lower():
                reason = line.strip().lstrip("- ").strip()
                break

    template = RULE_TEMPLATES.get(category, RULE_TEMPLATES["default"])
    return template.format(rule=rule, reason=reason or "reason not recorded in the entry")


def find_candidates(entries):
    """Find all entries that meet promotion criteria."""
    candidates = []
    for entry in entries:
        validation = validate_promotion(entry)
        if validation["valid"]:
            candidates.append({
                "title": entry["title"],
                "start_line": entry["start_line"],
                "recurrence": validation["recurrence"],
                "confidence": validation["confidence"],
                "suggested_rule": generate_rule_text(entry),
            })
        elif (validation["recurrence"] or 0) >= 2:
            # Near-ready candidates
            candidates.append({
                "title": entry["title"],
                "start_line": entry["start_line"],
                "recurrence": validation["recurrence"],
                "confidence": validation["confidence"],
                "suggested_rule": generate_rule_text(entry),
                "blockers": validation["reasons"],
                "fixes": validation["fixes"],
            })

    candidates.sort(key=lambda c: -(c["recurrence"] or 0))
    return candidates


def remove_entry_from_memory(content, lines, entry):
    """Remove a promoted entry from memory content."""
    start = entry["start_line"] - 1  # 0-indexed
    end = entry["end_line"]  # already past-the-end
    new_lines = lines[:start] + lines[end:]
    # Clean up double blank lines
    cleaned = []
    prev_blank = False
    for line in new_lines:
        is_blank = line.strip() == ""
        if is_blank and prev_blank:
            continue
        cleaned.append(line)
        prev_blank = is_blank
    return "\n".join(cleaned)


def apply_promotion(memory_path, entry, target, target_path):
    """Apply the promotion: add rule to target, remove from memory."""
    rule_text = generate_rule_text(entry)
    now = datetime.now().strftime("%Y-%m-%d")

    if target == "claude-md":
        # Append to CLAUDE.md
        if os.path.exists(target_path):
            existing = Path(target_path).read_text(encoding="utf-8")
        else:
            existing = ""
        addition = f"\n{rule_text}  <!-- promoted {now} -->\n"
        Path(target_path).write_text(existing + addition, encoding="utf-8")
    elif target == "rules-dir":
        # Create or append to rules file
        rules_dir = Path(target_path)
        rules_dir.mkdir(parents=True, exist_ok=True)
        rule_file = rules_dir / "promoted-rules.md"
        existing = rule_file.read_text(encoding="utf-8") if rule_file.exists() else "# Promoted Rules\n\n"
        existing += f"\n{rule_text}  <!-- promoted {now} -->\n"
        rule_file.write_text(existing, encoding="utf-8")

    # Remove from memory
    content, lines, entries = load_memory(memory_path)
    new_content = remove_entry_from_memory(content, lines, entry)
    # Add promotion note
    note = f"\n<!-- Promoted to {target} on {now}: {entry['title'][:50]} -->\n"
    Path(memory_path).write_text(new_content + note, encoding="utf-8")

    return {
        "promoted": True,
        "rule_text": rule_text,
        "target": target,
        "target_path": target_path,
        "removed_from_memory": True,
    }


def format_human(result):
    """Format result for human output."""
    lines = []

    if "candidates" in result:
        lines.append("=" * 60)
        lines.append("PROMOTION CANDIDATES")
        lines.append("=" * 60)
        ready = [c for c in result["candidates"] if "blockers" not in c]
        near_ready = [c for c in result["candidates"] if "blockers" in c]

        if ready:
            lines.append(f"\nREADY FOR PROMOTION ({len(ready)})")
            lines.append("-" * 60)
            for c in ready:
                lines.append(f"  >> Line {c['start_line']}: {c['title'][:50]}")
                lines.append(f"     Recurrence: {c['recurrence']} | Confidence: {c['confidence']}")
                lines.append(f"     Rule: {c['suggested_rule']}")
                lines.append(f"     Fix: python3 scripts/rule_promoter.py --memory <MEMORY.md> --entry-title \"{c['title'][:40]}\" --dry-run")
                lines.append("")

        if near_ready:
            lines.append(f"\nNEAR-READY ({len(near_ready)})")
            lines.append("-" * 60)
            for c in near_ready:
                lines.append(f"  .. Line {c['start_line']}: {c['title'][:50]}")
                lines.append(f"     Recurrence: {c['recurrence']} | Blockers: {'; '.join(c['blockers'][:2])}")
                lines.append(f"     Fix: {'; '.join(c['fixes'][:2])}")
                lines.append("")

    elif "validation" in result:
        v = result["validation"]
        status = "READY" if v["valid"] else "NOT READY"
        lines.append(f"Promotion Validation: {status}")
        lines.append(f"  Entry: {result['entry_title']}")
        lines.append(f"  Mode: {'DRY RUN - nothing written' if result.get('dry_run') else 'not applied'}")
        lines.append(f"  Recurrence: {v['recurrence'] if v['recurrence'] is not None else 'not recorded'}")
        if v["reasons"]:
            lines.append(f"  Issues: {'; '.join(v['reasons'])}")
        for fix in v["fixes"]:
            lines.append(f"  Fix: {fix}")
        if "rule_text" in result:
            lines.append(f"  Generated rule: {result['rule_text']}")

    elif "promoted" in result:
        lines.append(f"Promotion Applied")
        lines.append(f"  Rule: {result['rule_text']}")
        lines.append(f"  Target: {result['target']} ({result['target_path']})")
        lines.append(f"  Removed from memory: {result['removed_from_memory']}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze pattern frequency and promote memory entries to permanent rules.",
        epilog="Exit codes: 0 meets the bar / no candidates, 1 blocked or candidates listed, 2 unusable input.",
    )
    parser.add_argument("--memory", required=True, help="Path to a '## '-section MEMORY.md")
    parser.add_argument("--list-candidates", action="store_true", help="List all promotion candidates")
    parser.add_argument("--entry-title", help="Title (or part of it) of the entry to promote")
    parser.add_argument("--target", choices=["claude-md", "rules-dir"], help="Promotion target (needed with --apply)")
    parser.add_argument("--target-path", help="Path to the target file or directory (needed with --apply)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Preview only; nothing is written (default unless --apply). Cannot be combined with --apply")
    parser.add_argument("--apply", action="store_true", help="Write the rule and remove the entry from memory")
    add_format(parser)
    args = parser.parse_args()

    if args.dry_run and args.apply:
        die("--dry-run and --apply contradict each other; pick one")
    if args.apply and not (args.entry_title and args.target and args.target_path):
        die("--apply needs --entry-title, --target and --target-path")
    content, file_lines, entries = load_memory(args.memory)

    if args.list_candidates:
        candidates = find_candidates(entries)
        result = {"candidates": candidates, "total_entries": len(entries), "findings": candidates}
        code = 1 if candidates else 0
        text = format_human(result)
        text += (f"\n  Read {len(entries)} entries from {args.memory}.\n\n"
                 + (f"FIX {len(candidates)} candidate(s): promote the ready ones, unblock the rest" if candidates
                    else "PASS: no entry has recurred enough to promote"))
    elif args.entry_title:
        needle = args.entry_title.lower()
        matches = [e for e in entries if needle in e["title"].lower()]
        if not matches:
            die(f"no entry title contains '{args.entry_title}' (entries: {', '.join(e['title'][:30] for e in entries[:5])})")
        if len(matches) > 1:
            die(f"'{args.entry_title}' matches {len(matches)} entries ({'; '.join(e['title'][:30] for e in matches[:4])}); be more specific")
        entry = matches[0]
        validation = validate_promotion(entry)
        rule_text = generate_rule_text(entry)
        if args.apply and validation["valid"]:
            result = apply_promotion(args.memory, entry, args.target, args.target_path)
            result["findings"] = []
            code, text = 0, format_human(result) + "\n\nPASS: promoted"
        else:
            result = {"entry_title": entry["title"], "validation": validation, "rule_text": rule_text,
                      "dry_run": not args.apply, "findings": [] if validation["valid"] else validation["reasons"]}
            code = 0 if validation["valid"] else 1
            text = format_human(result)
            if args.apply:
                text += "\n  Not applied: the entry does not meet the bar."
            text += ("\n\nPASS: meets the promotion bar; apply with --apply --target ... --target-path ... after approval"
                     if code == 0 else f"\n\nFIX {len(validation['reasons'])} blocker(s) before promoting")
    else:
        parser.print_help()
        sys.exit(2)
    finish(args, result, text, code)


if __name__ == "__main__":
    main()
