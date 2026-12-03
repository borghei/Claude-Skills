#!/usr/bin/env python3
"""PR Analyzer

Scans the added lines of a unified diff for risky patterns and ranks the changed files for review.
The diff comes from a diff file, stdin, or a git repository (base...head).

Usage:
    python3 pr_analyzer.py change.diff
    git diff main...HEAD | python3 pr_analyzer.py -
    python3 pr_analyzer.py . --base main --head HEAD --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing, empty, not a diff, not a git repo).
Every rule is a regex heuristic scoped to the file types it applies to; it points a reviewer at a
line, it does not prove a bug.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

JS_TS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
TS = {".ts", ".tsx"}
PY = {".py"}
CODE = JS_TS | PY | {".go", ".java", ".kt", ".kts", ".swift", ".rb", ".php", ".cs", ".rs", ".scala"}
DOCS = {".md", ".rst", ".txt", ".lock"}

# Rule scope: "exts" limits the rule to those extensions, "skip" excludes extensions.
RISK_RULES = [
    {"name": "hardcoded_secret", "severity": "critical", "skip": DOCS,
     "pattern": r"""(?i)(password|passwd|secret|api[_-]?key|token)["']?\s*[:=]\s*["']([^"']{4,})["']""",
     "message": "Possible hardcoded credential",
     "fix": "Read it from the environment or a secrets manager (e.g. os.environ[\"NAME\"] / process.env.NAME) and rotate the exposed value."},
    {"name": "sql_concatenation", "severity": "critical", "exts": CODE,
     "pattern": r"(?i)\b(select\b.+\bfrom\b|insert\s+into\b|update\b.+\bset\b|delete\s+from\b)",
     "also": r"""["']\s*\+|\+\s*["']|\bf["'][^"']*\{|\$\{|\.format\(|["']\s*%\s*[\w(]""",
     "message": "SQL built by string concatenation or interpolation",
     "fix": "Use a parameterized query: pass values as bound parameters (e.g. cursor.execute(\"... WHERE id = %s\", (user_id,)))."},
    {"name": "debugger", "severity": "high", "exts": JS_TS,
     "pattern": r"\bdebugger\b", "message": "debugger statement",
     "fix": "Delete the debugger statement."},
    {"name": "python_breakpoint", "severity": "high", "exts": PY,
     "pattern": r"\bbreakpoint\(\)|pdb\.set_trace\(\)|^\s*import\s+pdb\b", "message": "Debugger left in Python code",
     "fix": "Delete the breakpoint()/pdb call."},
    {"name": "console_log", "severity": "medium", "exts": JS_TS,
     "pattern": r"\bconsole\.(log|debug|info|warn|error)\(", "message": "console statement",
     "fix": "Remove it or route it through the project's logger."},
    {"name": "disable_eslint", "severity": "medium", "exts": JS_TS,
     "pattern": r"eslint-disable", "message": "ESLint rule disabled",
     "fix": "Fix the underlying lint error; if the disable is unavoidable, scope it to one rule and one line with a reason."},
    {"name": "any_type", "severity": "medium", "exts": TS,
     "pattern": r":\s*any\b|\bas\s+any\b|<any>", "message": "TypeScript 'any' used",
     "fix": "Replace 'any' with a concrete type or 'unknown' plus a type guard."},
    {"name": "todo_fixme", "severity": "low", "skip": DOCS,
     "pattern": r"\b(TODO|FIXME|HACK|XXX)\b:?", "message": "TODO/FIXME marker in added code",
     "fix": "Resolve it now or link a tracking issue in the comment."},
]
for _r in RISK_RULES:
    _r["_re"] = re.compile(_r["pattern"], re.MULTILINE)
    _r["_also"] = re.compile(_r["also"]) if "also" in _r else None

# Review-order categories (internal heuristic): first match wins, "low" last.
FILE_CATEGORIES = [
    ("critical", 5, r"(?<![a-z])(auth|security|password|token|secret|payment|billing|crypto|encrypt)"),
    ("high", 4, r"(?<![a-z])(api|database|db|migration|schema|model|config|env|middleware)(?![a-z]{4,})"),
    ("low", 1, r"(?<![a-z])(test|spec|mock|fixture|stories|story|readme|docs)|\.md$"),
    ("medium", 3, r"(?<![a-z])(service|controller|handler|util|helper)"),
]
SEVERITIES = ["critical", "high", "medium", "low"]
RANK = {s: i for i, s in enumerate(SEVERITIES)}


def run_git(args: List[str], cwd: Path) -> Tuple[bool, str]:
    try:
        r = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=60)
        return r.returncode == 0, r.stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, str(exc)


def parse_diff(text: str) -> List[Dict]:
    """Parse a unified diff into files with added lines (with new-file line numbers)."""
    files: List[Dict] = []
    cur: Optional[Dict] = None
    old_left = new_left = 0
    new_no = 0
    old_path: Optional[str] = None
    for line in text.splitlines():
        if old_left > 0 or new_left > 0:  # inside a hunk
            if line.startswith("+"):
                cur["added"].append((new_no, line[1:]))
                new_no += 1
                new_left -= 1
            elif line.startswith("-"):
                cur["deletions"] += 1
                old_left -= 1
            elif line.startswith("\\"):
                pass
            else:
                new_no += 1
                new_left -= 1
                old_left -= 1
            continue
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.*?) b/(.*)$", line)
            cur = {"path": m.group(2) if m else line[11:], "status": "modified", "added": [], "deletions": 0}
            files.append(cur)
            old_path = None
        elif line.startswith("--- "):
            old_path = line[4:].split("\t")[0]
            old_path = old_path[2:] if old_path.startswith("a/") else old_path
            if cur is None or cur.get("_seen_hunk"):
                cur = {"path": old_path, "status": "modified", "added": [], "deletions": 0}
                files.append(cur)
        elif line.startswith("+++ ") and cur is not None:
            p = line[4:].split("\t")[0]
            if p == "/dev/null":
                cur["status"] = "deleted"
                if old_path:
                    cur["path"] = old_path
            else:
                cur["path"] = p[2:] if p.startswith("b/") else p
        elif line.startswith("new file mode") and cur is not None:
            cur["status"] = "added"
        elif line.startswith("deleted file mode") and cur is not None:
            cur["status"] = "deleted"
        elif line.startswith("rename to ") and cur is not None:
            cur["status"] = "renamed"
            cur["path"] = line[10:]
        elif line.startswith("@@") and cur is not None:
            m = re.match(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", line)
            if m:
                old_left = int(m.group(1)) if m.group(1) is not None else 1
                new_left = int(m.group(3)) if m.group(3) is not None else 1
                new_no = int(m.group(2))
                cur["_seen_hunk"] = True
    for f in files:
        f.pop("_seen_hunk", None)
    return [f for f in files if f["added"] or f["deletions"] or f["status"] in ("added", "deleted", "renamed")]


def mask_secret(line: str, rule: Dict) -> str:
    return re.sub(r"""(["'])([^"']{4,})\1""", lambda m: m.group(1) + "****" + m.group(1), line.strip(), count=1) \
        if rule["name"] == "hardcoded_secret" else line.strip()


PLACEHOLDER = re.compile(r"(?i)^(<.*>|\$\{.*\}|\{\{.*\}\}|%\(.*\)s|x{3,}|\*{3,}|changeme|example|your[_-].*|placeholder)$")


def scan_file(f: Dict) -> List[Dict]:
    ext = Path(f["path"]).suffix.lower()
    findings = []
    for rule in RISK_RULES:
        if "exts" in rule and ext not in rule["exts"]:
            continue
        if ext in rule.get("skip", ()):
            continue
        for lineno, text in f["added"]:
            m = rule["_re"].search(text)
            if not m:
                continue
            if rule["_also"] is not None and not rule["_also"].search(text):
                continue
            if rule["name"] == "hardcoded_secret" and PLACEHOLDER.match(m.group(2)):
                continue
            findings.append({"rule": rule["name"], "severity": rule["severity"], "file": f["path"], "line": lineno,
                             "quote": mask_secret(text, rule)[:140], "message": rule["message"], "fix": rule["fix"]})
    return findings


def categorize(path: str) -> Tuple[str, int]:
    low = path.lower()
    for name, weight, pat in FILE_CATEGORIES:
        if re.search(pat, low):
            return name, weight
    return "other", 2


def complexity(files: List[Dict], findings: List[Dict]) -> int:
    """Review-effort heuristic 1-10: size (files, changed lines) plus critical/high findings."""
    n = len(files)
    lines = sum(len(f["added"]) + f["deletions"] for f in files)
    score = (3 if n > 20 else 2 if n > 10 else 1 if n > 5 else 0)
    score += (3 if lines > 500 else 2 if lines > 200 else 1 if lines > 50 else 0)
    score += min(2, sum(1 for r in findings if r["severity"] == "critical"))
    score += min(2, sum(1 for r in findings if r["severity"] == "high"))
    return min(10, max(1, score))


LABELS = [(2, "Simple"), (4, "Moderate"), (6, "Complex"), (8, "Very complex"), (10, "Critical")]


def commit_issues(repo: Path, base: str, head: str) -> Dict:
    ok, out = run_git(["log", "--format=%h %s", f"{base}...{head}"], repo)
    commits = [c for c in out.splitlines() if c.strip()] if ok else []
    issues = []
    for c in commits:
        sha, _, msg = c.partition(" ")
        if not re.match(r"^(feat|fix|docs|style|refactor|test|chore|perf|ci|build|revert)(\(.+\))?!?:", msg):
            issues.append({"commit": sha, "quote": msg[:80], "issue": "not a conventional commit",
                           "fix": "Rewrite as type(scope): summary, e.g. fix(auth): reject expired tokens"})
        if len(msg) > 72:
            issues.append({"commit": sha, "quote": msg[:80], "issue": f"subject is {len(msg)} chars (limit 72)",
                           "fix": "Shorten the subject to 72 characters and move detail to the body"})
    return {"commits": len(commits), "issues": issues}


def load_diff(args) -> Tuple[Optional[str], str, Optional[Path]]:
    """Return (diff text, source label, repo path) or exit 2."""
    src = args.input
    if src == "-":
        return sys.stdin.read(), "stdin", None
    p = Path(src)
    if not p.exists():
        die(f"input not found: {src}")
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8", errors="replace"), str(src), None
        except OSError as exc:
            die(f"cannot read {src}: {exc}")
    ok, _ = run_git(["rev-parse", "--git-dir"], p)
    if not ok:
        die(f"{src} is neither a diff file nor a git repository")
    ok, out = run_git(["diff", f"{args.base}...{args.head}"], p)
    if not ok:
        ok, out = run_git(["diff", args.base, args.head], p)
    if not ok:
        die(f"cannot diff {args.base}...{args.head} in {src} (unknown ref?)")
    return out, f"git {args.base}...{args.head}", p


def die(msg: str) -> None:
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def analyze(text: str, source: str, repo: Optional[Path], base: str, head: str) -> Dict:
    files = parse_diff(text)
    if not files:
        return {"status": "no_changes", "source": source,
                "message": "no changed files found: empty diff or input is not a unified diff"}
    findings: List[Dict] = []
    out_files = []
    for f in files:
        cat, weight = categorize(f["path"])
        risks = scan_file(f)
        findings.extend(risks)
        out_files.append({"path": f["path"], "status": f["status"], "category": cat, "priority_weight": weight,
                          "additions": len(f["added"]), "deletions": f["deletions"], "risks": len(risks)})
    out_files.sort(key=lambda x: (-x["priority_weight"], x["path"]))
    findings.sort(key=lambda r: (RANK[r["severity"]], r["file"], r["line"]))
    score = complexity(files, findings)
    commits = commit_issues(repo, base, head) if repo else {"commits": None, "issues": []}
    top: List[str] = []
    for r in findings:
        if r["rule"] not in [t.split(":")[0] for t in top] and len(top) < 3:
            top.append(f"{r['rule']}: {r['fix']} ({r['file']}:{r['line']})")
    return {
        "status": "analyzed", "source": source,
        "read": {"files": len(files), "added_lines_scanned": sum(len(f["added"]) for f in files)},
        "summary": {"files_changed": len(out_files), "total_additions": sum(f["additions"] for f in out_files),
                    "total_deletions": sum(f["deletions"] for f in out_files), "commits": commits["commits"],
                    "complexity_score": score, "complexity_label": next(l for m, l in LABELS if score <= m),
                    "complexity_note": "heuristic review-effort estimate from file count, changed lines and critical/high findings; not a defect measure"},
        "risks": {s: [r for r in findings if r["severity"] == s] for s in SEVERITIES},
        "files": out_files,
        "commit_issues": commits["issues"],
        "review_order": [f["path"] for f in out_files[:10]],
        "next_actions": top,
        "finding_count": len(findings),
    }


def render_text(a: Dict) -> str:
    if a["status"] != "analyzed":
        return f"BLOCKED: {a['message']}"
    s, lines = a["summary"], []
    counts = ", ".join(f"{len(a['risks'][k])} {k}" for k in SEVERITIES if a["risks"][k])
    verdict = f"FIX {a['finding_count']} findings ({counts})" if a["finding_count"] else "PASS: no risky patterns in added lines"
    lines.append(f"PR ANALYSIS  source: {a['source']}")
    lines.append(f"Read: {a['read']['files']} files, {a['read']['added_lines_scanned']} added lines scanned "
                 f"(+{s['total_additions']}/-{s['total_deletions']})")
    lines.append(verdict)
    for sev in SEVERITIES:
        for r in a["risks"][sev]:
            lines += [f"[{sev.upper()}] {r['file']}:{r['line']}  {r['rule']}: {r['message']}",
                      f"    > {r['quote']}", f"    fix: {r['fix']}"]
    if a["commit_issues"]:
        lines.append("Commit messages:")
        for c in a["commit_issues"][:5]:
            lines.append(f"  {c['commit']} {c['issue']}: \"{c['quote']}\" -> {c['fix']}")
    lines.append(f"Review effort (heuristic): {s['complexity_score']}/10 {s['complexity_label']}")
    lines.append("Review order: " + ", ".join(f"{p}" for p in a["review_order"][:5]))
    if a["next_actions"]:
        lines.append("Next actions:")
        lines += [f"  {i}. {t}" for i, t in enumerate(a["next_actions"], 1)]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Scan the added lines of a diff for review risks and rank files for review")
    ap.add_argument("input", nargs="?", default=".",
                    help="unified diff file, '-' for stdin, or a git repository (default: .)")
    ap.add_argument("--base", "-b", default="main", help="base ref when input is a repository (default: main)")
    ap.add_argument("--head", "-H", default="HEAD", help="head ref when input is a repository (default: HEAD)")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", help="write the report to this file")
    args = ap.parse_args()
    text, source, repo = load_diff(args)
    a = analyze(text, source, repo, args.base, args.head)
    out = json.dumps(a, indent=2) if (args.json or args.format == "json") else render_text(a)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"report written to {args.output}")
    else:
        print(out)
    if a["status"] != "analyzed":
        sys.exit(2)
    sys.exit(1 if a["finding_count"] else 0)


if __name__ == "__main__":
    main()
