#!/usr/bin/env python3
"""Validate a project's development setup completeness.

Checks for README, .env.example, Makefile/scripts, required tools,
CI config, and other setup hygiene indicators. Produces a scored
report with pass/warn/fail verdicts and actionable recommendations.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

# Each check: (id, name, description, severity)
# severity: "critical" (blocks setup), "recommended", "nice-to-have"


def _file_exists(root, *candidates):
    """Return the first matching file path or None."""
    for c in candidates:
        if (Path(root) / c).exists():
            return c
    return None


SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".venv", "venv", "vendor", "dist", "build", "target"}


def _glob_any(root, pattern):
    """Return True if any non-vendored path matches the glob pattern."""
    for m in Path(root).glob(pattern):
        if not any(part in SKIP_DIRS for part in m.relative_to(root).parts):
            return True
    return False


def _has_files(root):
    """True when the directory holds at least one file outside vendored/hidden folders."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".git")]
        if filenames:
            return True
    return False


def _pyproject_has_tooling(root):
    """pyproject.toml only counts as lint config when it has a linter/formatter table."""
    try:
        text = (Path(root) / "pyproject.toml").read_text(errors="ignore")
    except OSError:
        return False
    return any(t in text for t in ("[tool.ruff", "[tool.black", "[tool.flake8", "[tool.pylint", "[tool.isort", "[tool.mypy"))


def _file_has_content(root, filename, min_lines=3):
    """Check if a file exists and has meaningful content."""
    target = Path(root) / filename
    if not target.exists():
        return False
    try:
        lines = [l.strip() for l in open(target, errors="ignore") if l.strip()]
        return len(lines) >= min_lines
    except (OSError, PermissionError):
        return False


def _detect_package_scripts(root):
    """Extract script names from package.json if present."""
    pkg_path = Path(root) / "package.json"
    if not pkg_path.exists():
        return []
    try:
        import json as _json
        data = _json.loads(pkg_path.read_text(errors="ignore"))
        return list(data.get("scripts", {}).keys())
    except (ValueError, OSError):
        return []


def _check_tool_available(tool_name):
    """Check if a CLI tool is available on PATH."""
    return shutil.which(tool_name) is not None


def run_checks(root):
    """Run all setup validation checks and return results."""
    root = str(Path(root).resolve())
    results = []

    # 1. README exists and has content
    readme = _file_exists(root, "README.md", "README.rst", "README.txt", "README")
    results.append({
        "id": "readme",
        "name": "README documentation",
        "severity": "critical",
        "status": "pass" if readme and _file_has_content(root, readme) else (
            "warn" if readme else "fail"
        ),
        "found": readme,
        "recommendation": (
            None if readme and _file_has_content(root, readme)
            else f"{readme} has under 3 non-empty lines; add what the project is, how to install, run and test it" if readme
            else "Create README.md with three headings: what it is, setup (install/run/test commands), usage"
        ),
    })

    # 2. Environment variable template
    env_file = _file_exists(root, ".env.example", ".env.sample", ".env.template", ".env.defaults")
    results.append({
        "id": "env_template",
        "name": "Environment variable template",
        "severity": "critical",
        "status": "pass" if env_file else "fail",
        "found": env_file,
        "recommendation": (
            None if env_file
            else "Create .env.example with one KEY=placeholder line per variable the code reads (grep for process.env / os.environ)"
        ),
    })

    # 3. .env not committed (check .gitignore)
    gitignore_path = Path(root) / ".gitignore"
    env_ignored = False
    if gitignore_path.exists():
        try:
            content = gitignore_path.read_text(errors="ignore")
            env_ignored = any(
                line.strip() in (".env", ".env*", ".env.*", ".env.local")
                for line in content.splitlines()
            )
        except OSError:
            pass
    env_committed = (Path(root) / ".env").exists()
    results.append({
        "id": "env_gitignore",
        "name": ".env excluded from version control",
        "severity": "critical",
        "status": "pass" if env_ignored and not env_committed else (
            "fail" if env_committed and not env_ignored else "warn"
        ),
        "found": ".gitignore has .env pattern" if env_ignored else None,
        "recommendation": (
            None if env_ignored and not env_committed
            else "SECURITY: a .env file is present and .gitignore does not exclude it. Run: "
                 "echo '.env' >> .gitignore && git rm --cached .env"
            if env_committed and not env_ignored
            else "Run: echo '.env' >> .gitignore (stops accidental secret commits)"
        ),
    })

    # 4. Build / task runner
    makefile = _file_exists(root, "Makefile", "justfile", "Taskfile.yml")
    pkg_scripts = _detect_package_scripts(root)
    has_runner = makefile is not None or len(pkg_scripts) > 0
    results.append({
        "id": "task_runner",
        "name": "Build/task runner configured",
        "severity": "recommended",
        "status": "pass" if has_runner else "warn",
        "found": makefile or (f"package.json scripts: {', '.join(pkg_scripts[:5])}" if pkg_scripts else None),
        "recommendation": (
            None if has_runner
            else "Add package.json \"scripts\" or a Makefile with dev, test and lint targets"
        ),
    })

    # 5. Lock file present
    lock = _file_exists(
        root, "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb",
        "Pipfile.lock", "poetry.lock", "uv.lock",
        "go.sum", "Cargo.lock", "Gemfile.lock", "composer.lock",
    )
    results.append({
        "id": "lockfile",
        "name": "Dependency lock file",
        "severity": "recommended",
        "status": "pass" if lock else "warn",
        "found": lock,
        "recommendation": (
            None if lock
            else "Generate and commit the lock file (npm install / poetry lock / uv lock / go mod tidy)"
        ),
    })

    # 6. CI/CD configuration
    ci_found = None
    if (Path(root) / ".github" / "workflows").is_dir():
        workflows = list((Path(root) / ".github" / "workflows").glob("*.yml")) + \
                    list((Path(root) / ".github" / "workflows").glob("*.yaml"))
        if workflows:
            ci_found = f".github/workflows/ ({len(workflows)} workflow(s))"
    if not ci_found:
        ci_file = _file_exists(root, ".gitlab-ci.yml", "Jenkinsfile", ".circleci/config.yml",
                               "bitbucket-pipelines.yml", ".travis.yml")
        if ci_file:
            ci_found = ci_file
    results.append({
        "id": "ci_config",
        "name": "CI/CD configuration",
        "severity": "recommended",
        "status": "pass" if ci_found else "warn",
        "found": ci_found,
        "recommendation": (
            None if ci_found
            else "Add .github/workflows/ci.yml (or your CI's file) that installs and runs the test command"
        ),
    })

    # 7. Linting / formatting config
    lint_config = _file_exists(
        root, ".eslintrc", ".eslintrc.js", ".eslintrc.json", ".eslintrc.yml",
        "eslint.config.js", "eslint.config.mjs",
        ".prettierrc", ".prettierrc.json", "prettier.config.js",
        "biome.json", "biome.jsonc",
        ".flake8", ".pylintrc", ".rubocop.yml", ".golangci.yml",
    )
    if not lint_config and _pyproject_has_tooling(root):
        lint_config = "pyproject.toml (linter/formatter table)"
    results.append({
        "id": "linter",
        "name": "Linting/formatting configuration",
        "severity": "recommended",
        "status": "pass" if lint_config else "warn",
        "found": lint_config,
        "recommendation": (
            None if lint_config
            else "Add a linter/formatter config (eslint.config.js, .prettierrc, biome.json, ruff in pyproject.toml)"
        ),
    })

    # 8. Tests exist
    has_tests = (
        _glob_any(root, "**/*.test.*") or
        _glob_any(root, "**/*.spec.*") or
        _glob_any(root, "**/test_*.py") or
        _glob_any(root, "**/tests/**/*.py") or
        _glob_any(root, "tests/") or
        _glob_any(root, "test/") or
        _glob_any(root, "__tests__/")
    )
    results.append({
        "id": "tests",
        "name": "Test suite present",
        "severity": "recommended",
        "status": "pass" if has_tests else "warn",
        "found": "Test files detected" if has_tests else None,
        "recommendation": (
            None if has_tests
            else "Add at least one test file (*.test.*, test_*.py or tests/) so a newcomer can verify their setup"
        ),
    })

    # 9. Contributing guide
    contrib = _file_exists(root, "CONTRIBUTING.md", "CONTRIBUTING", "docs/CONTRIBUTING.md")
    results.append({
        "id": "contributing",
        "name": "Contributing guidelines",
        "severity": "nice-to-have",
        "status": "pass" if contrib else "warn",
        "found": contrib,
        "recommendation": (
            None if contrib
            else "Create CONTRIBUTING.md: branch naming, PR process, review expectations"
        ),
    })

    # 10. License
    lic = _file_exists(root, "LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING")
    results.append({
        "id": "license",
        "name": "License file",
        "severity": "nice-to-have",
        "status": "pass" if lic else "warn",
        "found": lic,
        "recommendation": (
            None if lic
            else "Add a LICENSE file (choose a licence; copy its text)"
        ),
    })

    # 11. Docker setup (if Dockerfile exists, check docker-compose too)
    dockerfile = _file_exists(root, "Dockerfile")
    compose = _file_exists(root, "docker-compose.yml", "docker-compose.yaml", "compose.yml", "compose.yaml")
    if dockerfile:
        results.append({
            "id": "docker_compose",
            "name": "Docker Compose for local infra",
            "severity": "recommended",
            "status": "pass" if compose else "warn",
            "found": compose,
            "recommendation": (
                None if compose
                else "Dockerfile found but no compose file. Add docker-compose.yml for the local database/cache services"
            ),
        })

    # 12. Editor config
    editor = _file_exists(root, ".editorconfig")
    results.append({
        "id": "editorconfig",
        "name": "EditorConfig for consistent formatting",
        "severity": "nice-to-have",
        "status": "pass" if editor else "warn",
        "found": editor,
        "recommendation": (
            None if editor
            else "Add .editorconfig with root = true and indent_style/indent_size"
        ),
    })

    return results


def format_human(results, project_path, read):
    """Format results as human-readable text. No numeric score: a checklist count is the honest summary."""
    bad = [r for r in results if r["status"] != "pass"]
    lines = [f"Project: {project_path}", f"Read: {read} (checked {len(results)} items)", ""]
    sev = {"critical": 0, "recommended": 1, "nice-to-have": 2}
    for r in sorted(results, key=lambda r: (r["status"] == "pass", sev.get(r["severity"], 9))):
        tag = {"pass": "PASS", "warn": "WARN", "fail": "FAIL"}.get(r["status"], "????")
        lines.append(f"[{tag}] {r['name']} ({r['severity']})")
        if r["found"]:
            lines.append(f"       found: {r['found']}")
        if r["recommendation"]:
            lines.append(f"       fix: {r['recommendation']}")
    lines.append("")
    nxt = [r for r in sorted(bad, key=lambda r: (r["status"] != "fail", sev.get(r["severity"], 9)))][:3]
    if nxt:
        lines.append("Next actions (ranked):")
        lines += [f"  {i}. {r['recommendation']}" for i, r in enumerate(nxt, 1)]
        lines.append("")
        lines.append(f"FIX {len(bad)} of {len(results)} setup checks")
    else:
        lines.append(f"PASS all {len(results)} setup checks")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Validate a project's development setup completeness. "
                    "Exit 0 all checks pass, 1 any warn/fail, 2 unusable input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  %(prog)s /path/to/project\n"
            "  %(prog)s . --format json\n"
            "  %(prog)s ~/my-app --format json | jq '.results[] | select(.status==\"fail\")'\n"
        ),
    )
    parser.add_argument("directory", nargs="?", default=".",
                        help="Project directory to validate (default: current directory)")
    parser.add_argument("--format", choices=["text", "json"], default=None, help="text (default) or json")
    parser.add_argument("--json", action="store_true", dest="json_output",
                        help="Alias for --format json")
    args = parser.parse_args()
    fmt = args.format or ("json" if args.json_output else "text")

    target = Path(args.directory).resolve()
    if not target.is_dir():
        print(f"Error: '{args.directory}' is not a directory.", file=sys.stderr)
        sys.exit(2)
    if not _has_files(target):
        print(f"Error: '{args.directory}' contains no files to check.", file=sys.stderr)
        sys.exit(2)

    results = run_checks(str(target))
    bad = [r for r in results if r["status"] != "pass"]
    if fmt == "json":
        print(json.dumps({
            "project_name": target.name,
            "project_path": str(target),
            "verdict": "FIX" if bad else "PASS",
            "total_checks": len(results),
            "passed": sum(1 for r in results if r["status"] == "pass"),
            "warnings": sum(1 for r in results if r["status"] == "warn"),
            "failed": sum(1 for r in results if r["status"] == "fail"),
            "results": results,
        }, indent=2))
    else:
        print(format_human(results, str(target), "directory listing and manifests"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
