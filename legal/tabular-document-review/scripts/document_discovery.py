#!/usr/bin/env python3
"""
Document Discovery Tool

Scans a directory for legal documents (PDF, DOCX, TXT, MD, etc.) and
generates an inventory manifest with metadata for pipeline processing.

Usage:
    python document_discovery.py /path/to/contracts
    python document_discovery.py /path/to/ndas --types pdf,docx --format json
    python document_discovery.py /path/to/leases --min-size 1024
"""

import argparse
import hashlib
import json
import math
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


DEFAULT_TYPES = ["pdf", "docx", "doc", "txt", "md", "rtf"]

# Heuristic (not a measured benchmark): one reviewing agent per DOCS_PER_AGENT
# documents, never more than MAX_AGENTS agents.
DOCS_PER_AGENT = 5
MAX_AGENTS = 10


def format_size(size_bytes: int) -> str:
    """Format file size in human-readable form."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    else:
        return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def get_file_extension(filename: str) -> str:
    """Get lowercase file extension without dot."""
    _, ext = os.path.splitext(filename)
    return ext.lower().lstrip(".")


def scan_directory(
    directory: str,
    file_types: List[str],
    min_size: int = 0,
    max_size: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """Scan directory recursively for matching documents."""
    documents: List[Dict[str, Any]] = []

    if not os.path.isdir(directory):
        return documents

    for root, dirs, files in os.walk(directory):
        # Skip hidden directories
        dirs[:] = [d for d in dirs if not d.startswith(".")]

        for filename in sorted(files):
            if filename.startswith("."):
                continue

            ext = get_file_extension(filename)
            if ext not in file_types:
                continue

            filepath = os.path.join(root, filename)
            try:
                stat = os.stat(filepath)
                size = stat.st_size
            except OSError:
                continue

            # Size filters
            if size < min_size:
                continue
            if max_size is not None and size > max_size:
                continue

            rel_path = os.path.relpath(filepath, directory)
            mod_time = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")

            documents.append({
                "filename": filename,
                "relative_path": rel_path,
                "absolute_path": filepath,
                "extension": ext,
                "size_bytes": size,
                "size_human": format_size(size),
                "modified": mod_time,
            })

    return documents


def compute_statistics(documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute summary statistics for discovered documents."""
    if not documents:
        return {
            "total_documents": 0,
            "total_size_bytes": 0,
            "total_size_human": "0 B",
            "by_type": {},
            "size_range": {"min": "0 B", "max": "0 B", "avg": "0 B"},
        }

    total_size = sum(d["size_bytes"] for d in documents)
    sizes = [d["size_bytes"] for d in documents]

    by_type: Dict[str, Dict[str, Any]] = {}
    for doc in documents:
        ext = doc["extension"]
        if ext not in by_type:
            by_type[ext] = {"count": 0, "total_size_bytes": 0}
        by_type[ext]["count"] += 1
        by_type[ext]["total_size_bytes"] += doc["size_bytes"]

    for ext_data in by_type.values():
        ext_data["total_size_human"] = format_size(ext_data["total_size_bytes"])

    avg_size = total_size // len(documents) if documents else 0

    return {
        "total_documents": len(documents),
        "total_size_bytes": total_size,
        "total_size_human": format_size(total_size),
        "by_type": by_type,
        "size_range": {
            "min": format_size(min(sizes)),
            "max": format_size(max(sizes)),
            "avg": format_size(avg_size),
        },
    }


def plan_agents(documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Split documents across reviewing agents (heuristic, no time estimate)."""
    n = len(documents)
    if n == 0:
        return {"recommended_agents": 0, "documents_per_agent": 0,
                "basis": "no documents", "agent_assignments": []}
    agents = min(MAX_AGENTS, max(1, math.ceil(n / DOCS_PER_AGENT)))
    per = math.ceil(n / agents)
    assignments = []
    for i in range(agents):
        chunk = [d["relative_path"] for d in documents[i * per:(i + 1) * per]]
        if chunk:
            assignments.append({"agent_number": i + 1, "document_count": len(chunk),
                                "documents": chunk})
    return {
        "recommended_agents": len(assignments),
        "documents_per_agent": per,
        "basis": f"heuristic: {DOCS_PER_AGENT} documents per agent, max {MAX_AGENTS} agents",
        "agent_assignments": assignments,
    }


def sha256(path: str) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for block in iter(lambda: f.read(65536), b""):
                h.update(block)
    except OSError:
        return None
    return h.hexdigest()


def find_issues(documents: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    """Problems that would corrupt a review: empty files, duplicates."""
    issues: List[Dict[str, str]] = []
    by_hash: Dict[str, List[str]] = {}
    by_name: Dict[str, List[str]] = {}
    for d in documents:
        if d["size_bytes"] == 0:
            issues.append({
                "rule": "empty-file", "document": d["relative_path"],
                "quote": "size 0 bytes",
                "fix": f"Re-export or re-download {d['relative_path']}, or exclude it with --min-size 1."})
            continue
        digest = sha256(d["absolute_path"])
        if digest:
            by_hash.setdefault(digest, []).append(d["relative_path"])
        by_name.setdefault(d["filename"].lower(), []).append(d["relative_path"])
    dup_paths = set()
    for paths in by_hash.values():
        if len(paths) > 1:
            dup_paths.update(paths)
            issues.append({
                "rule": "duplicate-content", "document": paths[0],
                "quote": " == ".join(paths),
                "fix": f"Keep one copy ({paths[0]}) and move the rest out of the review folder so each document is extracted once."})
    for name, paths in by_name.items():
        if len(paths) > 1 and not set(paths) <= dup_paths:
            issues.append({
                "rule": "same-filename-different-content", "document": paths[0],
                "quote": " | ".join(paths),
                "fix": "Rename one file (add counterparty or date) so matrix rows are distinguishable."})
    return issues


def run_discovery(args: argparse.Namespace) -> Dict[str, Any]:
    directory = os.path.abspath(args.directory)
    file_types = [t.strip().lower().lstrip(".") for t in args.types.split(",") if t.strip()]
    max_size = args.max_size if args.max_size and args.max_size > 0 else None
    documents = scan_directory(directory, file_types, args.min_size, max_size)
    skipped: Dict[str, int] = {}
    for root, dirs, files in os.walk(directory):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fn in files:
            if fn.startswith("."):
                continue
            ext = get_file_extension(fn)
            if ext not in file_types:
                skipped[ext or "(none)"] = skipped.get(ext or "(none)", 0) + 1
    issues = find_issues(documents)
    if not documents:
        issues.append({
            "rule": "no-documents", "document": directory,
            "quote": f"0 files matching {','.join(file_types)}",
            "fix": "Check the path, or widen --types (skipped extensions: "
                   + (", ".join(f".{k}={v}" for k, v in sorted(skipped.items())) or "none") + ")."})
    return {
        "directory": directory,
        "file_types": file_types,
        "filters": {"min_size": args.min_size, "max_size": max_size},
        "files_read": len(documents),
        "skipped_by_extension": skipped,
        "statistics": compute_statistics(documents),
        "agent_plan": plan_agents(documents),
        "issues": issues,
        "documents": documents,
    }


def format_text(r: Dict[str, Any]) -> str:
    st = r["statistics"]
    L = [f"Directory: {r['directory']}",
         f"Read: {r['files_read']} documents ({st['total_size_human']}); types {', '.join(r['file_types'])}"]
    if r["skipped_by_extension"]:
        L.append("Not matched by --types: " + ", ".join(
            f".{k}={v}" for k, v in sorted(r["skipped_by_extension"].items())))
    for ext, d in sorted(st["by_type"].items()):
        L.append(f"  .{ext}: {d['count']} ({d['total_size_human']})")
    plan = r["agent_plan"]
    L.append(f"Agent plan ({plan['basis']}): {plan['recommended_agents']} agent(s), "
             f"{plan['documents_per_agent']} documents each")
    for a in plan["agent_assignments"]:
        L.append(f"  Agent {a['agent_number']}: {', '.join(a['documents'])}")
    L.append("")
    for i, d in enumerate(r["documents"], 1):
        L.append(f"{i:>3}. {d['relative_path']}  {d['size_human']}  {d['modified']}")
    L.append("")
    for it in r["issues"]:
        L.append(f"[{it['rule']}] {it['quote']}\n    Fix: {it['fix']}")
    if r["issues"]:
        L.append(f"FIX {len(r['issues'])} issue(s)")
    else:
        L.append("PASS: inventory is clean, ready for extraction")
    return "\n".join(L)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scan a directory for legal documents and print an inventory. "
                    "Exit 0 clean, 1 issues found, 2 unusable input.")
    parser.add_argument("directory", help="Directory containing documents")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--types", default=",".join(DEFAULT_TYPES),
                        help=f"Comma-separated extensions (default: {','.join(DEFAULT_TYPES)})")
    parser.add_argument("--min-size", type=int, default=0, help="Minimum bytes (default 0)")
    parser.add_argument("--max-size", type=int, default=0, help="Maximum bytes (default: none)")
    args = parser.parse_args()

    if not os.path.isdir(args.directory):
        print(f"Error: not a directory: {args.directory}", file=sys.stderr)
        sys.exit(2)
    try:
        result = run_discovery(args)
    except OSError as e:
        print(f"Error: cannot read {args.directory}: {e}", file=sys.stderr)
        sys.exit(2)
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(format_text(result))
    sys.exit(1 if result["issues"] else 0)


if __name__ == "__main__":
    main()
