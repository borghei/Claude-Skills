#!/usr/bin/env python3
"""
Documentation Staleness Scorer

Scores documentation freshness on a 0-100 scale using five weighted dimensions:
- Last Updated (20%): How recently the doc was modified
- Code-Doc Alignment (30%): Whether documented items still match code
- Link Health (15%): Percentage of links that resolve
- Completeness (20%): Whether expected sections exist
- Accuracy (15%): Version strings, file paths, verifiable facts

Usage:
    python doc_staleness_scorer.py /path/to/repo
    python doc_staleness_scorer.py /path/to/repo --json
    python doc_staleness_scorer.py /path/to/repo --threshold 60
    python doc_staleness_scorer.py /path/to/repo --readme-focus
    python doc_staleness_scorer.py /path/to/repo --required-sections "Installation,Usage,API"
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from _repo_input import InputError, parse_as_of, resolve_repo

# Reference time for age checks; main() overrides it from --as-of.
NOW = datetime.now(timezone.utc)

# Internal heuristics (not external benchmarks): the age curve, the 60 default gate, the 70 finding cut-off.
DEFAULT_THRESHOLD = 60.0
FINDING_CUTOFF = 70.0
COMPLETENESS_CAP_BELOW = 30.0  # completeness under this caps the file's total score
COMPLETENESS_CAP = 40.0


# --- Constants ---

DOC_EXTENSIONS = {".md", ".rst", ".adoc"}  # .txt is not scored: it is mostly requirements/licence files
CODE_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".go", ".rs", ".java",
    ".c", ".cpp", ".h", ".hpp", ".rb", ".php",
}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".tox", "dist", "build"}

DEFAULT_WEIGHTS = {
    "last_updated": 0.20,
    "code_doc_alignment": 0.30,
    "link_health": 0.15,
    "completeness": 0.20,
    "accuracy": 0.15,
}

DEFAULT_README_SECTIONS = [
    "installation", "usage", "api", "contributing", "license",
]

SCORE_LABELS = {
    (90, 101): "excellent",
    (70, 90): "good",
    (50, 70): "stale",
    (30, 50): "critical",
    (0, 30): "abandoned",
}


def get_label(score: float) -> str:
    for (low, high), label in SCORE_LABELS.items():
        if low <= score < high:
            return label
    return "unknown"


# --- Git Helpers ---

def run_git(repo_path: str, args: List[str], default: str = "") -> str:
    try:
        result = subprocess.run(
            ["git", "-C", repo_path] + args,
            capture_output=True, text=True, timeout=30,
        )
        return result.stdout.strip() if result.returncode == 0 else default
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return default


def get_file_last_commit_date(repo_path: str, file_path: str) -> Optional[datetime]:
    output = run_git(repo_path, ["log", "-1", "--format=%aI", "--", file_path])
    if output:
        try:
            return datetime.fromisoformat(output)
        except ValueError:
            pass
    return None


def get_code_changes_since(repo_path: str, since_date: str, directory: str = "") -> int:
    args = ["log", "--since", since_date, "--oneline", "--", directory or "."]
    output = run_git(repo_path, args)
    return len([l for l in output.splitlines() if l.strip()]) if output else 0


def get_latest_tag(repo_path: str) -> Optional[str]:
    output = run_git(repo_path, ["describe", "--tags", "--abbrev=0"])
    return output.lstrip("v") if output else None


# --- File Discovery ---

def find_doc_files(repo_path: str) -> List[str]:
    doc_files = []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if Path(f).suffix.lower() in DOC_EXTENSIONS:
                doc_files.append(os.path.relpath(os.path.join(root, f), repo_path))
    return sorted(doc_files)


# --- Scoring Dimensions ---

def score_last_updated(repo_path: str, doc_path: str) -> Tuple[Optional[float], Dict[str, Any]]:
    """Score based on how recently the doc was modified. 0-100."""
    last_modified = get_file_last_commit_date(repo_path, doc_path)
    details = {}

    if not last_modified:
        details["reason"] = "no git history for this file (not committed); age not measured"
        return None, details

    now = NOW
    if last_modified.tzinfo is None:
        last_modified = last_modified.replace(tzinfo=timezone.utc)

    days_ago = (now - last_modified).days
    details["last_modified"] = last_modified.strftime("%Y-%m-%d")
    details["days_ago"] = days_ago

    # Score: 100 if updated today, decays over time
    if days_ago <= 7:
        score = 100.0
    elif days_ago <= 30:
        score = 90.0 - (days_ago - 7) * 0.4
    elif days_ago <= 90:
        score = 80.0 - (days_ago - 30) * 0.5
    elif days_ago <= 180:
        score = 50.0 - (days_ago - 90) * 0.3
    elif days_ago <= 365:
        score = 25.0 - (days_ago - 180) * 0.1
    else:
        score = max(0.0, 10.0 - (days_ago - 365) * 0.02)

    return max(0.0, min(100.0, score)), details


def score_code_doc_alignment(repo_path: str, doc_path: str) -> Tuple[Optional[float], Dict[str, Any]]:
    """Score based on whether documented items still exist in code. 0-100."""
    full_path = os.path.join(repo_path, doc_path)
    details = {"referenced_files": 0, "existing_files": 0, "missing_files": []}

    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except (OSError, IOError):
        details["reason"] = "file unreadable"
        return None, details

    # Extract file references
    file_refs = set()
    # Markdown links
    for match in re.finditer(r'\[([^\]]*)\]\(([^)]+)\)', content):
        target = match.group(2).split("#")[0]
        if not target.startswith(("http://", "https://", "mailto:")) and target:
            file_refs.add(target)
    # Backtick file references
    for match in re.finditer(r'`([^\s`]+\.\w{1,5})`', content):
        candidate = match.group(1)
        if Path(candidate).suffix.lower() in CODE_EXTENSIONS | DOC_EXTENSIONS:
            file_refs.add(candidate)

    if not file_refs:
        # No explicit references; check if associated code dir has changed
        doc_dir = os.path.dirname(doc_path)
        last_mod = get_file_last_commit_date(repo_path, doc_path)
        if last_mod:
            since = last_mod.strftime("%Y-%m-%d")
            changes = get_code_changes_since(repo_path, since, doc_dir)
            details["code_changes_since_update"] = changes
            if changes == 0:
                return 100.0, details
            elif changes < 5:
                return 80.0, details
            elif changes < 20:
                return 60.0, details
            else:
                return 40.0, details
        details["reason"] = "no file references and no git history; not measured"
        return None, details

    # Check which referenced files exist
    doc_dir = os.path.dirname(doc_path)
    existing = 0
    for ref in file_refs:
        # Try relative to doc location
        resolved = os.path.normpath(os.path.join(repo_path, doc_dir, ref))
        if os.path.exists(resolved):
            existing += 1
            continue
        # Try relative to repo root
        resolved_root = os.path.normpath(os.path.join(repo_path, ref))
        if os.path.exists(resolved_root):
            existing += 1
            continue
        details["missing_files"].append(ref)

    details["missing_files"].sort()
    details["referenced_files"] = len(file_refs)
    details["existing_files"] = existing

    ratio = existing / len(file_refs)
    return ratio * 100.0, details


def score_link_health(repo_path: str, doc_path: str) -> Tuple[Optional[float], Dict[str, Any]]:
    """Score based on percentage of valid internal links. 0-100."""
    full_path = os.path.join(repo_path, doc_path)
    details = {"total_links": 0, "valid_links": 0, "broken_links": []}

    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except (OSError, IOError):
        details["reason"] = "file unreadable"
        return None, details

    doc_dir = os.path.dirname(doc_path)

    # Extract markdown links
    links = []
    for match in re.finditer(r'\[([^\]]*)\]\(([^)]+)\)', content):
        target = match.group(2)
        if not target.startswith(("http://", "https://", "mailto:")):
            links.append(target)

    if not links:
        details["reason"] = "no internal links; not measured"
        return None, details

    details["total_links"] = len(links)
    valid = 0

    for link in links:
        anchor = None
        if "#" in link:
            file_part, anchor = link.split("#", 1)
        else:
            file_part = link

        if not file_part:
            # Anchor-only link within same doc
            if anchor:
                headings = _extract_headings(content)
                slug = _slugify(anchor)
                if slug in headings:
                    valid += 1
                else:
                    details["broken_links"].append(f"#{anchor}")
            else:
                valid += 1
            continue

        # Check file existence
        resolved = os.path.normpath(os.path.join(repo_path, doc_dir, file_part))
        if not os.path.exists(resolved):
            resolved = os.path.normpath(os.path.join(repo_path, file_part))

        if os.path.exists(resolved):
            if anchor and resolved.endswith((".md", ".rst")):
                # Validate anchor in target file
                try:
                    with open(resolved, "r", encoding="utf-8", errors="ignore") as f:
                        target_content = f.read()
                    headings = _extract_headings(target_content)
                    if _slugify(anchor) in headings:
                        valid += 1
                    else:
                        details["broken_links"].append(link)
                except (OSError, IOError):
                    valid += 1  # Give benefit of doubt
            else:
                valid += 1
        else:
            details["broken_links"].append(link)

    details["valid_links"] = valid
    return (valid / len(links)) * 100.0, details


def score_completeness(repo_path: str, doc_path: str, required_sections: List[str]) -> Tuple[Optional[float], Dict[str, Any]]:
    """Score based on whether expected sections are present. 0-100."""
    full_path = os.path.join(repo_path, doc_path)
    details = {"expected_sections": required_sections, "found_sections": [], "missing_sections": []}

    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except (OSError, IOError):
        details["reason"] = "file unreadable"
        return None, details

    # Extract headings
    headings_lower = set()
    for line in content.splitlines():
        match = re.match(r'^#{1,4}\s+(.+)', line)
        if match:
            headings_lower.add(match.group(1).strip().lower())

    # Also check heading words
    heading_words = set()
    for h in headings_lower:
        heading_words.update(h.split())

    found = []
    missing = []
    for section in required_sections:
        section_lower = section.lower()
        if section_lower in headings_lower or section_lower in heading_words:
            found.append(section)
        elif any(section_lower in h for h in headings_lower):
            found.append(section)
        else:
            missing.append(section)

    details["found_sections"] = found
    details["missing_sections"] = missing

    if not required_sections:
        details["reason"] = "no required sections for this file; not measured"
        return None, details

    # Also score based on content length (very short docs are incomplete)
    content_lines = len([l for l in content.splitlines() if l.strip()])
    length_penalty = 0
    if content_lines < 10:
        length_penalty = 30
    elif content_lines < 30:
        length_penalty = 15

    section_score = (len(found) / len(required_sections)) * 100.0
    return max(0.0, section_score - length_penalty), details


def score_accuracy(repo_path: str, doc_path: str) -> Tuple[Optional[float], Dict[str, Any]]:
    """Score based on accuracy of verifiable facts (versions, dates, paths). 0-100."""
    full_path = os.path.join(repo_path, doc_path)
    details = {"checks": [], "issues": []}

    try:
        with open(full_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except (OSError, IOError):
        details["reason"] = "file unreadable"
        return None, details

    checks_passed = 0
    checks_total = 0

    # Check 1: Version strings match latest tag
    git_version = get_latest_tag(repo_path)
    if git_version:
        version_refs = re.findall(r'\b(?:v|version[:\s]*)(\d+\.\d+(?:\.\d+)?)', content, re.IGNORECASE)
        if version_refs:
            checks_total += 1
            if any(v == git_version for v in version_refs):
                checks_passed += 1
                details["checks"].append("version_match: PASS")
            else:
                details["checks"].append(f"version_match: FAIL (doc has {version_refs}, git has {git_version})")
                details["issues"].append(f"Version mismatch: doc={version_refs}, git={git_version}")

    # Check 2: Package version from manifests
    for manifest in ["package.json", "pyproject.toml", "setup.py", "Cargo.toml"]:
        manifest_path = os.path.join(repo_path, manifest)
        if os.path.exists(manifest_path):
            manifest_version = _extract_version_from_manifest(manifest_path, manifest)
            if manifest_version:
                version_refs = re.findall(r'\b(?:v|version[:\s]*)(\d+\.\d+(?:\.\d+)?)', content, re.IGNORECASE)
                if version_refs:
                    checks_total += 1
                    if manifest_version in version_refs:
                        checks_passed += 1
                        details["checks"].append(f"manifest_version ({manifest}): PASS")
                    else:
                        details["checks"].append(
                            f"manifest_version ({manifest}): FAIL "
                            f"(doc={version_refs}, manifest={manifest_version})"
                        )
                        details["issues"].append(
                            f"Manifest version mismatch: {manifest} has {manifest_version}"
                        )

    # Check 3: Referenced file paths exist
    file_refs = re.findall(r'`([^\s`]+/[^\s`]+\.\w{1,5})`', content)
    if file_refs:
        doc_dir = os.path.dirname(doc_path)
        existing_count = 0
        for ref in file_refs:
            resolved = os.path.normpath(os.path.join(repo_path, doc_dir, ref))
            if os.path.exists(resolved):
                existing_count += 1
            else:
                resolved_root = os.path.normpath(os.path.join(repo_path, ref))
                if os.path.exists(resolved_root):
                    existing_count += 1
        checks_total += 1
        if len(file_refs) > 0 and existing_count == len(file_refs):
            checks_passed += 1
            details["checks"].append(f"file_paths: PASS ({existing_count}/{len(file_refs)})")
        else:
            ratio = existing_count / len(file_refs) if file_refs else 0
            # Partial credit
            checks_passed += ratio
            details["checks"].append(f"file_paths: PARTIAL ({existing_count}/{len(file_refs)})")
            details["issues"].append(f"{len(file_refs) - existing_count} referenced file paths not found")

    # Check 4: Dates are not in the future and not suspiciously old
    date_pattern = re.compile(r'(\d{4}-\d{2}-\d{2})')
    dates_found = date_pattern.findall(content)
    if dates_found:
        checks_total += 1
        now = NOW
        all_ok = True
        for date_str in dates_found:
            try:
                d = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                if d > now:
                    details["issues"].append(f"Future date found: {date_str}")
                    all_ok = False
            except ValueError:
                pass
        if all_ok:
            checks_passed += 1
            details["checks"].append("dates: PASS")
        else:
            details["checks"].append("dates: FAIL")

    if checks_total == 0:
        details["reason"] = "no verifiable versions, paths or dates; not measured"
        return None, details

    return (checks_passed / checks_total) * 100.0, details


# --- Helpers ---

def _extract_headings(content: str) -> set:
    """Extract heading slugs from markdown content."""
    slugs = set()
    for line in content.splitlines():
        match = re.match(r'^#{1,6}\s+(.+)', line)
        if match:
            slugs.add(_slugify(match.group(1).strip()))
    return slugs


def _slugify(text: str) -> str:
    """Convert heading text to anchor slug (GitHub-style)."""
    text = text.lower()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s]+', '-', text)
    text = text.strip('-')
    return text


def _extract_version_from_manifest(path: str, filename: str) -> Optional[str]:
    """Extract version string from a package manifest."""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
    except (OSError, IOError):
        return None

    if filename == "package.json":
        match = re.search(r'"version"\s*:\s*"([^"]+)"', content)
        return match.group(1) if match else None
    elif filename == "pyproject.toml":
        match = re.search(r'version\s*=\s*"([^"]+)"', content)
        return match.group(1) if match else None
    elif filename == "setup.py":
        match = re.search(r'version\s*=\s*["\']([^"\']+)["\']', content)
        return match.group(1) if match else None
    elif filename == "Cargo.toml":
        match = re.search(r'version\s*=\s*"([^"]+)"', content)
        return match.group(1) if match else None
    return None


# --- Scoring Engine ---

DIM_FUNCS = [
    ("last_updated", "last_updated"),
    ("code_doc_alignment", "code_doc_alignment"),
    ("link_health", "link_health"),
    ("completeness", "completeness"),
    ("accuracy", "accuracy"),
]


def score_document(
    repo_path: str,
    doc_path: str,
    weights: Dict[str, float],
    required_sections: Optional[List[str]],
) -> Dict[str, Any]:
    """Score one doc. Dimensions that cannot be measured are excluded and the weights renormalised."""
    results = {
        "last_updated": score_last_updated(repo_path, doc_path),
        "code_doc_alignment": score_code_doc_alignment(repo_path, doc_path),
        "link_health": score_link_health(repo_path, doc_path),
        "completeness": score_completeness(repo_path, doc_path, required_sections or []),
        "accuracy": score_accuracy(repo_path, doc_path),
    }
    measured = {k: v for k, v in results.items() if v[0] is not None and weights[k] > 0}
    wsum = sum(weights[k] for k in measured)
    total = None
    if measured and wsum > 0:
        total = sum(v[0] * weights[k] for k, v in measured.items()) / wsum
        # A doc missing nearly every expected section cannot be "good" because it was committed recently:
        # freshness of an empty or nonsense file is meaningless, so completeness caps the total.
        comp = results["completeness"][0]
        if comp is not None and comp < COMPLETENESS_CAP_BELOW:
            total = min(total, COMPLETENESS_CAP)

    dims = {}
    for k, (score, details) in results.items():
        dims[k] = {
            "score": None if score is None else round(score, 1),
            "weight": round(weights[k] / wsum, 3) if (k in measured and wsum) else 0.0,
            "details": details,
        }
    return {
        "file": doc_path,
        "total_score": None if total is None else round(total, 1),
        "label": get_label(total) if total is not None else "not measurable",
        "not_measured": sorted(k for k in results if k not in measured),
        "dimensions": dims,
        "findings": build_findings(doc_path, dims, required_sections),
    }


def build_findings(doc_path: str, dims: Dict[str, Any], required_sections: Optional[List[str]]) -> List[Dict[str, str]]:
    """Concrete findings (quote + fix) for every dimension scoring below FINDING_CUTOFF."""
    out = []

    def add(dim: str, quote: str, fix: str) -> None:
        out.append({"dimension": dim, "quote": quote, "fix": fix})

    d = dims["last_updated"]
    if d["score"] is not None and d["score"] < FINDING_CUTOFF:
        det = d["details"]
        add("last_updated", f"{doc_path} last committed {det['last_modified']} ({det['days_ago']} days before the reference date)",
            f"Re-read {doc_path} against the current code and commit the corrections")
    d = dims["code_doc_alignment"]
    if d["score"] is not None and d["score"] < FINDING_CUTOFF:
        det = d["details"]
        if det.get("missing_files"):
            add("code_doc_alignment", f"references missing: {', '.join(det['missing_files'])}",
                "Point each reference at the file's current path, or delete the sentence that mentions it")
        else:
            add("code_doc_alignment", f"{det.get('code_changes_since_update', '?')} commit(s) touched the surrounding directory since the last doc update",
                f"Review {doc_path} against `git log --since=<last_modified> -- <dir>` and update changed sections")
    d = dims["link_health"]
    if d["score"] is not None and d["score"] < FINDING_CUTOFF:
        add("link_health", f"broken: {', '.join(d['details']['broken_links'])}",
            "Run `python3 scripts/link_checker.py <repo>` for the closest valid target of each, then edit the links")
    d = dims["completeness"]
    if d["score"] is not None and d["score"] < FINDING_CUTOFF:
        det = d["details"]
        if det["missing_sections"]:
            add("completeness", f"missing headings: {', '.join(det['missing_sections'])}",
                "Add " + ", ".join(f"'## {x.title()}'" for x in det["missing_sections"]) + f" to {doc_path}")
        else:
            add("completeness", f"{doc_path} has fewer than 30 non-blank lines",
                "Expand the document: every required section needs real content, not a heading only")
    d = dims["accuracy"]
    if d["score"] is not None and d["score"] < FINDING_CUTOFF:
        add("accuracy", "; ".join(d["details"]["issues"]) or "failed fact checks",
            "Update the version strings and paths named in the quote to the values in the manifest / latest git tag")
    return out


# --- Report ---

def aggregate_of(scores: List[Dict[str, Any]]) -> Optional[float]:
    vals = [x["total_score"] for x in scores if x["total_score"] is not None]
    return sum(vals) / len(vals) if vals else None


def generate_report(scores: List[Dict[str, Any]], as_json: bool = False, threshold: float = DEFAULT_THRESHOLD) -> str:
    """Generate a staleness report from scored documents."""
    aggregate = aggregate_of(scores)
    passed = aggregate is not None and aggregate >= threshold
    verdict = "PASS" if passed else "FIX"
    measurable = [x for x in scores if x["total_score"] is not None]
    findings = [(x["file"], f) for x in sorted(measurable, key=lambda x: x["total_score"]) for f in x["findings"]]

    if as_json:
        return json.dumps({
            "verdict": verdict,
            "threshold": threshold,
            "score_basis": "heuristic weighted mean of measurable dimensions (internal weights, not a benchmark)",
            "aggregate_score": None if aggregate is None else round(aggregate, 1),
            "aggregate_label": get_label(aggregate) if aggregate is not None else "not measurable",
            "documents_read": len(scores),
            "documents_scored": len(measurable),
            "documents": scores,
        }, indent=2, default=str)

    lines = ["Documentation Staleness Report", "=" * 60,
             f"Documents read: {len(scores)}   scored: {len(measurable)}",
             f"Aggregate: {aggregate:.1f}/100 ({get_label(aggregate)}), gate {threshold:g}" if aggregate is not None
             else "Aggregate: not measurable",
             "Score is a heuristic: weighted mean of the dimensions that could be measured per file.",
             ""]
    lines.append(f"{'File':<45} {'Score':>6} {'Label':>12}")
    lines.append("-" * 65)
    for x in sorted(scores, key=lambda x: (x["total_score"] is None, x["total_score"] or 0)):
        sc = "n/a" if x["total_score"] is None else f"{x['total_score']:.1f}"
        lines.append(f"{x['file']:<45} {sc:>6} {x['label']:>12}")
        if x["not_measured"]:
            lines.append(f"    not measured: {', '.join(x['not_measured'])}")
    lines.append("")
    if findings:
        lines.append("FINDINGS (worst file first):")
        lines.append("-" * 60)
        for f, fi in findings:
            lines.append(f"  {f} [{fi['dimension']}]")
            lines.append(f"    Input: {fi['quote']}")
            lines.append(f"    Fix:   {fi['fix']}")
        lines.append("")
        lines.append("NEXT ACTIONS:")
        for n, (f, fi) in enumerate(findings[:3], 1):
            lines.append(f"  {n}. {f}: {fi['fix']}")
        lines.append("")
    if aggregate is None:
        lines.append("FIX nothing could be measured (no git history and no checkable content)")
    elif passed:
        lines.append(f"PASS aggregate {aggregate:.1f} >= {threshold:g} across {len(measurable)} doc(s)")
    else:
        lines.append(f"FIX aggregate {aggregate:.1f} is below {threshold:g} across {len(measurable)} doc(s)")
    return "\n".join(lines)


# --- Main ---

def main():
    global NOW
    parser = argparse.ArgumentParser(
        description="Score documentation freshness (heuristic 0-100) for a git repository or a .bundle file",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("repo_path", help="Path to a git checkout, or a .bundle file made with 'git bundle create'")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument(
        "--threshold", type=float, default=DEFAULT_THRESHOLD,
        help=f"Exit 1 if the aggregate score is below this value (default: {DEFAULT_THRESHOLD:g}, an internal heuristic)",
    )
    parser.add_argument("--readme-focus", action="store_true", help="Only score README files")
    parser.add_argument(
        "--required-sections", default=None,
        help="Comma-separated required headings, applied to every scored file "
             "(default: README files only, requiring installation, usage, api, contributing, license)",
    )
    parser.add_argument("--quiet", action="store_true", help="Only output the aggregate score number")
    parser.add_argument("--as-of", default=None, metavar="YYYY-MM-DD",
                        help="Treat this date as today for age checks (default: now); makes runs reproducible")
    parser.add_argument("--weight-updated", type=float, default=None)
    parser.add_argument("--weight-alignment", type=float, default=None)
    parser.add_argument("--weight-links", type=float, default=None)
    parser.add_argument("--weight-completeness", type=float, default=None)
    parser.add_argument("--weight-accuracy", type=float, default=None)

    args = parser.parse_args()
    as_json = args.json or args.format == "json"

    def bail(msg: str) -> None:
        print(f"BLOCKED: {msg}", file=sys.stderr)
        sys.exit(2)

    tmp = None
    try:
        try:
            repo_path, tmp = resolve_repo(args.repo_path)
            NOW = parse_as_of(args.as_of)
        except InputError as exc:
            bail(str(exc))

        weights = dict(DEFAULT_WEIGHTS)
        for key, val in (("last_updated", args.weight_updated), ("code_doc_alignment", args.weight_alignment),
                         ("link_health", args.weight_links), ("completeness", args.weight_completeness),
                         ("accuracy", args.weight_accuracy)):
            if val is not None:
                weights[key] = val
        if any(v < 0 for v in weights.values()) or sum(weights.values()) <= 0:
            bail("weights must be non-negative and not all zero")

        explicit = [x.strip() for x in args.required_sections.split(",") if x.strip()] if args.required_sections else None

        doc_files = find_doc_files(repo_path)
        if args.readme_focus:
            doc_files = [d for d in doc_files if os.path.basename(d).lower().startswith("readme")]
        if not doc_files:
            bail("no documentation files (.md, .rst, .adoc) found" + (" (--readme-focus: no README)" if args.readme_focus else ""))
        if not run_git(repo_path, ["rev-parse", "--verify", "HEAD"]):
            bail("repository has no commits, so there is no history to score")

        scores = []
        for doc in doc_files:
            if explicit is not None:
                req = explicit
            elif os.path.basename(doc).lower().startswith("readme"):
                req = DEFAULT_README_SECTIONS
            else:
                req = None
            scores.append(score_document(repo_path, doc, weights, req))

        aggregate = aggregate_of(scores)
        if args.quiet:
            print("n/a" if aggregate is None else f"{aggregate:.1f}")
        else:
            print(generate_report(scores, as_json=as_json, threshold=args.threshold))
        sys.exit(0 if (aggregate is not None and aggregate >= args.threshold) else 1)
    finally:
        if tmp:
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
