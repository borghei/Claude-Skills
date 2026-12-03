#!/usr/bin/env python3
"""Lint GitHub Actions and GitLab CI YAML files for common CI/CD issues.

Checks for missing permissions, hardcoded secrets, missing timeouts,
unpinned actions, missing concurrency controls, and more.

Usage:
    python pipeline_linter.py .github/workflows/ci.yml
    python pipeline_linter.py .gitlab-ci.yml --json
    python pipeline_linter.py --dir .github/workflows/
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path


# ---------------------------------------------------------------------------
# Rule definitions
# ---------------------------------------------------------------------------

SEVERITY_ERROR = "error"
SEVERITY_WARNING = "warning"
SEVERITY_INFO = "info"


def _lines_containing(text, pattern):
    """Return list of (line_number, line_text) tuples matching *pattern*."""
    results = []
    for idx, line in enumerate(text.splitlines(), start=1):
        if re.search(pattern, line):
            results.append((idx, line.strip()))
    return results


def _redact(line):
    """Keep the line recognisable but never echo a full secret."""
    return re.sub(r'[A-Za-z0-9+/=_]{16,}', lambda m: m.group(0)[:4] + "...[redacted]", line)


def check_hardcoded_secrets(text, _platform):
    """Detect potential hardcoded secrets or tokens in the YAML."""
    findings = []
    patterns = [
        (r'(?i)(password|secret|token|api[_-]?key)\s*[:=]\s*["\']?[A-Za-z0-9+/=]{16,}',
         "Possible hardcoded secret value"),
        (r'(?i)(ghp_|gho_|github_pat_|sk-|AKIA)[A-Za-z0-9]{10,}',
         "Possible hardcoded API token"),
        (r'(?i)BEGIN\s+(RSA|DSA|EC|OPENSSH)\s+PRIVATE\s+KEY',
         "Private key embedded in pipeline file"),
    ]
    for pat, msg in patterns:
        for lineno, line in _lines_containing(text, pat):
            findings.append({
                "rule": "no-hardcoded-secrets",
                "severity": SEVERITY_ERROR,
                "line": lineno,
                "message": f"{msg}: {_redact(line[:80])}",
                "fix": "Move the value to the platform secret store and reference it "
                       "(`${{ secrets.NAME }}` on GitHub, a masked CI/CD variable on GitLab); rotate the exposed value",
            })
    return findings


def check_unpinned_actions(text, platform):
    """Warn when GitHub Actions use @main or @master instead of a pinned SHA/tag."""
    if platform != "github-actions":
        return []
    findings = []
    pat = r'uses:\s+([^@\s]+)@(main|master)\s*$'
    for lineno, line in _lines_containing(text, pat):
        findings.append({
            "rule": "pin-action-versions",
            "severity": SEVERITY_WARNING,
            "line": lineno,
            "message": f"Action pinned to mutable branch: {line}",
            "fix": "Pin to a release tag, or better a full commit SHA with the tag in a comment",
        })
    return findings


# Lowest major of each core action that runs on Node 24. As of 2026-11: GitHub removed the
# Node 20 action runtime from hosted runners on 2026-09-23, so anything older fails to start.
# Latest majors at that date: checkout v7, setup-node v7, setup-python v7, upload-artifact v7,
# download-artifact v8, cache v6, setup-go v7, setup-java v6. Raise these floors as runtimes are retired.
MIN_ACTION_MAJOR = {"actions/checkout": 5, "actions/setup-node": 5, "actions/setup-python": 6,
                    "actions/cache": 5, "actions/upload-artifact": 6, "actions/download-artifact": 7,
                    "actions/setup-go": 6, "actions/setup-java": 5}


def check_outdated_actions(text, platform):
    """Error on core actions pinned to a major below the supported floor."""
    if platform != "github-actions":
        return []
    findings = []
    for lineno, line in _lines_containing(text, r'uses:\s+actions/[\w-]+@v\d+'):
        m = re.search(r'uses:\s+(actions/[\w-]+)@v(\d+)', line)
        floor = MIN_ACTION_MAJOR.get(m.group(1)) if m else None
        if floor and int(m.group(2)) < floor:
            findings.append({
                "rule": "outdated-action-version",
                "severity": SEVERITY_ERROR,
                "line": lineno,
                "message": f"{m.group(1)}@v{m.group(2)} is below v{floor}, the first major on the Node 24 runtime: {line}",
                "fix": f"Change to `{m.group(1)}@v{floor}` or newer",
            })
    return findings


_GITLAB_RESERVED = {"stages", "variables", "default", "include", "workflow", "image", "services",
                    "cache", "before_script", "after_script", "pages"}


def _job_blocks(text, platform):
    """Return [(job_name, start_line, [(lineno, line), ...])] using indentation.

    GitHub: children of the top-level `jobs:` key. GitLab: top-level keys that are not reserved
    words and not hidden templates (leading dot).
    """
    lines = text.splitlines()
    blocks = []
    if platform == "github-actions":
        start = next((i for i, l in enumerate(lines) if re.match(r'^jobs:\s*(#.*)?$', l)), None)
        if start is None:
            return blocks
        child_indent = None
        current = None
        for i in range(start + 1, len(lines)):
            line = lines[i]
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            if indent == 0:
                break
            if child_indent is None:
                child_indent = indent
            m = re.match(r'^\s*([A-Za-z0-9_.-]+):\s*(#.*)?$', line)
            if indent == child_indent and m:
                current = (m.group(1), i + 1, [])
                blocks.append(current)
            if current is not None:
                current[2].append((i + 1, line))
    else:
        current = None
        for i, line in enumerate(lines):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            m = re.match(r'^([A-Za-z0-9_.-]+):', line)
            if m:
                name = m.group(1)
                current = None
                if name not in _GITLAB_RESERVED and not name.startswith("."):
                    current = (name, i + 1, [])
                    blocks.append(current)
            if current is not None:
                current[2].append((i + 1, line))
    return blocks


def check_missing_timeout(text, platform):
    """Flag jobs that lack a timeout setting, naming the job."""
    findings = []
    if platform == "github-actions":
        for name, line, body in _job_blocks(text, platform):
            joined = "\n".join(l for _, l in body)
            if "timeout-minutes:" in joined or not re.search(r'^\s+runs-on:', joined, re.M):
                continue
            findings.append({
                "rule": "require-timeout",
                "severity": SEVERITY_WARNING,
                "line": line,
                "job": name,
                "message": f"Job '{name}' has no timeout-minutes (GitHub default is 360 minutes, GitHub Actions docs)",
                "fix": f"Add `timeout-minutes: 15` (raise to your slowest healthy run plus margin) under `{name}:`",
            })
    elif platform == "gitlab-ci":
        if "timeout:" not in text:
            findings.append({
                "rule": "require-timeout",
                "severity": SEVERITY_INFO,
                "line": 1,
                "message": "No global or per-job `timeout:` set (project default applies, 60 minutes unless changed in settings)",
                "fix": "Add `default:\n  timeout: 15m` at the top of .gitlab-ci.yml",
            })
    return findings


def check_missing_concurrency(text, platform):
    """Flag GitHub Actions workflows missing a concurrency group."""
    if platform != "github-actions":
        return []
    if "concurrency:" not in text:
        return [{
            "rule": "require-concurrency",
            "severity": SEVERITY_WARNING,
            "line": 1,
            "message": "Workflow has no concurrency group; duplicate runs can waste resources",
            "fix": "Add `concurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n  cancel-in-progress: true`",
        }]
    return []


def check_missing_permissions(text, platform):
    """Flag GitHub Actions workflows without explicit permissions."""
    if platform != "github-actions":
        return []
    if "permissions:" not in text:
        return [{
            "rule": "require-permissions",
            "severity": SEVERITY_WARNING,
            "line": 1,
            "message": "No explicit permissions block; workflow runs with default (often broad) token scope",
            "fix": "Add top-level `permissions:\n  contents: read` and widen per job only where needed",
        }]
    return []


def check_missing_path_filters(text, platform):
    """Info-level hint when pushes trigger on all paths."""
    if platform != "github-actions":
        return []
    if re.search(r'on:\s*\n\s+push:', text) and "paths" not in text:
        return [{
            "rule": "suggest-path-filters",
            "severity": SEVERITY_INFO,
            "line": 1,
            "message": "No path filters; documentation-only changes will trigger full CI",
            "fix": "Add `paths-ignore: ['**.md', 'docs/**']` under `on.push`",
        }]
    return []


def check_artifact_retention(text, platform):
    """Warn when upload-artifact has no retention-days."""
    findings = []
    if platform == "github-actions":
        in_upload = False
        upload_line = 0
        has_retention = False
        for idx, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if "actions/upload-artifact" in stripped:
                if in_upload and not has_retention:
                    findings.append({
                        "rule": "set-artifact-retention",
                        "severity": SEVERITY_WARNING,
                        "line": upload_line,
                        "message": "upload-artifact without retention-days; artifacts kept for 90 days by default (GitHub Actions docs)",
                        "fix": "Add `retention-days: 3` to the step's `with:` block",
                    })
                in_upload = True
                upload_line = idx
                has_retention = False
            if in_upload and "retention-days:" in stripped:
                has_retention = True
            if in_upload and stripped.startswith("- ") and "upload-artifact" not in stripped:
                if not has_retention:
                    findings.append({
                        "rule": "set-artifact-retention",
                        "severity": SEVERITY_WARNING,
                        "line": upload_line,
                        "message": "upload-artifact without retention-days; artifacts kept for 90 days by default (GitHub Actions docs)",
                        "fix": "Add `retention-days: 3` to the step's `with:` block",
                    })
                in_upload = False
                has_retention = False
    elif platform == "gitlab-ci":
        if "artifacts:" in text and "expire_in:" not in text:
            findings.append({
                "rule": "set-artifact-retention",
                "severity": SEVERITY_WARNING,
                "line": 1,
                "message": "Artifacts defined without expire_in; storage grows until the instance default expires them",
                "fix": "Add `expire_in: 3 days` under each `artifacts:` block",
            })
    return findings


def check_deploy_without_gate(text, platform):
    """Flag production-deploy jobs that lack an environment gate or branch condition."""
    findings = []
    if platform == "github-actions":
        guards = ("environment:", "if:")
        fix = ("Add `environment: production` (with required reviewers in repo settings) "
               "or `if: github.ref == 'refs/heads/main'` to the job")
        what = "an environment gate or branch condition"
    else:
        guards = ("when: manual", "rules:", "only:")
        fix = "Add `when: manual` (or `rules:` limiting it to the default branch) to the job"
        what = "a manual gate or rules guard"
    for name, line, body in _job_blocks(text, platform):
        joined = "\n".join(l for _, l in body)
        hit = None
        if re.search(r'deploy.*prod|prod.*deploy', name, re.IGNORECASE):
            hit = (line, name)
        else:
            for ln, l in body:
                if re.search(r'deploy.*production', l, re.IGNORECASE):
                    hit = (ln, l.strip())
                    break
        if hit and not any(g in joined for g in guards):
            findings.append({
                "rule": "gate-production-deploy",
                "severity": SEVERITY_ERROR,
                "line": hit[0],
                "job": name,
                "message": f"Job '{name}' deploys to production without {what}: {hit[1]}",
                "fix": fix,
            })
    return findings


# ---------------------------------------------------------------------------
# Platform detection & orchestration
# ---------------------------------------------------------------------------

ALL_CHECKS = [
    check_hardcoded_secrets,
    check_unpinned_actions,
    check_outdated_actions,
    check_missing_timeout,
    check_missing_concurrency,
    check_missing_permissions,
    check_missing_path_filters,
    check_artifact_retention,
    check_deploy_without_gate,
]


def detect_platform(filepath, text):
    """Determine CI platform from path and content."""
    name = os.path.basename(filepath)
    parent = os.path.basename(os.path.dirname(filepath))
    if parent == "workflows" or ".github" in filepath:
        return "github-actions"
    if name == ".gitlab-ci.yml" or "stages:" in text:
        return "gitlab-ci"
    # Fallback heuristic
    if "runs-on:" in text:
        return "github-actions"
    if "image:" in text and "script:" in text:
        return "gitlab-ci"
    return "unknown"


class Unusable(Exception):
    """Input that cannot be linted (unreadable, empty, or not a CI pipeline)."""


def lint_file(filepath):
    """Run all checks on a single file. Returns dict with findings; raises Unusable."""
    filepath = str(filepath)
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"{filepath}: cannot read ({exc.__class__.__name__})")
    if not text.strip():
        raise Unusable(f"{filepath}: file is empty")

    platform = detect_platform(filepath, text)
    if platform == "unknown":
        raise Unusable(f"{filepath}: not a recognisable GitHub Actions or GitLab CI pipeline "
                       "(no `runs-on:`, `stages:`, or `image:` + `script:`)")
    findings = []
    for check_fn in ALL_CHECKS:
        findings.extend(check_fn(text, platform))

    findings.sort(key=lambda f: (f["line"], f["severity"]))
    return {"file": filepath, "platform": platform,
            "lines_read": len(text.splitlines()), "findings": findings}


def collect_files(path):
    """Collect YAML files from a file path or directory."""
    p = Path(path)
    if p.is_file():
        return [p]
    if p.is_dir():
        yamls = sorted(p.glob("**/*.yml")) + sorted(p.glob("**/*.yaml"))
        return yamls
    return []


# ---------------------------------------------------------------------------
# Output formatting
# ---------------------------------------------------------------------------

_SEVERITY_SYMBOL = {
    SEVERITY_ERROR: "E",
    SEVERITY_WARNING: "W",
    SEVERITY_INFO: "I",
}


def format_human(results):
    """Return human-readable report string."""
    lines = []
    total_errors = 0
    total_warnings = 0
    for result in results:
        lines.append(f"\n--- {result['file']} (platform: {result['platform']}, "
                     f"{result['lines_read']} lines read) ---")
        if not result["findings"]:
            lines.append("  No issues found.")
            continue
        for f in result["findings"]:
            sym = _SEVERITY_SYMBOL.get(f["severity"], "?")
            lines.append(f"  [{sym}] L{f['line']:>4d}  {f['rule']}: {f['message']}")
            lines.append("            fix: " + " ".join(f["fix"].split()))
            if f["severity"] == SEVERITY_ERROR:
                total_errors += 1
            elif f["severity"] == SEVERITY_WARNING:
                total_warnings += 1
    lines.append("")
    if total_errors:
        lines.append(f"FIX {total_errors} error(s), {total_warnings} warning(s)")
    else:
        lines.append(f"PASS (0 errors, {total_warnings} warning(s))")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Lint CI/CD pipeline YAML files for common issues. "
                    "Exit 0 = no error-level findings, 1 = at least one error, 2 = unusable input.",
        epilog="Examples:\n"
               "  %(prog)s .github/workflows/ci.yml\n"
               "  %(prog)s --dir .github/workflows/ --format json\n"
               "  %(prog)s .gitlab-ci.yml --severity warning",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("files", nargs="*", help="Pipeline YAML files to lint")
    parser.add_argument("--dir", help="Directory to scan recursively for YAML files")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", dest="json_output",
                        help="Alias for --format json")
    parser.add_argument("--severity", choices=["error", "warning", "info"],
                        default="info",
                        help="Minimum severity to report (default: info)")
    args = parser.parse_args()

    files_to_lint = []
    for f in (args.files or []):
        found = collect_files(f)
        if not found:
            print(f"BLOCKED: '{f}' does not exist or holds no .yml/.yaml files", file=sys.stderr)
            sys.exit(2)
        files_to_lint.extend(found)
    if args.dir:
        found = collect_files(args.dir)
        if not found:
            print(f"BLOCKED: '{args.dir}' does not exist or holds no .yml/.yaml files", file=sys.stderr)
            sys.exit(2)
        files_to_lint.extend(found)
    if not files_to_lint:
        print("BLOCKED: no files given; pass YAML files or --dir", file=sys.stderr)
        sys.exit(2)

    severity_rank = {"error": 3, "warning": 2, "info": 1}
    min_rank = severity_rank[args.severity]

    results = []
    for fpath in files_to_lint:
        try:
            result = lint_file(fpath)
        except Unusable as exc:
            print(f"BLOCKED: {exc}", file=sys.stderr)
            sys.exit(2)
        result["findings"] = [
            f for f in result["findings"]
            if severity_rank.get(f["severity"], 0) >= min_rank
        ]
        results.append(result)

    if args.json_output or args.format == "json":
        errors = sum(1 for r in results for f in r["findings"] if f["severity"] == SEVERITY_ERROR)
        print(json.dumps({"verdict": "FIX" if errors else "PASS", "errors": errors,
                          "results": results}, indent=2))
    else:
        print(format_human(results))

    has_errors = any(
        f["severity"] == SEVERITY_ERROR
        for r in results for f in r["findings"]
    )
    sys.exit(1 if has_errors else 0)


if __name__ == "__main__":
    main()
