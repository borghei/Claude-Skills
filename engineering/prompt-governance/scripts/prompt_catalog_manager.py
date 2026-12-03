#!/usr/bin/env python3
"""
Prompt Catalog Manager - Manage a catalog of approved prompts with versioning.

Provides a local file-based prompt catalog with versioning, metadata tracking,
diff comparison, and search capabilities.

License: MIT
"""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime
from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import List, Dict, Optional
import difflib
import re


class CatalogError(Exception):
    """Unusable input or catalog state (exit 2)."""


class NothingToDo(Exception):
    """Valid request with no effect: duplicate content or no search hits (exit 1)."""


NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
VALID_STATUSES = ("draft", "review", "approved", "deployed", "retired")
MIN_WORDS = 3  # same floor as prompt_auditor.py
CATALOG_FILE = "catalog.json"
PROMPTS_DIR = "versions"


@dataclass
class PromptEntry:
    """A single prompt entry in the catalog."""
    name: str
    version: str
    status: str  # draft, review, approved, deployed, retired
    author: str
    created: str
    updated: str
    description: str
    tags: List[str]
    model_targets: List[str]
    content_hash: str
    content_file: str
    audit_status: str  # pending, passed, failed
    token_estimate: int


@dataclass
class Catalog:
    """The prompt catalog."""
    created: str
    updated: str
    entries: Dict[str, List[PromptEntry]] = field(default_factory=dict)  # name -> versions


def _hash_content(content: str) -> str:
    """SHA-256 hash of content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:16]


def _estimate_tokens(text: str) -> int:
    """Quick token estimate."""
    return max(1, int(len(text) / 4.0 * 0.5 + len(text.split()) / 0.75 * 0.5))


def _next_version(versions: List[str]) -> str:
    """Calculate next semantic version."""
    if not versions:
        return "1.0.0"
    latest = sorted(versions, key=lambda v: [int(x) for x in v.split(".")])[-1]
    parts = latest.split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    return ".".join(parts)


def load_catalog(catalog_dir: Path) -> Catalog:
    """Load catalog from disk."""
    catalog_path = catalog_dir / CATALOG_FILE
    if not catalog_path.is_file():
        raise CatalogError(f"no catalog at {catalog_dir} (missing {CATALOG_FILE}); run --init first")
    try:
        data = json.loads(catalog_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CatalogError(f"catalog {catalog_path} is corrupt or unreadable: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
        raise CatalogError(f"catalog {catalog_path} is malformed: expected an object with an 'entries' object "
                           "mapping prompt names to version lists")
    catalog = Catalog(created=str(data.get("created", "")), updated=str(data.get("updated", "")))
    for name, versions in data["entries"].items():
        if not isinstance(versions, list) or not all(isinstance(v, dict) for v in versions):
            raise CatalogError(f"catalog {catalog_path} is malformed: entry '{name}' must be a list of version objects")
        try:
            catalog.entries[name] = [PromptEntry(**v) for v in versions]
        except TypeError as exc:
            raise CatalogError(f"catalog {catalog_path} is malformed: entry '{name}' has bad fields: {exc}")
    return catalog


def save_catalog(catalog: Catalog, catalog_dir: Path):
    """Save catalog to disk."""
    catalog.updated = datetime.now().isoformat()

    data = {
        "created": catalog.created,
        "updated": catalog.updated,
        "total_prompts": len(catalog.entries),
        "total_versions": sum(len(v) for v in catalog.entries.values()),
        "entries": {
            name: [asdict(e) for e in versions]
            for name, versions in catalog.entries.items()
        },
    }

    catalog_path = catalog_dir / CATALOG_FILE
    catalog_path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def init_catalog(catalog_dir: Path) -> str:
    """Initialize a new prompt catalog."""
    catalog_dir.mkdir(parents=True, exist_ok=True)
    (catalog_dir / PROMPTS_DIR).mkdir(exist_ok=True)

    catalog = Catalog(
        created=datetime.now().isoformat(),
        updated=datetime.now().isoformat(),
    )
    save_catalog(catalog, catalog_dir)
    return f"Catalog initialized at {catalog_dir}"


def add_prompt(catalog_dir: Path, name: str, content: str,
               author: str = "unknown", description: str = "",
               tags: Optional[List[str]] = None,
               model_targets: Optional[List[str]] = None,
               status: str = "draft") -> str:
    """Add or update a prompt in the catalog."""
    if not NAME_RE.match(name):
        raise CatalogError(f"invalid name '{name}': use letters, digits, '.', '_' or '-' (max 100, no path separators)")
    if not re.search(r"[A-Za-z]", content) or len(content.split()) < MIN_WORDS:
        raise CatalogError(f"not a prompt: need at least {MIN_WORDS} words of text with letters, "
                           f"got {len(content.split())}")
    catalog = load_catalog(catalog_dir)
    versions_dir = catalog_dir / PROMPTS_DIR
    versions_dir.mkdir(exist_ok=True)

    # Determine version
    existing_versions = [e.version for e in catalog.entries.get(name, [])]
    version = _next_version(existing_versions)

    # Check for duplicate content before writing anything
    content_hash = _hash_content(content)
    for existing in catalog.entries.get(name, []):
        if existing.content_hash == content_hash:
            raise NothingToDo(f"Duplicate: content identical to {name} v{existing.version}. No new version created.")

    # Save content file
    content_file = f"{name}_v{version.replace('.', '_')}.txt"
    (versions_dir / content_file).write_text(content, encoding="utf-8")

    entry = PromptEntry(
        name=name,
        version=version,
        status=status,
        author=author,
        created=datetime.now().isoformat(),
        updated=datetime.now().isoformat(),
        description=description,
        tags=tags or [],
        model_targets=model_targets or [],
        content_hash=content_hash,
        content_file=content_file,
        audit_status="pending",
        token_estimate=_estimate_tokens(content),
    )

    if name not in catalog.entries:
        catalog.entries[name] = []
    catalog.entries[name].append(entry)

    save_catalog(catalog, catalog_dir)
    return f"Added {name} v{version} ({entry.token_estimate} tokens, hash: {content_hash})"


def list_data(catalog_dir: Path) -> dict:
    """Structured listing of the catalog."""
    catalog = load_catalog(catalog_dir)
    if not catalog.entries:
        raise NothingToDo("Catalog is empty: nothing to list. Add a prompt with --add.")
    prompts = []
    for name in sorted(catalog.entries):
        versions = catalog.entries[name]
        latest = versions[-1]
        prompts.append({
            "name": name, "latest_version": latest.version, "status": latest.status,
            "author": latest.author, "tokens_estimate": latest.token_estimate,
            "audit_status": latest.audit_status, "tags": latest.tags,
            "version_count": len(versions),
            "versions": [{"version": v.version, "status": v.status, "created": v.created,
                          "audit_status": v.audit_status} for v in versions],
        })
    return {"updated": catalog.updated, "prompt_count": len(prompts),
            "version_count": sum(p["version_count"] for p in prompts), "prompts": prompts}


def render_list(data: dict, show_all_versions: bool = False) -> str:
    lines = [f"Prompt Catalog ({data['prompt_count']} prompts, {data['version_count']} versions)",
             f"Last updated: {data['updated']}", "=" * 70]
    for p in data["prompts"]:
        lines.append(f"\n  {p['name']}")
        lines.append(f"    Latest: v{p['latest_version']} ({p['status']})")
        lines.append(f"    Author: {p['author']}")
        lines.append(f"    Tokens: ~{p['tokens_estimate']}")
        lines.append(f"    Audit: {p['audit_status']}")
        lines.append(f"    Tags: {', '.join(p['tags']) if p['tags'] else 'none'}")
        lines.append(f"    Versions: {p['version_count']}")
        if show_all_versions and p["version_count"] > 1:
            for v in p["versions"]:
                lines.append(f"      v{v['version']} ({v['status']}) - {v['created'][:10]} [{v['audit_status']}]")
    return "\n".join(lines)


def diff_versions(catalog_dir: Path, name: str,
                  version_a: Optional[str] = None,
                  version_b: Optional[str] = None) -> str:
    """Show diff between two versions of a prompt."""
    catalog = load_catalog(catalog_dir)
    versions_dir = catalog_dir / PROMPTS_DIR

    if name not in catalog.entries:
        raise CatalogError(f"prompt '{name}' not found in catalog")

    versions = catalog.entries[name]
    if len(versions) < 2 and not (version_a and version_b):
        raise NothingToDo(f"Only one version of '{name}' exists. Nothing to diff.")

    if version_b and not version_a:
        idx = next((i for i, v in enumerate(versions) if v.version == version_b), None)
        if idx is None:
            raise CatalogError(f"version {version_b} not found for '{name}'")
        if idx == 0:
            raise NothingToDo(f"v{version_b} is the first version of '{name}'. Nothing earlier to diff.")
        version_a = versions[idx - 1].version

    # Default to last two versions
    if not version_a:
        entry_a = versions[-2]
    else:
        entry_a = next((v for v in versions if v.version == version_a), None)
        if not entry_a:
            raise CatalogError(f"version {version_a} not found for '{name}'")

    if not version_b:
        entry_b = versions[-1]
    else:
        entry_b = next((v for v in versions if v.version == version_b), None)
        if not entry_b:
            raise CatalogError(f"version {version_b} not found for '{name}'")

    file_a = versions_dir / entry_a.content_file
    file_b = versions_dir / entry_b.content_file

    if not file_a.exists() or not file_b.exists():
        raise CatalogError("content files missing on disk under versions/")

    text_a = file_a.read_text(encoding="utf-8").splitlines(keepends=True)
    text_b = file_b.read_text(encoding="utf-8").splitlines(keepends=True)

    diff = difflib.unified_diff(
        text_a, text_b,
        fromfile=f"{name} v{entry_a.version}",
        tofile=f"{name} v{entry_b.version}",
    )
    diff_text = "".join(diff)

    if not diff_text:
        return f"No differences between v{entry_a.version} and v{entry_b.version}."

    lines = []
    lines.append(f"Diff: {name} v{entry_a.version} -> v{entry_b.version}")
    lines.append(f"Tokens: {entry_a.token_estimate} -> {entry_b.token_estimate} "
                 f"({entry_b.token_estimate - entry_a.token_estimate:+d})")
    lines.append("-" * 50)
    lines.append(diff_text)
    return "\n".join(lines)


def update_status(catalog_dir: Path, name: str, status: str,
                  version: Optional[str] = None) -> str:
    """Update the status of a prompt."""
    catalog = load_catalog(catalog_dir)

    if name not in catalog.entries:
        raise CatalogError(f"prompt '{name}' not found")

    if status not in VALID_STATUSES:
        raise CatalogError(f"invalid status '{status}'; must be one of: {', '.join(VALID_STATUSES)}")

    versions = catalog.entries[name]
    if version:
        entry = next((v for v in versions if v.version == version), None)
        if not entry:
            raise CatalogError(f"version {version} not found for '{name}'")
    else:
        entry = versions[-1]

    old_status = entry.status
    entry.status = status
    entry.updated = datetime.now().isoformat()
    save_catalog(catalog, catalog_dir)

    return f"Updated {name} v{entry.version}: {old_status} -> {status}"


def search_prompts(catalog_dir: Path, query: str) -> str:
    """Search prompts by name, tags, or description."""
    catalog = load_catalog(catalog_dir)
    query_lower = query.lower()
    results = []

    for name, versions in catalog.entries.items():
        latest = versions[-1]
        searchable = f"{name} {latest.description} {' '.join(latest.tags)}".lower()
        if query_lower in searchable:
            results.append((name, latest))

    if not results:
        raise NothingToDo(f"No prompts matching '{query}'.")

    lines = [f"Search results for '{query}' ({len(results)} found):"]
    for name, entry in results:
        lines.append(f"  {name} v{entry.version} ({entry.status}) - {entry.description[:60]}")
    return "\n".join(lines)


def format_json_output(data, code: int = 0) -> str:
    """Wrap output as JSON: dict payloads are merged in, strings go under 'message'."""
    out = {"verdict": {0: "ok", 1: "nothing_done", 2: "error"}[code]}
    if isinstance(data, dict):
        out.update(data)
    else:
        out["message"] = data
    return json.dumps(out, indent=2)


def main():
    parser = argparse.ArgumentParser(
        description="Prompt Catalog Manager - versioned prompt catalog. "
                    "Exit 0 done, 1 nothing to do (duplicate content, no search hits, empty catalog), "
                    "2 unusable input (bad name, missing catalog, unreadable file)."
    )
    parser.add_argument("--catalog-dir", required=True, help="Path to catalog directory")

    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--init", action="store_true", help="Initialize new catalog")
    action.add_argument("--add", action="store_true", help="Add prompt to catalog")
    action.add_argument("--list", action="store_true", help="List all prompts")
    action.add_argument("--diff", action="store_true", help="Diff prompt versions")
    action.add_argument("--status", help="Update prompt status (draft/review/approved/deployed/retired)")
    action.add_argument("--search", help="Search prompts by query")

    parser.add_argument("--name", help="Prompt name (for --add, --diff, --status)")
    parser.add_argument("--file", help="Path to prompt content file (for --add)")
    parser.add_argument("--text", help="Prompt text (for --add)")
    parser.add_argument("--author", default="unknown", help="Author name")
    parser.add_argument("--description", default="", help="Prompt description")
    parser.add_argument("--tags", nargs="+", help="Tags for the prompt")
    parser.add_argument("--models", nargs="+", help="Target models")
    parser.add_argument("--version", help="Version to act on: for --status the version to change (default latest); for --diff the version to diff against its predecessor")
    parser.add_argument("--version-a", help="First version for diff")
    parser.add_argument("--version-b", help="Second version for diff")
    parser.add_argument("--all-versions", action="store_true", help="Show all versions in list")
    parser.add_argument("--format", choices=["text", "human", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")

    args = parser.parse_args()
    as_json = args.json or args.format == "json"
    catalog_dir = Path(args.catalog_dir)

    def emit(msg, code):
        if as_json:
            print(format_json_output(msg, code))
        elif code == 2:
            print(f"Error: {msg}", file=sys.stderr)
        else:
            print(msg)
        sys.exit(code)

    try:
        if args.init:
            if (catalog_dir / CATALOG_FILE).exists():
                raise NothingToDo(f"Catalog already exists at {catalog_dir}; left untouched.")
            result = init_catalog(catalog_dir)
        elif args.add:
            if not args.name:
                raise CatalogError("--name required for --add")
            if args.file:
                try:
                    content = Path(args.file).read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError) as exc:
                    raise CatalogError(f"cannot read --file {args.file}: {exc}")
            elif args.text:
                content = args.text
            else:
                raise CatalogError("--file or --text required for --add")
            result = add_prompt(catalog_dir, args.name, content,
                                author=args.author, description=args.description,
                                tags=args.tags, model_targets=args.models)
        elif args.list:
            data = list_data(catalog_dir)
            result = data if as_json else render_list(data, args.all_versions)
        elif args.diff:
            if not args.name:
                raise CatalogError("--name required for --diff")
            result = diff_versions(catalog_dir, args.name, args.version_a, args.version_b or args.version)
        elif args.status:
            if not args.name:
                raise CatalogError("--name required for --status")
            result = update_status(catalog_dir, args.name, args.status, args.version)
        else:
            result = search_prompts(catalog_dir, args.search)
    except CatalogError as exc:
        emit(str(exc), 2)
    except NothingToDo as exc:
        emit(str(exc), 1)
    except OSError as exc:
        emit(f"filesystem error: {exc}", 2)
    emit(result, 0)


if __name__ == "__main__":
    main()
