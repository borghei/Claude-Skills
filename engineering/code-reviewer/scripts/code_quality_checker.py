#!/usr/bin/env python3
"""Code Quality Checker

Finds structural smells in source files: long functions, too many parameters, high cyclomatic
complexity, deep nesting, god classes, magic numbers, commented-out code, bare/swallowed excepts and
unused imports (Python), plus a few SOLID-flavoured signals.

Python files are parsed with the ast module (exact). TypeScript, JavaScript, Go, Swift and Kotlin use
regex plus brace matching after comments and strings are blanked out (approximate; line numbers are
exact, boundaries are not).

Usage:
    python3 code_quality_checker.py path/to/file.py
    python3 code_quality_checker.py src/ --language typescript --format json

Exit codes: 0 no findings, 1 findings, 2 unusable input (missing path, empty file, no supported
files, nothing parseable, Python syntax error).
"""

import argparse
import ast
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

LANGUAGE_EXTENSIONS = {
    "python": [".py"], "typescript": [".ts", ".tsx"], "javascript": [".js", ".jsx", ".mjs"],
    "go": [".go"], "swift": [".swift"], "kotlin": [".kt", ".kts"],
}

# Internal heuristics except complexity: 10 is the limit McCabe proposed in his 1976 paper.
THRESHOLDS = {
    "long_function_lines": 50,
    "too_many_parameters": 5,
    "high_complexity": 10,
    "deep_nesting": 4,
    "god_class_methods": 20,
    "max_imports": 15,
}
SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "build", ".tox", "vendor"}
COMMON_NUMBERS = {100, 200, 201, 204, 301, 302, 400, 401, 403, 404, 409, 422, 429, 500, 502, 503, 1000, 1024}
SEV_RANK = {"high": 0, "medium": 1, "low": 2}


def detect_language(p: Path) -> Optional[str]:
    for lang, exts in LANGUAGE_EXTENSIONS.items():
        if p.suffix.lower() in exts:
            return lang
    return None


def strip_noise(src: str, lang: str) -> str:
    """Blank comments and string contents (keeps length and newlines, so offsets and line numbers hold)."""
    out, i, n = [], 0, len(src)
    hash_comment = lang == "python"
    while i < n:
        c = src[i]
        nxt = src[i:i + 2]
        if hash_comment and c == "#" or (not hash_comment and nxt == "//"):
            j = src.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i)); i = j
        elif not hash_comment and nxt == "/*":
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in src[i:j])); i = j
        elif c in "'\"`":
            q = src[i:i + 3] if src[i:i + 3] in ('"""', "'''") else c
            j = i + len(q)
            while j < n and not src.startswith(q, j):
                j += 2 if src[j] == "\\" else 1
                if len(q) == 1 and j < n and src[j] == "\n" and c != "`":
                    break
            j = min(n, j + len(q))
            out.append(q[0] + "".join(ch if ch == "\n" else " " for ch in src[i + 1:j - 1]) + (q[0] if j - i >= 2 else ""))
            i = j
        else:
            out.append(c); i += 1
    return "".join(out)


def line_of(src: str, pos: int) -> int:
    return src.count("\n", 0, pos) + 1


def split_params(s: str) -> List[str]:
    parts, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([{<":
            depth += 1
        elif ch in ")]}>":
            depth -= 1
        if ch == "," and depth <= 0:
            parts.append(cur); cur = ""
        else:
            cur += ch
    parts.append(cur)
    return [p.strip() for p in parts if p.strip()]


def finding(ftype, sev, path, line, quote, msg, fix, rule) -> Dict:
    return {"type": ftype, "severity": sev, "file": path, "line": line, "quote": quote.strip()[:140],
            "message": msg, "fix": fix, "rule": rule}


# ---------------------------------------------------------------- Python (ast)
class FuncVisitor(ast.NodeVisitor):
    """Cyclomatic complexity and max nesting for one function, not descending into nested defs."""
    def __init__(self):
        self.cc, self.depth, self.max_depth = 1, 0, 0

    def _nest(self, node):
        self.depth += 1
        self.max_depth = max(self.max_depth, self.depth)
        self.generic_visit(node)
        self.depth -= 1

    def visit_If(self, n): self.cc += 1; self._nest(n)
    def visit_For(self, n): self.cc += 1; self._nest(n)
    visit_AsyncFor = visit_For
    def visit_While(self, n): self.cc += 1; self._nest(n)
    def visit_Try(self, n): self._nest(n)
    visit_With = visit_AsyncWith = lambda self, n: self._nest(n)
    def visit_ExceptHandler(self, n): self.cc += 1; self.generic_visit(n)
    def visit_IfExp(self, n): self.cc += 1; self.generic_visit(n)
    def visit_BoolOp(self, n): self.cc += len(n.values) - 1; self.generic_visit(n)
    def visit_comprehension(self, n): self.cc += len(n.ifs); self.generic_visit(n)
    def visit_match_case(self, n): self.cc += 1; self.generic_visit(n)
    def visit_FunctionDef(self, n): pass
    visit_AsyncFunctionDef = visit_Lambda = visit_ClassDef = visit_FunctionDef


def analyze_python(path: str, src: str) -> Tuple[List[Dict], Dict]:
    tree = ast.parse(src)  # SyntaxError handled by caller
    lines = src.splitlines()
    fs: List[Dict] = []
    funcs = classes = 0

    def q(n): return lines[n - 1] if 0 < n <= len(lines) else ""

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs += 1
            n_lines = node.end_lineno - node.lineno + 1
            a = node.args
            names = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs] + ([a.vararg.arg] if a.vararg else []) + ([a.kwarg.arg] if a.kwarg else [])
            n_params = len([x for x in names if x not in ("self", "cls")])
            v = FuncVisitor()
            for stmt in node.body:
                v.visit(stmt)
            if n_lines > THRESHOLDS["long_function_lines"]:
                fs.append(finding("long_function", "medium", path, node.lineno, q(node.lineno),
                                  f"'{node.name}' is {n_lines} lines (limit {THRESHOLDS['long_function_lines']}, internal heuristic)",
                                  f"Extract cohesive blocks of '{node.name}' into helper functions of under {THRESHOLDS['long_function_lines']} lines each",
                                  "function length"))
            if n_params > THRESHOLDS["too_many_parameters"]:
                fs.append(finding("too_many_parameters", "low", path, node.lineno, q(node.lineno),
                                  f"'{node.name}' takes {n_params} parameters (limit {THRESHOLDS['too_many_parameters']}, internal heuristic)",
                                  "Group related parameters into a dataclass or options object", "parameter count"))
            if v.cc > THRESHOLDS["high_complexity"]:
                fs.append(finding("high_complexity", "high" if v.cc > 20 else "medium", path, node.lineno, q(node.lineno),
                                  f"'{node.name}' has cyclomatic complexity {v.cc} (limit {THRESHOLDS['high_complexity']}, McCabe 1976)",
                                  "Replace nested branches with early returns, lookup tables or smaller functions", "cyclomatic complexity"))
            if v.max_depth > THRESHOLDS["deep_nesting"]:
                fs.append(finding("deep_nesting", "medium", path, node.lineno, q(node.lineno),
                                  f"'{node.name}' nests control flow {v.max_depth} levels deep (limit {THRESHOLDS['deep_nesting']}, internal heuristic)",
                                  "Flatten with guard clauses (return/continue early) or extract the inner block", "nesting depth"))
        elif isinstance(node, ast.ClassDef):
            classes += 1
            methods = sum(isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)) for b in node.body)
            if methods > THRESHOLDS["god_class_methods"]:
                fs.append(finding("god_class", "high", path, node.lineno, q(node.lineno),
                                  f"class '{node.name}' has {methods} methods (limit {THRESHOLDS['god_class_methods']}, internal heuristic)",
                                  "Split it by responsibility into smaller classes and compose them", "class size"))
        elif isinstance(node, ast.ExceptHandler):
            swallowed = all(isinstance(b, (ast.Pass, ast.Continue)) or (isinstance(b, ast.Expr) and isinstance(b.value, ast.Constant)) for b in node.body)
            if node.type is None:
                fs.append(finding("bare_except", "medium", path, node.lineno, q(node.lineno),
                                  "bare 'except:' also catches KeyboardInterrupt and SystemExit",
                                  "Catch the specific exception types you expect (or 'except Exception' with logging)", "error handling"))
            elif swallowed:
                fs.append(finding("swallowed_exception", "medium", path, node.lineno, q(node.lineno),
                                  "exception caught and silently ignored",
                                  "Log it, re-raise, or handle it; add a comment only if ignoring is intended", "error handling"))
    # unused imports (skip package __init__ re-exports)
    if not path.endswith("__init__.py"):
        imported: Dict[str, int] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for al in node.names:
                    imported[(al.asname or al.name).split(".")[0]] = node.lineno
            elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                for al in node.names:
                    if al.name != "*":
                        imported[al.asname or al.name] = node.lineno
        used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        text_refs = " ".join(c.value for c in ast.walk(tree) if isinstance(c, ast.Constant) and isinstance(c.value, str))
        for name, ln in sorted(imported.items(), key=lambda kv: kv[1]):
            if name not in used and not re.search(r"\b" + re.escape(name) + r"\b", text_refs):
                fs.append(finding("unused_import", "low", path, ln, q(ln), f"'{name}' is imported but never used",
                                  f"Delete the import of '{name}'", "unused import"))
    return fs, {"functions": funcs, "classes": classes}


# ---------------------------------------------------------------- brace languages (regex)
FUNC_PATTERNS = {
    "typescript": [r"\bfunction\s*\*?\s+(?P<name>\w+)\s*(?:<[^>]*>)?\s*\((?P<params>[^)]*)\)",
                   r"\b(?:const|let|var)\s+(?P<name>\w+)\s*(?::[^=]+)?=\s*(?:async\s+)?\((?P<params>[^)]*)\)\s*(?::[^=]+?)?=>",
                   r"^[ \t]*(?:(?:public|private|protected|static|async|readonly)\s+)*(?P<name>\w+)\s*\((?P<params>[^)]*)\)\s*(?::\s*[^{;=]+)?\{"],
    "go": [r"\bfunc\s+(?:\((?P<recv>[^)]*)\)\s*)?(?P<name>\w+)\s*\((?P<params>[^)]*)\)"],
    "swift": [r"\bfunc\s+(?P<name>\w+)\s*(?:<[^>]*>)?\s*\((?P<params>[^)]*)\)"],
    "kotlin": [r"\bfun\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?(?P<name>\w+)\s*\((?P<params>[^)]*)\)"],
}
FUNC_PATTERNS["javascript"] = FUNC_PATTERNS["typescript"]
CLASS_PATTERNS = {"typescript": r"\bclass\s+(\w+)", "javascript": r"\bclass\s+(\w+)", "swift": r"\b(?:class|struct)\s+(\w+)",
                  "kotlin": r"\b(?:data\s+|sealed\s+|open\s+|abstract\s+)?class\s+(\w+)", "go": r"\btype\s+(\w+)\s+struct"}
NOT_FUNC = {"if", "for", "while", "switch", "catch", "return", "function", "constructor_", "else", "do", "with", "super"}


def match_brace(s: str, open_pos: int) -> int:
    depth = 0
    for i in range(open_pos, len(s)):
        if s[i] == "{":
            depth += 1
        elif s[i] == "}":
            depth -= 1
            if depth == 0:
                return i
    return len(s) - 1


def complexity_regex(body: str, lang: str) -> int:
    cc = 1 + len(re.findall(r"\b(if|for|while|case|catch|guard)\b", body)) + len(re.findall(r"&&|\|\||\?\?", body))
    cc += len(re.findall(r"\)\s*\?|\w\s*\?\s*[^:?.\s]", body)) if lang in ("typescript", "javascript") else 0
    return cc


def analyze_braces(path: str, src: str, lang: str) -> Tuple[List[Dict], Dict]:
    clean = strip_noise(src, lang)
    lines = src.splitlines()
    fs: List[Dict] = []
    seen_starts = set()
    funcs = []
    for pat in FUNC_PATTERNS[lang]:
        for m in re.finditer(pat, clean, re.MULTILINE):
            name = m.group("name")
            if name in NOT_FUNC or m.start("name") in seen_starts:
                continue
            seen_starts.add(m.start("name"))
            rest = clean[m.end():m.end() + 400]
            cands = [(rest.find(ch), ch) for ch in ("{", ";", "=>") if rest.find(ch) >= 0]
            first = min(cands) if cands else (-1, "")
            if pat.endswith(r"\{"):  # method pattern already ends on the brace
                open_pos = m.end() - 1
                end = match_brace(clean, open_pos)
            elif first[1] == "{":
                open_pos = m.end() + first[0]
                end = match_brace(clean, open_pos)
            else:
                end = m.end() + (first[0] if first[0] >= 0 else 0)
            body = clean[m.end():end + 1]
            funcs.append({"name": name, "start": m.start("name"), "end": end, "line": line_of(clean, m.start("name")),
                          "lines": line_of(clean, end) - line_of(clean, m.start("name")) + 1,
                          "params": len(split_params(m.group("params"))), "cc": complexity_regex(body, lang),
                          "recv": (m.groupdict().get("recv") or "")})
    def q(n): return lines[n - 1] if 0 < n <= len(lines) else ""
    for f in funcs:
        if f["lines"] > THRESHOLDS["long_function_lines"]:
            fs.append(finding("long_function", "medium", path, f["line"], q(f["line"]),
                              f"'{f['name']}' is about {f['lines']} lines (limit {THRESHOLDS['long_function_lines']}, internal heuristic)",
                              f"Extract cohesive blocks of '{f['name']}' into helper functions", "function length"))
        if f["params"] > THRESHOLDS["too_many_parameters"]:
            fs.append(finding("too_many_parameters", "low", path, f["line"], q(f["line"]),
                              f"'{f['name']}' takes {f['params']} parameters (limit {THRESHOLDS['too_many_parameters']}, internal heuristic)",
                              "Group related parameters into one options object or struct", "parameter count"))
        if f["cc"] > THRESHOLDS["high_complexity"]:
            fs.append(finding("high_complexity", "high" if f["cc"] > 20 else "medium", path, f["line"], q(f["line"]),
                              f"'{f['name']}' has estimated cyclomatic complexity {f['cc']} (limit {THRESHOLDS['high_complexity']}, McCabe 1976)",
                              "Use early returns, lookup tables or smaller functions", "cyclomatic complexity"))
    classes = []
    cpat = CLASS_PATTERNS[lang]
    for m in re.finditer(cpat, clean):
        brace = clean.find("{", m.end())
        if brace < 0:
            continue
        end = match_brace(clean, brace)
        if lang == "go":
            methods = sum(1 for f in funcs if f["recv"] and re.search(r"\b" + re.escape(m.group(1)) + r"\b", f["recv"]))
        else:
            methods = sum(1 for f in funcs if brace < f["start"] < end)
        classes.append({"name": m.group(1), "line": line_of(clean, m.start())})
        if methods > THRESHOLDS["god_class_methods"]:
            fs.append(finding("god_class", "high", path, classes[-1]["line"], q(classes[-1]["line"]),
                              f"'{m.group(1)}' has {methods} methods (limit {THRESHOLDS['god_class_methods']}, internal heuristic)",
                              "Split it by responsibility into smaller types and compose them", "class size"))
    return fs, {"functions": len(funcs), "classes": len(classes)}


# ---------------------------------------------------------------- shared line-level checks
CONST_LINE = re.compile(r"^\s*(?:export\s+)?(?:(?:const|final|static|val|let|var|public|private)\s+)*[A-Z][A-Z0-9_]*\s*(?::[^=]+)?[:=]")
IS_TEST = re.compile(r"(^|[/_.])(test|tests|spec)([/_.]|$)|_test\.|\.test\.|\.spec\.")


def line_checks(path: str, src: str, lang: str) -> List[Dict]:
    fs: List[Dict] = []
    clean_lines = strip_noise(src, lang).splitlines()
    orig = src.splitlines()
    is_test = bool(IS_TEST.search(path.lower()))
    magic: List[Dict] = []
    for i, cl in enumerate(clean_lines, 1):
        if not is_test and not CONST_LINE.match(cl) and not re.match(r"\s*(import|from|package)\b", cl):
            for m in re.finditer(r"(?<![\w.])\d{3,}(?![\w.])", cl):
                if int(m.group()) in COMMON_NUMBERS:
                    continue
                magic.append(finding("magic_number", "low", path, i, orig[i - 1], f"unexplained literal {m.group()}",
                                     f"Give it a descriptive constant (NAME = {m.group()}) and use the name here", "magic number"))
                break
    fs += magic[:10]
    if len(magic) > 10:
        fs[-1]["message"] += f" (+{len(magic) - 10} more magic numbers in this file not listed)"
    cm = re.compile(r"^\s*(?:#|//)\s*(if\b.*[:{]\s*$|for\b.*[:{]\s*$|while\b.*[:{]\s*$|def\s+\w+\(|function\s+\w+\(|class\s+\w+.*[:{]\s*$|(?:const|let|var)\s+\w+\s*=|\w+\([^)]*\)\s*;?\s*$|return\b.*;\s*$)")
    for i, line in enumerate(orig, 1):
        if cm.match(line):
            fs.append(finding("commented_code", "low", path, i, line, "commented-out code",
                              "Delete it; version control keeps the history", "dead code"))
    clean = "\n".join(clean_lines)
    tcs = [m for m in re.finditer(r"\bisinstance\(|\btype\([^)]*\)\s*==|\btypeof\s+\w+\s*===", clean)]
    if len(tcs) > 2:
        ln = line_of(clean, tcs[0].start())
        fs.append(finding("solid_ocp", "medium", path, ln, orig[ln - 1], f"{len(tcs)} runtime type checks (limit 2, internal heuristic): behaviour switches on type",
                          "Move the per-type behaviour behind a shared method or interface (Open/Closed)", "OCP"))
    ni = [m for m in re.finditer(r"raise\s+NotImplementedError|\bTODO\(\)|fatalError\(\s*\"not implemented", src)]
    if len(ni) >= 3:
        ln = line_of(src, ni[0].start())
        fs.append(finding("solid_isp", "low", path, ln, orig[ln - 1], f"{len(ni)} methods that only raise 'not implemented' (judgement call; abstract bases do this legitimately)",
                          "If subclasses must stub these out, split the interface (Interface Segregation)", "ISP"))
    imports = [m for m in re.finditer(r"^(?:import|from)\s+\S+", clean, re.MULTILINE)]
    if len(imports) > THRESHOLDS["max_imports"]:
        ln = line_of(clean, imports[0].start())
        fs.append(finding("solid_dip", "low", path, ln, orig[ln - 1], f"{len(imports)} import statements (limit {THRESHOLDS['max_imports']}, internal heuristic)",
                          "Inject collaborators through constructor parameters or split the module", "DIP"))
    return fs


def analyze_file(p: Path, shown: str) -> Dict:
    lang = detect_language(p)
    if not lang:
        return {"error": f"unsupported file type {p.suffix or '(none)'}"}
    try:
        src = p.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        return {"error": f"cannot read: {exc}"}
    if not src.strip():
        return {"error": "file is empty"}
    try:
        if lang == "python":
            fs, counts = analyze_python(shown, src)
            if not counts["functions"] and not counts["classes"] and not re.search(r"^\s*(import|from)\s|^\s*\w+\s*=|\w+\(", src, re.M):
                return {"error": "no recognisable code (no functions, classes, imports, assignments or calls)"}
        else:
            if not re.search(r"[{};=()]", strip_noise(src, lang)):
                return {"error": "no recognisable code (no braces, calls or assignments)"}
            fs, counts = analyze_braces(shown, src, lang)
    except SyntaxError as exc:
        return {"error": f"Python syntax error at line {exc.lineno}: {exc.msg}"}
    except (ValueError, RecursionError) as exc:
        return {"error": f"cannot parse: {exc}"}
    fs += line_checks(shown, src, lang)
    return {"file": shown, "language": lang, "lines": src.count("\n") + 1, "findings": fs, **counts}


def collect(target: Path, language: Optional[str], recursive: bool) -> List[Path]:
    exts = LANGUAGE_EXTENSIONS[language] if language else [e for v in LANGUAGE_EXTENSIONS.values() for e in v]
    it = target.rglob("*") if recursive else target.glob("*")
    return sorted(p for p in it if p.is_file() and p.suffix.lower() in exts and not (set(p.relative_to(target).parts[:-1]) & SKIP_DIRS))


def analyze(target: Path, language: Optional[str], recursive: bool) -> Dict:
    if target.is_file():
        r = analyze_file(target, str(target))
        if "error" in r:
            return {"status": "unusable", "message": f"{target}: {r['error']}"}
        results, skipped = [r], []
    else:
        files = collect(target, language, recursive)
        if not files:
            return {"status": "unusable", "message": f"no supported source files under {target}"}
        results, skipped = [], []
        for p in files:
            r = analyze_file(p, str(p.relative_to(target)))
            (skipped.append({"file": str(p.relative_to(target)), "reason": r["error"]}) if "error" in r else results.append(r))
        if not results:
            return {"status": "unusable", "message": f"no file under {target} could be parsed ({skipped[0]['file']}: {skipped[0]['reason']})"}
    findings = sorted((f for r in results for f in r["findings"]), key=lambda f: (SEV_RANK[f["severity"]], f["file"], f["line"]))
    nxt: List[str] = []
    for f in findings:
        if f["type"] not in [n.split(":")[0] for n in nxt] and len(nxt) < 3:
            nxt.append(f"{f['type']}: {f['fix']} ({f['file']}:{f['line']})")
    return {"status": "analyzed", "target": str(target),
            "read": {"files": len(results), "functions": sum(r["functions"] for r in results),
                     "classes": sum(r["classes"] for r in results), "lines": sum(r["lines"] for r in results),
                     "skipped": skipped},
            "thresholds": THRESHOLDS, "finding_count": len(findings), "findings": findings, "next_actions": nxt,
            "files": [{**{k: r[k] for k in ("file", "language", "lines", "functions", "classes")}, "findings": len(r["findings"])} for r in results]}


def render_text(a: Dict) -> str:
    if a["status"] != "analyzed":
        return f"BLOCKED: {a['message']}"
    r = a["read"]
    out = [f"CODE QUALITY  target: {a['target']}",
           f"Read: {r['files']} files, {r['lines']} lines, {r['functions']} functions, {r['classes']} classes"
           + (f"; skipped {len(r['skipped'])} (" + "; ".join(f"{s['file']}: {s['reason']}" for s in r['skipped'][:3]) + ")" if r["skipped"] else "")]
    out.append(f"FIX {a['finding_count']} findings" if a["finding_count"] else "PASS: no smells above the thresholds")
    for f in a["findings"][:40]:
        out += [f"[{f['severity'].upper()}] {f['file']}:{f['line']}  {f['type']}: {f['message']}", f"    > {f['quote']}", f"    fix: {f['fix']}"]
    if a["finding_count"] > 40:
        out.append(f"... {a['finding_count'] - 40} more in --format json")
    if a["next_actions"]:
        out.append("Next actions:")
        out += [f"  {i}. {t}" for i, t in enumerate(a["next_actions"], 1)]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze code quality, smells, and SOLID-flavoured signals")
    ap.add_argument("path", help="file or directory to analyze")
    ap.add_argument("--recursive", "-r", action="store_true", default=True, help="recurse into directories (default; kept for compatibility)")
    ap.add_argument("--no-recursive", dest="recursive", action="store_false", help="only the top level of a directory")
    ap.add_argument("--language", "-l", choices=list(LANGUAGE_EXTENSIONS), help="only analyze this language")
    ap.add_argument("--format", choices=["text", "json"], default="text", help="output format (default: text)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", "-o", help="write the report to this file")
    args = ap.parse_args()
    target = Path(args.path)
    if not target.exists():
        print(f"error: path does not exist: {target}", file=sys.stderr)
        sys.exit(2)
    a = analyze(target, args.language, args.recursive)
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
