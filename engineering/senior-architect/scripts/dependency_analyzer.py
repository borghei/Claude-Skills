#!/usr/bin/env python3
"""
Dependency Analyzer

Analyzes project dependencies for:
- Dependency tree (direct and transitive)
- Circular dependencies between modules
- Coupling score (0-100)
- Outdated packages (basic detection)

Supports:
- npm/yarn (package.json)
- Python (requirements.txt, pyproject.toml)
- Go (go.mod)
- Rust (Cargo.toml)
"""

import ast
import os
import sys
import json
import argparse
import re
from pathlib import Path
from typing import Dict, List, Set, Tuple, Optional
from collections import defaultdict


class DependencyAnalyzer:
    """Analyzes project dependencies and module coupling."""

    def __init__(self, project_path: Path, verbose: bool = False):
        self.project_path = project_path
        self.verbose = verbose

        # Results
        self.direct_deps: Dict[str, str] = {}  # name -> version
        self.dev_deps: Dict[str, str] = {}
        self.internal_modules: Dict[str, Set[str]] = defaultdict(set)  # module -> imports
        self.circular_deps: List[List[str]] = []
        self.coupling_score = None  # None = fewer than 3 modules, not scored
        self.files_read = 0
        self.import_sites: Dict[Tuple[str, str], Tuple[str, int, str]] = {}
        self.issues: List[Dict] = []
        self.recommendations: List[str] = []
        self.package_manager: Optional[str] = None

    def analyze(self) -> Dict:
        """Run full dependency analysis."""
        self._detect_package_manager()
        self._parse_dependencies()
        self._scan_internal_modules()
        self._detect_circular_dependencies()
        self._calculate_coupling_score()
        self._generate_recommendations()

        return self._build_report()

    def _detect_package_manager(self):
        """Detect which package manager is used."""
        if (self.project_path / 'package.json').exists():
            self.package_manager = 'npm'
        elif (self.project_path / 'requirements.txt').exists():
            self.package_manager = 'pip'
        elif (self.project_path / 'pyproject.toml').exists():
            self.package_manager = 'poetry'
        elif (self.project_path / 'go.mod').exists():
            self.package_manager = 'go'
        elif (self.project_path / 'Cargo.toml').exists():
            self.package_manager = 'cargo'
        else:
            self.package_manager = 'unknown'

        if self.verbose:
            print(f"Detected package manager: {self.package_manager}")

    def _parse_dependencies(self):
        """Parse dependencies based on detected package manager."""
        parsers = {
            'npm': self._parse_npm,
            'pip': self._parse_pip,
            'poetry': self._parse_poetry,
            'go': self._parse_go,
            'cargo': self._parse_cargo,
        }

        parser = parsers.get(self.package_manager)
        if parser:
            parser()

    def _parse_npm(self):
        """Parse package.json for npm dependencies."""
        pkg_path = self.project_path / 'package.json'
        try:
            data = json.loads(pkg_path.read_text())

            # Direct dependencies
            for name, version in data.get('dependencies', {}).items():
                self.direct_deps[name] = self._clean_version(version)

            # Dev dependencies
            for name, version in data.get('devDependencies', {}).items():
                self.dev_deps[name] = self._clean_version(version)

            if self.verbose:
                print(f"Found {len(self.direct_deps)} direct deps, "
                      f"{len(self.dev_deps)} dev deps")

        except Exception as e:
            self.issues.append({
                'type': 'parse_error',
                'severity': 'error',
                'message': f"Failed to parse package.json: {e}"
            })

    def _parse_pip(self):
        """Parse requirements.txt for Python dependencies."""
        req_path = self.project_path / 'requirements.txt'
        try:
            content = req_path.read_text()
            for line in content.strip().split('\n'):
                line = line.strip()
                if not line or line.startswith('#') or line.startswith('-'):
                    continue

                # Parse name and version
                match = re.match(r'^([a-zA-Z0-9_-]+)(?:[=<>!~]+(.+))?', line)
                if match:
                    name = match.group(1)
                    version = match.group(2) or 'any'
                    self.direct_deps[name] = version

            if self.verbose:
                print(f"Found {len(self.direct_deps)} dependencies")

        except Exception as e:
            self.issues.append({
                'type': 'parse_error',
                'severity': 'error',
                'message': f"Failed to parse requirements.txt: {e}"
            })

    def _parse_poetry(self):
        """Parse pyproject.toml for Poetry dependencies."""
        toml_path = self.project_path / 'pyproject.toml'
        try:
            content = toml_path.read_text()

            # Simple TOML parsing for dependencies section
            in_deps = False
            in_dev_deps = False

            for line in content.split('\n'):
                line = line.strip()

                if line == '[tool.poetry.dependencies]':
                    in_deps = True
                    in_dev_deps = False
                    continue
                elif line == '[tool.poetry.dev-dependencies]' or \
                     line == '[tool.poetry.group.dev.dependencies]':
                    in_deps = False
                    in_dev_deps = True
                    continue
                elif line.startswith('['):
                    in_deps = False
                    in_dev_deps = False
                    continue

                if (in_deps or in_dev_deps) and '=' in line:
                    match = re.match(r'^([a-zA-Z0-9_-]+)\s*=\s*["\']?([^"\']+)', line)
                    if match:
                        name = match.group(1)
                        version = match.group(2)
                        if name != 'python':
                            if in_deps:
                                self.direct_deps[name] = version
                            else:
                                self.dev_deps[name] = version

            if self.verbose:
                print(f"Found {len(self.direct_deps)} direct deps, "
                      f"{len(self.dev_deps)} dev deps")

        except Exception as e:
            self.issues.append({
                'type': 'parse_error',
                'severity': 'error',
                'message': f"Failed to parse pyproject.toml: {e}"
            })

    def _parse_go(self):
        """Parse go.mod for Go dependencies."""
        mod_path = self.project_path / 'go.mod'
        try:
            content = mod_path.read_text()

            # Find require block
            in_require = False
            for line in content.split('\n'):
                line = line.strip()

                if line.startswith('require ('):
                    in_require = True
                    continue
                elif line == ')' and in_require:
                    in_require = False
                    continue
                elif line.startswith('require ') and '(' not in line:
                    # Single-line require
                    match = re.match(r'require\s+([^\s]+)\s+([^\s]+)', line)
                    if match:
                        self.direct_deps[match.group(1)] = match.group(2)
                    continue

                if in_require:
                    match = re.match(r'([^\s]+)\s+([^\s]+)', line)
                    if match:
                        self.direct_deps[match.group(1)] = match.group(2)

            if self.verbose:
                print(f"Found {len(self.direct_deps)} dependencies")

        except Exception as e:
            self.issues.append({
                'type': 'parse_error',
                'severity': 'error',
                'message': f"Failed to parse go.mod: {e}"
            })

    def _parse_cargo(self):
        """Parse Cargo.toml for Rust dependencies."""
        cargo_path = self.project_path / 'Cargo.toml'
        try:
            content = cargo_path.read_text()

            in_deps = False
            in_dev_deps = False

            for line in content.split('\n'):
                line = line.strip()

                if line == '[dependencies]':
                    in_deps = True
                    in_dev_deps = False
                    continue
                elif line == '[dev-dependencies]':
                    in_deps = False
                    in_dev_deps = True
                    continue
                elif line.startswith('['):
                    in_deps = False
                    in_dev_deps = False
                    continue

                if (in_deps or in_dev_deps) and '=' in line:
                    match = re.match(r'^([a-zA-Z0-9_-]+)\s*=\s*["\']?([^"\']+)', line)
                    if match:
                        name = match.group(1)
                        version = match.group(2)
                        if in_deps:
                            self.direct_deps[name] = version
                        else:
                            self.dev_deps[name] = version

            if self.verbose:
                print(f"Found {len(self.direct_deps)} direct deps, "
                      f"{len(self.dev_deps)} dev deps")

        except Exception as e:
            self.issues.append({
                'type': 'parse_error',
                'severity': 'error',
                'message': f"Failed to parse Cargo.toml: {e}"
            })

    def _clean_version(self, version: str) -> str:
        """Clean version string."""
        return version.lstrip('^~>=<!')

    def _scan_internal_modules(self):
        """Scan source files; module = top-level directory (files at the root are module 'root')."""
        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage', 'target'}
        extensions = {'.py', '.js', '.ts', '.jsx', '.tsx', '.go', '.rs'}
        for dp, dns, fns in os.walk(self.project_path):
            dns[:] = sorted(d for d in dns if d not in ignore_dirs)
            for fn in sorted(fns):
                file_path = Path(dp) / fn
                if file_path.suffix not in extensions:
                    continue
                rel = file_path.relative_to(self.project_path)
                module = rel.parts[0] if len(rel.parts) > 1 else 'root'
                self.files_read += 1
                if file_path.suffix == '.py':
                    self._check_py_syntax(file_path, str(rel))
                self.internal_modules[module]  # register even when it imports nothing
                for imp, lineno, text in self._extract_imports(file_path):
                    self.internal_modules[module].add(imp)
                    self.import_sites.setdefault((module, imp), (str(rel), lineno, text))
        if self.verbose:
            print(f"Scanned {self.files_read} files in {len(self.internal_modules)} modules")

    def _check_py_syntax(self, file_path: Path, rel: str):
        """Flag Python files that do not parse: they cannot be analysed, so the result must not read as clean."""
        try:
            ast.parse(file_path.read_text(encoding='utf-8', errors='ignore'))
        except (SyntaxError, ValueError) as e:
            line = getattr(e, 'lineno', None) or 1
            self.issues.append({
                'type': 'syntax_error', 'severity': 'error',
                'message': f"{rel}:{line}: Python syntax error, file not analysed ({getattr(e, 'msg', e)})",
                'evidence': f"{rel}:{line}",
                'fix': f"Fix the syntax at {rel}:{line} (check with `python3 -m py_compile {rel}`), then rerun.",
            })

    def _extract_imports(self, file_path: Path):
        """Return (first path segment, line number, line text) for every import."""
        found = []
        try:
            lines = file_path.read_text(encoding='utf-8', errors='ignore').split('\n')
        except OSError:
            return found
        for no, line in enumerate(lines, 1):
            m = re.match(r'\s*(?:from|import)\s+([\w.]+)', line)
            if m:
                found.append((m.group(1).split('.')[0], no, line.strip()))
            for m in re.finditer(r'(?:import|require)\s*\(?\s*[\'"]([^\'"\s]+)[\'"]', line):
                imp = m.group(1)
                segs = [s for s in re.split(r'[/\\]', imp) if s and s not in ('.', '..') and not s.startswith('@')]
                if segs:
                    # every path segment may name an internal module (../services/x, @/services/x, src/services/x)
                    for seg in segs:
                        found.append((seg.split('.')[0], no, line.strip()))
        return found

    def _edges(self) -> Dict[str, Set[str]]:
        """Module -> other internal modules it imports (exact name match, no substrings)."""
        modules = set(self.internal_modules)
        graph: Dict[str, Set[str]] = defaultdict(set)
        for module, imports in self.internal_modules.items():
            for imp in imports:
                if imp in modules and imp != module:
                    graph[module].add(imp)
        return graph

    def _detect_circular_dependencies(self):
        """Detect circular dependencies between internal modules (DFS over exact-name edges)."""
        graph = self._edges()
        visited: Set[str] = set()
        rec_stack: Set[str] = set()
        cycles: List[List[str]] = []

        def find_cycles(node: str, path: List[str]):
            visited.add(node)
            rec_stack.add(node)
            path.append(node)
            for neighbor in sorted(graph.get(node, [])):
                if neighbor not in visited:
                    find_cycles(neighbor, path)
                elif neighbor in rec_stack:
                    cycle = path[path.index(neighbor):] + [neighbor]
                    if cycle not in cycles:
                        cycles.append(cycle)
            path.pop()
            rec_stack.remove(node)

        for module in sorted(self.internal_modules):
            if module not in visited:
                find_cycles(module, [])

        self.circular_deps = cycles
        for cycle in cycles:
            a, b = cycle[-2], cycle[-1]
            site = self.import_sites.get((a, b))
            where = f"{site[0]}:{site[1]}  `{site[2]}`" if site else "(import site not found)"
            self.issues.append({
                'type': 'circular_dependency',
                'severity': 'warning',
                'message': f"Circular dependency: {' -> '.join(cycle)}",
                'evidence': where,
                'fix': (f"Break the cycle at the closing edge {a} -> {b} ({where}): move what {a} needs from {b} "
                        f"into a module both can import, or have {a} receive it as a parameter/interface "
                        f"so {a} no longer imports {b}."),
            })

    def _calculate_coupling_score(self):
        """Coupling score 0-100 (lower is better). INTERNAL HEURISTIC, not an industry benchmark:
        share of possible module-to-module edges that exist, plus 10 per cycle. Needs 3+ modules."""
        modules = len(self.internal_modules)
        if modules < 3:
            self.coupling_score = None
            return
        edges = sum(len(v) for v in self._edges().values())
        base = int(edges / (modules * (modules - 1)) * 100)
        self.coupling_score = min(100, base + len(self.circular_deps) * 10)
        if self.coupling_score > 70:
            self.issues.append({
                'type': 'high_coupling',
                'severity': 'warning',
                'message': f"Coupling score {self.coupling_score}/100 exceeds 70 (heuristic threshold)",
                'fix': "List the modules with the most inbound and outbound edges (see internal_modules in --format json) "
                       "and put an interface between the two busiest ones.",
            })

    def _generate_recommendations(self):
        """Advisory notes (severity info; they do not fail the run)."""
        if len(self.direct_deps) > 50:
            self.issues.append({
                'type': 'many_dependencies', 'severity': 'info',
                'message': f"{len(self.direct_deps)} direct dependencies (heuristic threshold: 50)",
                'fix': "Run your ecosystem's unused-dependency check (depcheck, deptry, cargo-udeps) and remove what it reports.",
            })
        notes = {
            'moment': ("moment is in maintenance mode (its own project page says so)", "replace with date-fns or the Temporal API"),
            'request': ("request was deprecated in 2020 (npm deprecation notice)", "replace with the built-in fetch or axios"),
        }
        for pkg, (why, fix) in notes.items():
            if pkg in self.direct_deps:
                self.issues.append({'type': 'dependency_note', 'severity': 'info',
                                    'message': f"{pkg} {self.direct_deps[pkg]}: {why}", 'fix': fix})

    def _build_report(self) -> Dict:
        for i in self.issues:
            if i['type'] == 'parse_error' and 'fix' not in i:
                i['fix'] = 'Repair the manifest syntax (a validator such as `python3 -m json.tool package.json` shows the line), then rerun.'
        findings = [i for i in self.issues if i['severity'] in ('warning', 'error')]
        return {
            'project_path': str(self.project_path),
            'package_manager': self.package_manager,
            'verdict': f"FIX {len(findings)} issue(s)" if findings else "PASS",
            'summary': {
                'source_files_read': self.files_read,
                'direct_dependencies': len(self.direct_deps),
                'dev_dependencies': len(self.dev_deps),
                'internal_modules': len(self.internal_modules),
                'coupling_score': self.coupling_score,
                'coupling_note': ("heuristic: share of possible module-to-module edges plus 10 per cycle; "
                                  "not an industry benchmark" if self.coupling_score is not None
                                  else "not scored: needs at least 3 internal modules"),
                'circular_dependencies': len(self.circular_deps),
                'findings': len(findings),
            },
            'dependencies': {'direct': self.direct_deps, 'dev': self.dev_deps},
            'internal_modules': {k: sorted(v) for k, v in sorted(self.internal_modules.items())},
            'circular_dependencies': self.circular_deps,
            'issues': self.issues,
            'findings': findings,
        }


def print_human_report(report: Dict):
    s = report['summary']
    print(f"Project: {report['project_path']}")
    print(f"Read: {s['source_files_read']} source files in {s['internal_modules']} modules; "
          f"package manager: {report['package_manager']} "
          f"({s['direct_dependencies']} direct, {s['dev_dependencies']} dev dependencies)")
    cs = s['coupling_score']
    print(f"Coupling: {cs}/100 (internal heuristic)" if cs is not None else f"Coupling: {s['coupling_note']}")
    if report['circular_dependencies']:
        print(f"\nCircular dependencies ({len(report['circular_dependencies'])}):")
        for c in report['circular_dependencies']:
            print(f"  {' -> '.join(c)}")
    for i in report['issues']:
        print(f"\n[{i['severity'].upper()}] {i['message']}")
        if i.get('evidence'):
            print(f"  Evidence: {i['evidence']}")
        if i.get('fix'):
            print(f"  Fix: {i['fix']}")
    deps = report['dependencies']['direct']
    if deps:
        print(f"\nDirect dependencies ({len(deps)}): " + ", ".join(f"{n} {v}" for n, v in list(deps.items())[:10])
              + (f", ... and {len(deps) - 10} more" if len(deps) > 10 else ""))
    print(f"\n{report['verdict']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description='Analyze project dependencies, module coupling and circular imports',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''Examples:
  dependency_analyzer.py ./my-project
  dependency_analyzer.py ./my-project --format json
  dependency_analyzer.py ./my-project --check circular

Supported manifests: package.json, requirements.txt, pyproject.toml (Poetry), go.mod, Cargo.toml.
Exit codes: 0 clean, 1 findings (cycle, coupling above 70, unparseable manifest), 2 unusable input.''')
    p.add_argument('project_path', nargs='?', help='Path to the project directory')
    p.add_argument('--input', dest='input_path', help='Path to the project directory (same as the positional)')
    p.add_argument('--format', '--output', '-o', dest='fmt', choices=['text', 'human', 'json'], default='text',
                   help='Output format: text (default) or json ("human" is a legacy alias for text)')
    p.add_argument('--json', action='store_true', help='Alias for --format json')
    p.add_argument('--check', choices=['all', 'circular', 'coupling'], default='all', help='What to check (default: all)')
    p.add_argument('--verbose', '-v', action='store_true', help='Print scan details')
    p.add_argument('--save', '-s', help='Also save the JSON report to this file')
    return p


def fail(msg: str):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    args = build_parser().parse_args()
    raw = args.input_path or args.project_path
    if not raw:
        fail('no project path given')
    project_path = Path(raw).resolve()
    if not project_path.exists():
        fail(f"project path does not exist: {raw}")
    if not project_path.is_dir():
        fail(f"project path is not a directory: {raw}")

    report = DependencyAnalyzer(project_path, verbose=args.verbose).analyze()
    s = report['summary']
    if s['source_files_read'] == 0 and report['package_manager'] == 'unknown':
        fail(f"nothing to analyze in {raw}: no source files (.py .js .ts .jsx .tsx .go .rs) and no manifest "
             "(package.json, requirements.txt, pyproject.toml, go.mod, Cargo.toml)")
    as_json = args.json or args.fmt == 'json'

    if args.save:
        try:
            Path(args.save).write_text(json.dumps(report, indent=2), encoding='utf-8')
        except OSError as e:
            fail(f"cannot write {args.save}: {e}")

    if args.check == 'circular':
        cycles = report['circular_dependencies']
        fixes = [i for i in report['issues'] if i['type'] == 'circular_dependency']
        if as_json:
            print(json.dumps({"check": "circular", "passed": not cycles, "cycles": cycles, "issues": fixes}, indent=2))
        elif cycles:
            for i in fixes:
                print(f"{i['message']}\n  Evidence: {i['evidence']}\n  Fix: {i['fix']}")
            print(f"\nFIX {len(cycles)} circular dependenc{'y' if len(cycles) == 1 else 'ies'}")
        else:
            print(f"PASS: no circular dependencies among {s['internal_modules']} modules ({s['source_files_read']} files read)")
        sys.exit(1 if cycles else 0)
    if args.check == 'coupling':
        score = s['coupling_score']
        failed = score is not None and score > 70
        if as_json:
            print(json.dumps({"check": "coupling", "passed": not failed, "coupling_score": score,
                              "note": s['coupling_note']}, indent=2))
        elif score is None:
            print(f"PASS (not scored): {s['coupling_note']}")
        else:
            print(f"Coupling score: {score}/100 (internal heuristic)")
            print("FIX: coupling above 70" if failed else "PASS: coupling at or below 70")
        sys.exit(1 if failed else 0)

    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print_human_report(report)
    sys.exit(1 if report['findings'] else 0)


if __name__ == "__main__":
    main()
