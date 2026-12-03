#!/usr/bin/env python3
"""Code Quality Analyzer: static scan of a fullstack project.

Reads the source files under a folder and reports findings, each with the
offending line, the rule, the threshold and a concrete fix:
  - security patterns (hardcoded secrets, SQL built from strings, unsafe HTML,
    plain http URLs, debug code)
  - Python function complexity and length (ast based)
  - oversized files
  - dependencies pinned below a fixed version in a small built-in advisory list
  - test-file presence and documentation files

Exit codes: 0 no findings that need action, 1 findings, 2 unusable input
(missing path, not a directory, no source files found).

Usage:
    python3 code_quality_analyzer.py /path/to/project
    python3 code_quality_analyzer.py . --format json
    python3 code_quality_analyzer.py . --output report.json
"""

import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

FRONTEND_EXT = {".ts", ".tsx", ".js", ".jsx", ".vue", ".svelte"}
BACKEND_EXT = {".py", ".go", ".java", ".rb", ".php", ".cs"}
CODE_EXT = FRONTEND_EXT | BACKEND_EXT
SKIP_DIRS = {"node_modules", "vendor", ".git", "__pycache__", "dist", "build",
             ".next", ".venv", "venv", "env", "coverage", ".pytest_cache"}

# Thresholds. Complexity 10 is McCabe's recommended per-module limit (1976);
# the length and file-size limits are internal heuristics.
COMPLEXITY_LIMIT = 10
FUNCTION_LINES_LIMIT = 50
FILE_LINES_LIMIT = 500

SEV_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
ACTION_SEVERITIES = {"critical", "high", "medium"}

PLACEHOLDER = re.compile(r"your[-_ ]|change[-_ ]?me|example|placeholder|xxxx|<.*>|\$\{|process\.env|os\.environ",
                         re.IGNORECASE)

RULES = {
    "hardcoded_secret": {
        "pattern": r"""(?:password|passwd|secret|api_?key|token|auth)\w*\s*[=:]\s*['"][^'"]{8,}['"]""",
        "severity": "critical",
        "message": "Hardcoded secret literal",
        "fix": "Move the value to an environment variable (process.env.X / os.environ['X']), rotate it, and commit only a placeholder in .env.example.",
    },
    "sql_injection": {
        "pattern": r"""(?:execute|query|raw)\s*\(\s*(?:f['"]|`[^`]*\$\{|['"][^'"]*['"]\s*(?:\+|%)|[^)]*\.format\()""",
        "severity": "high",
        "message": "SQL built from string interpolation or concatenation",
        "fix": "Use a parameterised query: execute('... WHERE id = %s', (user_id,)) or the ORM's bound parameters.",
    },
    "xss_html": {
        "pattern": r"innerHTML\s*=|v-html|dangerouslySetInnerHTML",
        "severity": "medium",
        "message": "Unescaped HTML rendering",
        "fix": "Render text with textContent / normal JSX interpolation, or sanitise with a vetted library (e.g. DOMPurify) before inserting HTML.",
    },
    "insecure_http": {
        "pattern": r"http://(?!localhost|127\.0\.0\.1|0\.0\.0\.0|www\.w3\.org|schemas\.|example\.)",
        "severity": "medium",
        "message": "Plain http:// URL to a non-local host",
        "fix": "Change the URL to https:// (and enable HSTS on your own hosts).",
    },
    "debug_code": {
        "pattern": r"console\.log\(|\bdebugger\b|DEBUG\s*=\s*True|^\s*print\(",
        "severity": "low",
        "message": "Debug code left in source",
        "fix": "Remove it or replace with the project's logger at an appropriate level.",
    },
    "todo_fixme": {
        "pattern": r"(?:TODO|FIXME|HACK|XXX)\b",
        "severity": "info",
        "message": "Unresolved TODO/FIXME marker",
        "fix": "Resolve it or open a tracked issue and reference the issue number in the comment.",
    },
}

# Small built-in advisory list (not a CVE database). Fix versions per the cited advisories.
KNOWN_VULNERABLE = {
    "lodash": ((4, 17, 21), "CVE-2021-23337"),
    "axios": ((0, 21, 2), "CVE-2021-3749"),
    "minimist": ((1, 2, 6), "CVE-2021-44906"),
    "jsonwebtoken": ((9, 0, 0), "CVE-2022-23529"),
}


def is_test_file(path):
    name = path.name.lower()
    return (".test." in name or ".spec." in name or name.startswith("test_")
            or path.stem.lower().endswith("_test") or "tests" in path.parts
            or "__tests__" in path.parts)


def parse_version(spec):
    m = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", spec)
    if not m:
        return None
    return tuple(int(x) if x else 0 for x in m.groups())


def collect_files(root):
    files = []
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.is_file() and p.suffix in CODE_EXT:
            files.append(p)
    return files


def read_text(path):
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def scan_lines(rel, content, test_file):
    out = []
    compiled = {k: re.compile(v["pattern"], re.IGNORECASE if k != "debug_code" else 0) for k, v in RULES.items()}
    for n, line in enumerate(content.split("\n"), 1):
        for key, rx in compiled.items():
            if test_file and key in ("debug_code", "hardcoded_secret", "insecure_http"):
                continue
            m = rx.search(line)
            if not m:
                continue
            if key == "hardcoded_secret" and PLACEHOLDER.search(line):
                continue
            r = RULES[key]
            out.append({"rule": key, "severity": r["severity"], "file": rel, "line": n,
                        "excerpt": line.strip()[:160], "message": r["message"], "fix": r["fix"]})
    return out


def python_functions(rel, content):
    out = []
    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return out
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        cc = 1
        for sub in ast.walk(node):
            if isinstance(sub, (ast.If, ast.For, ast.AsyncFor, ast.While, ast.ExceptHandler,
                                ast.IfExp, ast.Assert)):
                cc += 1
            elif isinstance(sub, ast.BoolOp):
                cc += len(sub.values) - 1
            elif isinstance(sub, ast.comprehension):
                cc += 1 + len(sub.ifs)
        length = (node.end_lineno or node.lineno) - node.lineno + 1
        if cc > COMPLEXITY_LIMIT:
            out.append({"rule": "complex_function", "severity": "low", "file": rel, "line": node.lineno,
                        "excerpt": f"def {node.name}(...)  cyclomatic complexity {cc} (limit {COMPLEXITY_LIMIT}, McCabe 1976)",
                        "message": "Function too complex",
                        "fix": f"Split {node.name}() into smaller functions; extract each branch group into a helper and use early returns."})
        if length > FUNCTION_LINES_LIMIT:
            out.append({"rule": "long_function", "severity": "low", "file": rel, "line": node.lineno,
                        "excerpt": f"def {node.name}(...)  {length} lines (limit {FUNCTION_LINES_LIMIT}, internal heuristic)",
                        "message": "Function too long",
                        "fix": f"Extract cohesive blocks of {node.name}() into named helpers of under {FUNCTION_LINES_LIMIT} lines."})
    return out


def analyze_dependencies(root):
    res = {"package_managers": [], "total_deps": 0, "vulnerable": [], "unreadable": []}
    pj = root / "package.json"
    if pj.is_file():
        res["package_managers"].append("npm")
        try:
            pkg = json.loads(pj.read_text(encoding="utf-8"))
            deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
            res["total_deps"] += len(deps)
            for dep, spec in deps.items():
                if dep in KNOWN_VULNERABLE and isinstance(spec, str):
                    fixed, cve = KNOWN_VULNERABLE[dep]
                    cur = parse_version(spec)
                    if cur and cur < fixed:
                        fv = ".".join(map(str, fixed))
                        res["vulnerable"].append({
                            "rule": "vulnerable_dependency", "severity": "high", "file": "package.json", "line": 0,
                            "excerpt": f'"{dep}": "{spec}"', "message": f"{dep} below {fv} ({cve})",
                            "fix": f"npm install {dep}@^{fv}"})
        except (ValueError, OSError, AttributeError):
            res["unreadable"].append("package.json")
    rq = root / "requirements.txt"
    if rq.is_file():
        res["package_managers"].append("pip")
        txt = read_text(rq) or ""
        res["total_deps"] += len([l for l in txt.splitlines() if l.strip() and not l.lstrip().startswith("#")])
    if (root / "go.mod").is_file():
        res["package_managers"].append("go")
    return res


def analyze_docs(root):
    def has(names):
        return any((root / n).exists() for n in names)
    return {"readme": has(["README.md", "README.rst", "README.txt", "readme.md"]),
            "license": has(["LICENSE", "LICENSE.md", "LICENSE.txt"]),
            "contributing": has(["CONTRIBUTING.md"]),
            "changelog": has(["CHANGELOG.md", "HISTORY.md", "CHANGES.md"])}


def analyze_project(root):
    files = collect_files(root)
    if not files:
        return None
    findings = []
    langs = defaultdict(lambda: {"files": 0, "lines": 0})
    src = tests = unread = 0
    total_lines = 0
    for f in files:
        rel = str(f.relative_to(root))
        content = read_text(f)
        if content is None:
            unread += 1
            continue
        n = content.count("\n") + 1
        total_lines += n
        langs[f.suffix.lstrip(".")]["files"] += 1
        langs[f.suffix.lstrip(".")]["lines"] += n
        t = is_test_file(f.relative_to(root))
        if t:
            tests += 1
        else:
            src += 1
        findings += scan_lines(rel, content, t)
        if f.suffix == ".py" and not t:
            findings += python_functions(rel, content)
        if n > FILE_LINES_LIMIT:
            findings.append({"rule": "large_file", "severity": "low", "file": rel, "line": 1,
                             "excerpt": f"{n} lines (limit {FILE_LINES_LIMIT}, internal heuristic)",
                             "message": "File too large",
                             "fix": "Split the file by responsibility (one module per feature or layer)."})
    deps = analyze_dependencies(root)
    findings += deps["vulnerable"]
    if src and tests == 0:
        findings.append({"rule": "no_tests", "severity": "medium", "file": ".", "line": 0,
                         "excerpt": f"{src} source files, 0 test files",
                         "message": "No test files found",
                         "fix": "Add at least one test per module, e.g. tests/test_<module>.py or <module>.test.ts, and run them in CI."})
    docs = analyze_docs(root)
    if not docs["readme"]:
        findings.append({"rule": "no_readme", "severity": "low", "file": ".", "line": 0,
                         "excerpt": "no README.md at project root", "message": "Missing README",
                         "fix": "Add README.md with what the project is, how to install, run and test it."})
    for bad in deps["unreadable"]:
        findings.append({"rule": "unreadable_manifest", "severity": "medium", "file": bad, "line": 0,
                         "excerpt": f"{bad} is not valid JSON", "message": "Dependency manifest unreadable",
                         "fix": f"Fix the JSON syntax in {bad} (run: python3 -m json.tool {bad})."})
    findings.sort(key=lambda x: (SEV_ORDER[x["severity"]], x["file"], x["line"]))
    counts = {s: sum(1 for x in findings if x["severity"] == s) for s in SEV_ORDER}
    actionable = sum(counts[s] for s in ACTION_SEVERITIES)
    seen, actions = set(), []
    for x in findings:
        if x["severity"] in ACTION_SEVERITIES and x["rule"] not in seen:
            seen.add(x["rule"])
            actions.append(f"[{x['severity']}] {x['message']} ({x['file']}:{x['line']}): {x['fix']}")
        if len(actions) == 3:
            break
    return {
        "verdict": "PASS" if actionable == 0 else f"FIX {actionable} issues",
        "read": {"files": len(files), "unreadable_files": unread, "lines": total_lines,
                 "source_files": src, "test_files": tests, "languages": dict(langs),
                 "dependencies": {k: deps[k] for k in ("package_managers", "total_deps")}},
        "counts": counts,
        "findings": findings,
        "documentation": docs,
        "next_actions": actions,
        "notes": ["Test files are counted by name, not coverage; run the test runner for real coverage.",
                  "Dependency check uses a 4-package built-in list; run npm audit / pip-audit for full coverage.",
                  "Per-function complexity and length are measured for Python only."],
    }


def print_report(a, verbose):
    r = a["read"]
    print(f"Read {r['files']} source files, {r['lines']:,} lines "
          f"({r['source_files']} source, {r['test_files']} test); "
          f"manifests: {', '.join(r['dependencies']['package_managers']) or 'none'}")
    print("Findings: " + ", ".join(f"{s} {n}" for s, n in a["counts"].items() if n) if a["findings"] else "Findings: none")
    shown = a["findings"] if verbose else [f for f in a["findings"] if f["severity"] in ACTION_SEVERITIES][:15]
    for f in shown:
        loc = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
        print(f"\n[{f['severity'].upper()}] {f['rule']}  {loc}")
        print(f"  found: {f['excerpt']}")
        print(f"  fix:   {f['fix']}")
    hidden = len(a["findings"]) - len(shown)
    if hidden > 0:
        print(f"\n({hidden} lower-severity findings hidden; use --verbose)")
    if a["next_actions"]:
        print("\nNext actions:")
        for i, x in enumerate(a["next_actions"], 1):
            print(f"  {i}. {x}")
    print("\nNote: " + " ".join(a["notes"][:2]))
    print(a["verdict"])


def main():
    p = argparse.ArgumentParser(description="Static code-quality scan of a fullstack project",
                                epilog="Exit: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("project_path", nargs="?", default=".", help="project directory (default: .)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", "-o", help="also write the JSON report to this file")
    p.add_argument("--verbose", "-v", action="store_true", help="list low/info findings too")
    args = p.parse_args()

    root = Path(args.project_path).resolve()
    if not root.is_dir():
        print(f"error: not a directory: {root}", file=sys.stderr)
        return 2
    a = analyze_project(root)
    if a is None:
        print(f"error: no source files ({', '.join(sorted(CODE_EXT))}) found under {root}", file=sys.stderr)
        return 2
    if args.output:
        try:
            Path(args.output).write_text(json.dumps(a, indent=2))
        except OSError as exc:
            print(f"error: cannot write {args.output}: {exc}", file=sys.stderr)
            return 2
    if args.json or args.format == "json":
        print(json.dumps(a, indent=2))
    else:
        print_report(a, args.verbose)
    return 0 if a["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
