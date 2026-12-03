#!/usr/bin/env python3
"""Analyze a unified diff for review risk.

Reads a unified diff (file argument, --input, or stdin) and reports sensitive
paths, destructive or breaking changes, security patterns, oversized changes,
deleted tests and source changes that ship without a test. Every finding quotes
the changed line, names the rule and gives a concrete fix.

Exit codes: 0 no HIGH/CRITICAL finding, 1 at least one HIGH/CRITICAL finding,
2 unusable input (missing, empty, or not a unified diff).

Usage:
    git diff main...HEAD | python3 diff_analyzer.py
    python3 diff_analyzer.py pr-123.diff --format json
"""

import argparse
import json
import re
import sys
from typing import Dict, List, Optional

SEV = {"CRITICAL": 4, "HIGH": 3, "MEDIUM": 2, "LOW": 1}

# (regex on path, description, severity, fix)
SENSITIVE_PATHS = [
    (r"(^|/)\.env", "Environment config file", "HIGH", "Confirm no real values are committed; keep a placeholder in .env.example and load the rest from the secret store."),
    (r"(^|/)auth/", "Authentication module", "HIGH", "Add a test for the failure path (expired or invalid credential) and have a second reviewer sign off."),
    (r"(^|/)security/", "Security module", "HIGH", "Have a second reviewer sign off and add a test for the rejected case."),
    (r"(^|/)middleware/", "Middleware layer", "MEDIUM", "Check every route that runs through this middleware still behaves the same."),
    (r"(^|/)migrations?/", "Database migration", "HIGH", "Run it up and down on a copy of production-sized data and note the lock time in the PR."),
    (r"(^|/)config/", "Configuration directory", "MEDIUM", "Check each changed key is read with a default in every environment."),
    (r"(^|/)secrets?/", "Secrets directory", "CRITICAL", "Remove the file from the PR, rotate anything it held and move it to the secret store."),
    (r"(^|/)payments?/", "Payment processing", "CRITICAL", "Require a test of the failure and refund path and a second reviewer."),
    (r"(^|/)crypto/", "Cryptography module", "HIGH", "Check algorithm and key sizes against current guidance and get a security review."),
    (r"(^|/)docker-compose", "Docker orchestration", "MEDIUM", "Check exposed ports, volumes and env vars."),
    (r"(^|/)Dockerfile", "Container definition", "MEDIUM", "Pin the base image tag and confirm no secret is copied into a layer."),
    (r"(^|/)(k8s|kubernetes)/", "Kubernetes config", "HIGH", "Run a server-side dry run (kubectl apply --dry-run=server) and check resource limits."),
    (r"(^|/)terraform/|\.tf$", "Infrastructure as code", "HIGH", "Attach the terraform plan output to the PR and check for destroy actions."),
    (r"(^|/)ci/|\.github/workflows/", "CI/CD pipeline", "MEDIUM", "Check permissions, secrets use and that no step runs untrusted input in a shell."),
    (r"(^|/)(nginx|apache|caddy)", "Web server config", "MEDIUM", "Validate the config (e.g. nginx -t) before deploy."),
]

CONFIG_FILE_PATTERNS = [
    r"\.ya?ml$", r"\.json$", r"\.toml$", r"\.ini$", r"\.cfg$", r"\.conf$", r"\.env",
    r"Makefile$", r"\.lock$", r"requirements.*\.txt$", r"go\.mod$", r"Cargo\.toml$",
    r"pom\.xml$", r"build\.gradle$",
]

TEST_PATH_RE = re.compile(r"(^|/)(tests?|__tests__|spec)/|\.(test|spec)\.|(^|/)test_[^/]*$|_test\.(py|go)$", re.I)
SOURCE_EXT_RE = re.compile(r"\.(py|js|jsx|ts|tsx|go|rb|java|kt|rs|php|cs|swift)$", re.I)

# (side, regex on the line content, description, severity, fix)
LINE_PATTERNS = [
    ("+", r"\bDROP\s+(TABLE|COLUMN|INDEX)", "SQL destructive operation", "CRITICAL", "Split into expand/contract: stop writing the column, deploy, back up, then drop in a later release."),
    ("+", r"\bTRUNCATE\b", "SQL truncate", "CRITICAL", "Do not truncate in a migration; delete by condition or snapshot the table first."),
    ("+", r"\bALTER\b.*\bNOT\s+NULL\b(?!.*\bDEFAULT\b)", "NOT NULL column without a default", "HIGH", "Add the column nullable, backfill, then set NOT NULL; or add a DEFAULT."),
    ("-", r"\brouter\.(get|post|put|delete|patch)\(", "API endpoint removed", "HIGH", "Keep the route and return 410 or a deprecation header for one release, or confirm no client calls it."),
    ("-", r"@(app|api|router)\.(get|post|put|delete|patch)\b", "API route removed", "HIGH", "Keep the route for one release with a deprecation notice, or confirm no client calls it."),
    ("-", r"\bexport\s+(interface|type)\s+", "Exported type removed", "HIGH", "Grep for importers; keep a deprecated alias until they are migrated."),
    ("-", r"\bexport\s+(async\s+)?(function|const|class)\s+", "Exported symbol removed", "HIGH", "Grep for importers; keep a deprecated re-export until they are migrated."),
    ("+", r"\bDEPRECAT", "Deprecation added", "MEDIUM", "Name the replacement and the removal version in the notice."),
    ("-", r"\benv\.[A-Z_]+|process\.env\.[A-Z_]+|os\.environ", "Environment variable use removed", "MEDIUM", "Confirm the variable is unset in every environment and update .env.example."),
    ("+", r"\b(password|secret|api_key|apikey|token|private_key)\s*[:=]\s*['\"][^'\"]{8,}", "Hardcoded secret", "CRITICAL", "Remove it, rotate the credential and read it from the environment or secret store."),
    ("+", r"AKIA[0-9A-Z]{16}", "AWS access key", "CRITICAL", "Revoke the key in IAM now; it is in git history once pushed."),
    ("+", r"\beval\s*\(", "Dynamic code execution (eval)", "HIGH", "Replace with a parser or a lookup table; never eval input."),
    ("+", r"(?<![\w.])exec\s*\(", "Dynamic code execution (exec)", "HIGH", "Replace with an explicit call; never exec input."),
    ("+", r"dangerouslySetInnerHTML", "XSS vector (React)", "HIGH", "Render text normally, or sanitize with a vetted library before injecting."),
    ("+", r"\.innerHTML\s*=", "XSS vector (innerHTML)", "HIGH", "Use textContent, or sanitize the HTML first."),
    ("+", r"__proto__", "Prototype pollution surface", "HIGH", "Use Object.create(null) or a Map; reject __proto__ keys from input."),
    ("+", r"createHash\(\s*['\"]md5", "Weak hash (MD5)", "MEDIUM", "Use SHA-256 (or argon2/bcrypt for passwords)."),
    ("+", r"createHash\(\s*['\"]sha1", "Weak hash (SHA1)", "MEDIUM", "Use SHA-256 (or argon2/bcrypt for passwords)."),
    ("+", r"subprocess\.\w+\(.*shell\s*=\s*True", "Shell injection risk", "HIGH", "Pass an argument list with shell=False."),
    ("+", r"path\.join\(.*\breq\.", "Possible path traversal", "MEDIUM", "Resolve the path and check it stays inside the intended base directory."),
]
COMPILED = [(s, re.compile(p, re.I), d, sev, fx) for s, p, d, sev, fx in LINE_PATTERNS]

LARGE_FILE_THRESHOLD = 200
LARGE_PR_THRESHOLD = 500


class UsageError(Exception):
    pass


def parse_diff(text: str) -> List[Dict]:
    """Parse a unified diff into per-file records with real line numbers."""
    files: List[Dict] = []
    cur: Optional[Dict] = None
    in_hunk = False
    old_no = new_no = 0
    use_git = "diff --git " in text

    def start(path: str):
        nonlocal cur, in_hunk
        cur = {"path": path, "added": [], "removed": [], "deleted": False, "new": False}
        files.append(cur)
        in_hunk = False

    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("diff --git "):
            m = re.search(r" b/(.+)$", line)
            start(m.group(1) if m else line.split()[-1])
            continue
        if not in_hunk:
            if line.startswith("deleted file mode") and cur:
                cur["deleted"] = True
            elif line.startswith("new file mode") and cur:
                cur["new"] = True
            elif line.startswith("+++ "):
                p = line[4:].strip()
                if p == "/dev/null":
                    pass
                elif not use_git:
                    start(re.sub(r"^b/", "", p).split("\t")[0])
        m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
        if m and cur is not None:
            in_hunk = True
            old_no, new_no = int(m.group(1)), int(m.group(2))
            continue
        if in_hunk and cur is not None:
            if line.startswith("+"):
                cur["added"].append((new_no, line[1:]))
                new_no += 1
            elif line.startswith("-"):
                cur["removed"].append((old_no, line[1:]))
                old_no += 1
            elif line.startswith("\\"):
                pass
            else:
                old_no += 1
                new_no += 1
    return files


def analyze_diff(text: str, large_file: int = LARGE_FILE_THRESHOLD, large_pr: int = LARGE_PR_THRESHOLD) -> Dict:
    files = parse_diff(text)
    if not files:
        raise UsageError("input is not a unified diff (no 'diff --git' or '+++' file headers found)")
    findings: List[Dict] = []
    stats = []
    adds = dels = 0
    config_files = []

    def add(rule, sev, file, fix, line=None, content=None, threshold=None, kind="risk"):
        findings.append({"type": kind, "rule": rule, "severity": sev, "file": file, "line": line,
                         "content": content, "threshold": threshold, "fix": fix})

    for f in files:
        path = f["path"]
        a, d = len(f["added"]), len(f["removed"])
        adds += a
        dels += d
        stats.append({"path": path, "additions": a, "deletions": d, "total": a + d})
        if a + d > large_file:
            add("large file change", "MEDIUM", path, f"Split the change; {a + d} changed lines is over the {large_file}-line review threshold (heuristic).",
                threshold=f"> {large_file} changed lines", kind="size")
        for pat, desc, sev, fix in SENSITIVE_PATHS:
            if re.search(pat, path, re.I):
                add(desc, sev, path, fix, content=path, kind="sensitive_path")
        if any(re.search(p, path, re.I) for p in CONFIG_FILE_PATTERNS):
            config_files.append(path)
            add("configuration file changed", "MEDIUM", path, "Check each changed key is read with a default in every environment and rolling deploys still work.", content=path, kind="config")
        if f["deleted"] and TEST_PATH_RE.search(path):
            add("test file deleted", "HIGH", path, "Restore the test or state in the PR which behaviour it covered and why it is gone.", content=path, kind="tests")
        for side, rx, desc, sev, fix in COMPILED:
            for no, content in (f["added"] if side == "+" else f["removed"]):
                if rx.search(content):
                    kind = "security" if desc.split()[0] in ("Hardcoded", "AWS", "Dynamic", "XSS", "Prototype", "Weak", "Shell", "Possible") else "breaking_change"
                    add(desc, sev, path, fix, line=no, content=content.strip()[:120], kind=kind)

    changed = {s["path"] for s in stats}
    src = [p for p in changed if SOURCE_EXT_RE.search(p) and not TEST_PATH_RE.search(p)]
    tests = [p for p in changed if TEST_PATH_RE.search(p)]
    if src and not tests:
        add("source changed with no test in the diff", "MEDIUM", ", ".join(sorted(src)[:3]) + (" ..." if len(src) > 3 else ""),
            "Add or update a test that fails without this change (name it in the PR).", content=f"{len(src)} source file(s), 0 test files", kind="tests")

    total = adds + dels
    if total > large_pr:
        add("large PR", "HIGH", "PR-level", f"Split into smaller PRs; {total} changed lines is over the {large_pr}-line threshold (heuristic).",
            threshold=f"> {large_pr} changed lines", kind="size")

    seen, uniq = set(), []
    for fd in findings:
        key = (fd["rule"], fd["file"], fd["line"])
        if key not in seen:
            seen.add(key)
            uniq.append(fd)
    uniq.sort(key=lambda x: -SEV[x["severity"]])
    counts: Dict[str, int] = {}
    for fd in uniq:
        counts[fd["severity"]] = counts.get(fd["severity"], 0) + 1
    top = max((SEV[x["severity"]] for x in uniq), default=0)
    overall = {4: "CRITICAL", 3: "HIGH", 2: "MEDIUM", 1: "LOW", 0: "NONE"}[top]
    blocking = [x for x in uniq if SEV[x["severity"]] >= 3]
    actions = []
    for x in blocking:
        if x["fix"] not in actions:
            actions.append(x["fix"])
    return {
        "verdict": f"FIX {len(blocking)} blocking issues" if blocking else "PASS",
        "highest_severity": overall,
        "read": {"files": len(files), "additions": adds, "deletions": dels},
        "severity_counts": counts,
        "config_files_changed": config_files,
        "file_stats": stats,
        "findings": uniq,
        "next_actions": actions[:3],
        "blocking_rule": "exit 1 when any finding is HIGH or CRITICAL; severities and size thresholds are heuristics",
    }


def format_text(r: Dict) -> str:
    out = [f"Read {r['read']['files']} files, +{r['read']['additions']} / -{r['read']['deletions']} lines. "
           f"Highest severity: {r['highest_severity']}."]
    for i, f in enumerate(r["findings"], 1):
        loc = f["file"] + (f":{f['line']}" if f["line"] else "")
        out.append(f"\n[{f['severity']}] #{i} {f['rule']} ({loc})")
        if f["content"]:
            out.append(f"  quote: {f['content']}")
        if f["threshold"]:
            out.append(f"  threshold: {f['threshold']}")
        out.append(f"  fix: {f['fix']}")
    if r["next_actions"]:
        out.append("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            out.append(f"  {i}. {a}")
    out.append("\n" + r["verdict"])
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Analyze a unified diff for review risk (sensitive paths, breaking changes, security patterns, size, tests).")
    p.add_argument("input", nargs="?", help="diff file; omit or '-' to read stdin")
    p.add_argument("--input", "--file", "-f", dest="input_opt", help="diff file (same as the positional argument)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--large-file-threshold", type=int, default=LARGE_FILE_THRESHOLD, help="changed lines that flag one file (default %(default)s)")
    p.add_argument("--large-pr-threshold", type=int, default=LARGE_PR_THRESHOLD, help="changed lines that flag the PR (default %(default)s)")
    a = p.parse_args()
    src = a.input_opt or a.input
    try:
        if src and src != "-":
            with open(src, "r", encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        else:
            if sys.stdin.isatty():
                raise UsageError("no input: pass a diff file or pipe a diff on stdin")
            text = sys.stdin.read()
        if not text.strip():
            raise UsageError("empty input")
        r = analyze_diff(text, a.large_file_threshold, a.large_pr_threshold)
    except (OSError, UsageError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else format_text(r))
    return 1 if r["verdict"] != "PASS" else 0


if __name__ == "__main__":
    sys.exit(main())
