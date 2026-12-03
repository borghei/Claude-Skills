#!/usr/bin/env python3
"""
Project Architect

Analyzes project structure and detects:
- Architectural patterns (MVC, layered, hexagonal, microservices)
- Code organization issues (god classes, mixed concerns)
- Layer violations
- Missing architectural components

Provides architecture assessment and improvement recommendations.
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


class PatternDetector:
    """Detects architectural patterns in a project."""

    # Pattern signatures
    PATTERNS = {
        'layered': {
            'indicators': ['controller', 'service', 'repository', 'dao', 'model', 'entity'],
            'structure': ['controllers', 'services', 'repositories', 'models'],
            'weight': 0,
        },
        'mvc': {
            'indicators': ['model', 'view', 'controller'],
            'structure': ['models', 'views', 'controllers'],
            'weight': 0,
        },
        'hexagonal': {
            'indicators': ['port', 'adapter', 'domain', 'infrastructure', 'application'],
            'structure': ['ports', 'adapters', 'domain', 'infrastructure'],
            'weight': 0,
        },
        'clean': {
            'indicators': ['entity', 'usecase', 'interface', 'framework', 'adapter'],
            'structure': ['entities', 'usecases', 'interfaces', 'frameworks'],
            'weight': 0,
        },
        'microservices': {
            'indicators': ['service', 'api', 'gateway', 'docker', 'kubernetes'],
            'structure': ['services', 'api-gateway', 'docker-compose'],
            'weight': 0,
        },
        'modular_monolith': {
            'indicators': ['module', 'feature', 'bounded'],
            'structure': ['modules', 'features'],
            'weight': 0,
        },
        'feature_based': {
            'indicators': ['feature', 'component', 'page'],
            'structure': ['features', 'components', 'pages'],
            'weight': 0,
        },
    }

    # Layer definitions for violation detection
    LAYER_HIERARCHY = {
        'presentation': ['controller', 'handler', 'view', 'page', 'component', 'ui', 'route'],
        'application': ['service', 'usecase', 'application', 'facade'],
        'domain': ['domain', 'entity', 'model', 'aggregate', 'valueobject'],
        'infrastructure': ['repository', 'dao', 'adapter', 'gateway', 'client', 'config'],
    }

    LAYER_ORDER = ['presentation', 'application', 'domain', 'infrastructure']

    def __init__(self, project_path: Path):
        self.project_path = project_path
        self.directories: Set[str] = set()
        self.files: Dict[str, List[str]] = defaultdict(list)  # dir -> files
        self.detected_pattern: Optional[str] = None
        self.confidence: float = 0
        self.layer_assignments: Dict[str, str] = {}  # dir -> layer

    def scan(self) -> Dict:
        """Scan project and detect patterns."""
        self._scan_structure()
        self._detect_pattern()
        self._assign_layers()

        return {
            'detected_pattern': self.detected_pattern,
            'confidence': self.confidence,
            'directories': list(self.directories),
            'layer_assignments': self.layer_assignments,
            'pattern_scores': {p: d['weight'] for p, d in self.PATTERNS.items()},
        }

    def _scan_structure(self):
        """Scan directory structure."""
        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage', '.pytest_cache'}

        for item in self.project_path.iterdir():
            if item.is_dir() and item.name not in ignore_dirs and not item.name.startswith('.'):
                self.directories.add(item.name.lower())

                # Scan files in directory
                try:
                    for f in item.rglob('*'):
                        if f.is_file():
                            self.files[item.name.lower()].append(f.name.lower())
                except PermissionError:
                    pass

    def _detect_pattern(self):
        """Detect the primary architectural pattern."""
        for pattern, config in self.PATTERNS.items():
            score = 0

            # Check directory structure
            for struct in config['structure']:
                if struct.lower() in self.directories:
                    score += 2

            # Check indicator presence in directory names
            for indicator in config['indicators']:
                for dir_name in self.directories:
                    if indicator in dir_name:
                        score += 1

            # Check file patterns
            all_files = [f for files in self.files.values() for f in files]
            for indicator in config['indicators']:
                matching_files = sum(1 for f in all_files if indicator in f)
                score += min(matching_files // 5, 3)  # Cap contribution

            config['weight'] = score

        # Find best match
        best_pattern = max(self.PATTERNS.items(), key=lambda x: x[1]['weight'])
        if best_pattern[1]['weight'] > 3:
            self.detected_pattern = best_pattern[0]
            max_possible = len(best_pattern[1]['structure']) * 2 + len(best_pattern[1]['indicators']) * 2
            self.confidence = min(100, int((best_pattern[1]['weight'] / max(max_possible, 1)) * 100))
        else:
            self.detected_pattern = 'unstructured'
            self.confidence = 0

    def _assign_layers(self):
        """Assign directories to architectural layers."""
        for dir_name in self.directories:
            for layer, indicators in self.LAYER_HIERARCHY.items():
                for indicator in indicators:
                    if indicator in dir_name or (indicator.endswith('y') and indicator[:-1] + 'ies' in dir_name):
                        self.layer_assignments[dir_name] = layer
                        break
                if dir_name in self.layer_assignments:
                    break

            if dir_name not in self.layer_assignments:
                self.layer_assignments[dir_name] = 'unknown'


class CodeAnalyzer:
    """Analyzes code for architectural issues."""

    # Thresholds
    MAX_FILE_LINES = 500
    MAX_CLASS_LINES = 300
    MAX_FUNCTION_LINES = 50
    MAX_IMPORTS_PER_FILE = 30

    def __init__(self, project_path: Path, verbose: bool = False):
        self.project_path = project_path
        self.verbose = verbose
        self.issues: List[Dict] = []
        self.metrics: Dict = {}

    def analyze(self) -> Dict:
        """Run code analysis."""
        self._analyze_file_sizes()
        self._check_syntax()
        self._analyze_imports()
        self._detect_god_classes()
        self._check_naming_conventions()

        return {
            'issues': self.issues,
            'metrics': self.metrics,
        }

    def _check_syntax(self):
        """Flag Python files that do not parse; they cannot be analysed, so the run must not read as clean."""
        ignore = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 'dist', 'build', '.next', 'coverage', 'target'}
        for dp, dns, fns in os.walk(self.project_path):
            dns[:] = sorted(d for d in dns if d not in ignore)
            for fn in sorted(fns):
                if not fn.endswith('.py'):
                    continue
                fp = Path(dp) / fn
                rel = str(fp.relative_to(self.project_path))
                try:
                    ast.parse(fp.read_text(encoding='utf-8', errors='ignore'))
                except (SyntaxError, ValueError) as e:
                    line = getattr(e, 'lineno', None) or 1
                    self.issues.append({
                        'type': 'syntax_error',
                        'severity': 'warning',
                        'file': rel,
                        'message': f"{rel}:{line}: Python syntax error, file not analysed ({getattr(e, 'msg', e)})",
                        'suggestion': f"Fix the syntax at {rel}:{line} (check with `python3 -m py_compile {rel}`), then rerun.",
                    })

    def _analyze_file_sizes(self):
        """Check for oversized files."""
        extensions = ['.py', '.js', '.ts', '.jsx', '.tsx', '.go', '.rs', '.java']
        large_files = []
        total_lines = 0
        file_count = 0

        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage'}

        for ext in extensions:
            for file_path in self.project_path.rglob(f'*{ext}'):
                if any(ignored in file_path.parts for ignored in ignore_dirs):
                    continue

                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    lines = len(content.split('\n'))
                    total_lines += lines
                    file_count += 1

                    if lines > self.MAX_FILE_LINES:
                        large_files.append({
                            'path': str(file_path.relative_to(self.project_path)),
                            'lines': lines,
                        })
                        self.issues.append({
                            'type': 'large_file',
                            'severity': 'warning',
                            'file': str(file_path.relative_to(self.project_path)),
                            'message': f"File has {lines} lines (threshold: {self.MAX_FILE_LINES})",
                            'suggestion': "Split the file along its top-level classes/functions: move each cohesive group into its own module and re-export from the old name.",
                        })
                except Exception:
                    pass

        self.metrics['total_lines'] = total_lines
        self.metrics['file_count'] = file_count
        self.metrics['avg_file_lines'] = total_lines // file_count if file_count > 0 else 0
        self.metrics['large_files'] = large_files

    def _analyze_imports(self):
        """Analyze import patterns."""
        extensions = ['.py', '.js', '.ts', '.jsx', '.tsx']
        high_import_files = []

        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage'}

        for ext in extensions:
            for file_path in self.project_path.rglob(f'*{ext}'):
                if any(ignored in file_path.parts for ignored in ignore_dirs):
                    continue

                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')

                    # Count imports
                    py_imports = len(re.findall(r'^(?:from|import)\s+', content, re.MULTILINE))
                    js_imports = len(re.findall(r'^import\s+', content, re.MULTILINE))
                    imports = py_imports + js_imports

                    if imports > self.MAX_IMPORTS_PER_FILE:
                        high_import_files.append({
                            'path': str(file_path.relative_to(self.project_path)),
                            'imports': imports,
                        })
                        self.issues.append({
                            'type': 'high_imports',
                            'severity': 'info',
                            'file': str(file_path.relative_to(self.project_path)),
                            'message': f"File has {imports} imports (threshold: {self.MAX_IMPORTS_PER_FILE})",
                            'suggestion': "Group the imports by purpose; each group that serves a different responsibility belongs in its own module.",
                        })
                except Exception:
                    pass

        self.metrics['high_import_files'] = high_import_files

    def _detect_god_classes(self):
        """Detect potential god classes (oversized classes)."""
        extensions = ['.py', '.js', '.ts', '.java']
        god_classes = []

        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage'}

        for ext in extensions:
            for file_path in self.project_path.rglob(f'*{ext}'):
                if any(ignored in file_path.parts for ignored in ignore_dirs):
                    continue

                try:
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    lines = content.split('\n')

                    # Simple class detection
                    class_pattern = r'^\s*(?:export\s+)?(?:abstract\s+)?class\s+(\w+)'
                    in_class = False
                    class_name = None
                    class_start = 0
                    brace_count = 0

                    for i, line in enumerate(lines):
                        match = re.match(class_pattern, line)
                        if match:
                            if in_class and class_name:
                                # End previous class
                                class_lines = i - class_start
                                if class_lines > self.MAX_CLASS_LINES:
                                    god_classes.append({
                                        'file': str(file_path.relative_to(self.project_path)),
                                        'class': class_name,
                                        'lines': class_lines,
                                    })
                                    self.issues.append({
                                        'type': 'god_class',
                                        'severity': 'warning',
                                        'file': str(file_path.relative_to(self.project_path)),
                                        'message': f"Class '{class_name}' has ~{class_lines} lines (threshold: {self.MAX_CLASS_LINES}, internal heuristic)",
                                        'suggestion': f"Split '{class_name}' by responsibility: list its public methods, group them by the data they touch, and move each group to its own class.",
                                    })
                            class_name = match.group(1)
                            class_start = i
                            in_class = True

                    # Check last class
                    if in_class and class_name:
                        class_lines = len(lines) - class_start
                        if class_lines > self.MAX_CLASS_LINES:
                            god_classes.append({
                                'file': str(file_path.relative_to(self.project_path)),
                                'class': class_name,
                                'lines': class_lines,
                            })
                            self.issues.append({
                                'type': 'god_class',
                                'severity': 'warning',
                                'file': str(file_path.relative_to(self.project_path)),
                                'message': f"Class '{class_name}' has ~{class_lines} lines (threshold: {self.MAX_CLASS_LINES})",
                                'suggestion': "Consider applying Single Responsibility Principle and splitting into smaller classes",
                            })

                except Exception:
                    pass

        self.metrics['god_classes'] = god_classes

    def _check_naming_conventions(self):
        """Check for naming convention issues."""
        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage'}

        naming_issues = []

        # Check directory naming
        for dir_path in self.project_path.rglob('*'):
            if not dir_path.is_dir():
                continue
            if any(ignored in dir_path.parts for ignored in ignore_dirs):
                continue

            dir_name = dir_path.name
            # Check for mixed case in directories (should be kebab-case or snake_case)
            if re.search(r'[A-Z]', dir_name) and '-' not in dir_name and '_' not in dir_name:
                rel_path = str(dir_path.relative_to(self.project_path))
                if len(rel_path.split('/')) <= 3:  # Only check top-level dirs
                    naming_issues.append({
                        'type': 'directory',
                        'path': rel_path,
                        'issue': 'PascalCase directory name',
                    })

        if naming_issues:
            self.issues.append({
                'type': 'naming_convention',
                'severity': 'info',
                'message': f"Found {len(naming_issues)} naming convention inconsistencies",
                'details': naming_issues[:5],  # Show first 5
                'suggestion': 'Rename the listed directories to snake_case or kebab-case (git mv Old new) and update imports.',
            })

        self.metrics['naming_issues'] = naming_issues


class LayerViolationDetector:
    """Detects architectural layer violations."""

    LAYER_ORDER = ['presentation', 'application', 'domain', 'infrastructure']

    # Valid dependency directions (key can depend on values)
    VALID_DEPENDENCIES = {
        'presentation': ['application', 'domain'],
        'application': ['domain', 'infrastructure'],
        'domain': [],  # Domain should not depend on other layers
        'infrastructure': ['domain'],
    }

    def __init__(self, project_path: Path, layer_assignments: Dict[str, str]):
        self.project_path = project_path
        self.layer_assignments = layer_assignments
        self.violations: List[Dict] = []

    def detect(self) -> List[Dict]:
        """Detect layer violations."""
        self._analyze_imports()
        return self.violations

    def _analyze_imports(self):
        """Analyze imports for layer violations."""
        extensions = ['.py', '.js', '.ts', '.jsx', '.tsx']
        ignore_dirs = {'.git', 'node_modules', '__pycache__', '.venv', 'venv',
                       'dist', 'build', '.next', 'coverage'}

        for ext in extensions:
            for file_path in self.project_path.rglob(f'*{ext}'):
                if any(ignored in file_path.parts for ignored in ignore_dirs):
                    continue

                try:
                    rel_path = file_path.relative_to(self.project_path)
                    if len(rel_path.parts) < 2:
                        continue

                    source_dir = rel_path.parts[0].lower()
                    source_layer = self.layer_assignments.get(source_dir)

                    if not source_layer or source_layer == 'unknown':
                        continue

                    # Extract imports
                    content = file_path.read_text(encoding='utf-8', errors='ignore')
                    imports = self._extract_imports(content)

                    # Check each import for layer violations
                    for imp in imports:
                        target_dir = self._get_import_directory(imp)
                        if not target_dir:
                            continue

                        target_layer = self.layer_assignments.get(target_dir.lower())
                        if not target_layer or target_layer == 'unknown':
                            continue

                        if self._is_violation(source_layer, target_layer):
                            self.violations.append({
                                'type': 'layer_violation',
                                'severity': 'warning',
                                'file': str(rel_path),
                                'source_layer': source_layer,
                                'target_layer': target_layer,
                                'import': imp,
                                'message': f"{source_layer} layer should not depend on {target_layer} layer",
                                'evidence': f"{rel_path}:{self._line_of(content, imp)}  `{self._text_of(content, imp)}`",
                                'suggestion': (f"Remove the import of `{imp}` from `{rel_path}`: the {source_layer} layer "
                                               f"must not reach up into the {target_layer} layer. Move what it uses "
                                               f"into the domain or application layer, or pass it in as a parameter "
                                               f"so {rel_path} depends on an interface it owns."),
                            })

                except Exception:
                    pass

    @staticmethod
    def _line_of(content: str, imp: str) -> int:
        for n, line in enumerate(content.split('\n'), 1):
            if imp in line and re.match(r'\s*(from|import|.*require)', line):
                return n
        return 0

    @staticmethod
    def _text_of(content: str, imp: str) -> str:
        for line in content.split('\n'):
            if imp in line and re.match(r'\s*(from|import|.*require)', line):
                return line.strip()
        return imp

    def _extract_imports(self, content: str) -> List[str]:
        """Extract import statements."""
        imports = []

        # Python imports
        imports.extend(re.findall(r'^(?:from|import)\s+([\w.]+)', content, re.MULTILINE))

        # JS/TS imports
        imports.extend(re.findall(r'(?:import|require)\s*\(?[\'"]([^\'"\s]+)[\'"]', content))

        return imports

    def _get_import_directory(self, imp: str) -> Optional[str]:
        """Get the directory from an import path."""
        # Handle relative imports
        if imp.startswith('.'):
            return None  # Skip relative imports

        parts = imp.replace('@/', '').replace('~/', '').split('/')
        if parts:
            return parts[0].split('.')[0]
        return None

    def _is_violation(self, source_layer: str, target_layer: str) -> bool:
        """Check if the dependency is a violation."""
        if source_layer == target_layer:
            return False

        valid_deps = self.VALID_DEPENDENCIES.get(source_layer, [])
        return target_layer not in valid_deps and target_layer != source_layer


class ProjectArchitect:
    """Main class that orchestrates architecture analysis."""

    def __init__(self, project_path: Path, verbose: bool = False):
        self.project_path = project_path
        self.verbose = verbose

    def analyze(self) -> Dict:
        """Run full architecture analysis."""
        if self.verbose:
            print(f"Analyzing project: {self.project_path}")

        # Pattern detection
        pattern_detector = PatternDetector(self.project_path)
        pattern_result = pattern_detector.scan()

        if self.verbose:
            print(f"Detected pattern: {pattern_result['detected_pattern']} "
                  f"(confidence: {pattern_result['confidence']}%)")

        # Code analysis
        code_analyzer = CodeAnalyzer(self.project_path, self.verbose)
        code_result = code_analyzer.analyze()

        if self.verbose:
            print(f"Found {len(code_result['issues'])} code issues")

        # Layer violation detection
        violation_detector = LayerViolationDetector(
            self.project_path,
            pattern_result['layer_assignments']
        )
        violations = violation_detector.detect()

        if self.verbose:
            print(f"Found {len(violations)} layer violations")

        # Generate recommendations
        recommendations = self._generate_recommendations(
            pattern_result, code_result, violations
        )

        return {
            'project_path': str(self.project_path),
            'architecture': {
                'detected_pattern': pattern_result['detected_pattern'],
                'confidence': pattern_result['confidence'],
                'layer_assignments': pattern_result['layer_assignments'],
                'pattern_scores': pattern_result['pattern_scores'],
            },
            'structure': {
                'directories': pattern_result['directories'],
            },
            'code_quality': {
                'metrics': code_result['metrics'],
                'issues': code_result['issues'],
            },
            'layer_violations': violations,
            'recommendations': recommendations,
            'summary': {
                'pattern': pattern_result['detected_pattern'],
                'confidence': pattern_result['confidence'],
                'total_issues': len(code_result['issues']) + len(violations),
                'code_issues': len(code_result['issues']),
                'layer_violations': len(violations),
            },
        }

    def _generate_recommendations(self, pattern_result: Dict, code_result: Dict,
                                   violations: List[Dict]) -> List[str]:
        """Notes about the structure itself (not counted as findings)."""
        notes = []
        pattern = pattern_result['detected_pattern']
        if pattern == 'unstructured':
            notes.append("No known pattern matched the folder names (heuristic). This is a note, not a defect: "
                         "if you want layers, name the folders after them (controllers/, services/, repositories/, models/).")
        assigned = set(pattern_result['layer_assignments'].values())
        if pattern in ('layered', 'clean', 'hexagonal'):
            missing = {'presentation', 'application', 'domain', 'infrastructure'} - assigned - {'unknown'}
            if missing:
                notes.append(f"Layer(s) with no matching folder name: {', '.join(sorted(missing))} "
                             "(folders are matched by name, so a differently named folder is not counted).")
        unknown = sorted(d for d, l in pattern_result['layer_assignments'].items() if l == 'unknown')
        if unknown:
            notes.append(f"Folders not assigned to a layer, so their imports were not checked: {', '.join(unknown)}.")
        return notes


def findings_of(report: Dict) -> List[Dict]:
    out = [dict(i, kind='code') for i in report['code_quality']['issues'] if i['severity'] == 'warning']
    out += [dict(v, kind='layer') for v in report['layer_violations']]
    return out


def print_human_report(report: Dict):
    arch = report['architecture']
    m = report['code_quality']['metrics']
    print(f"Project: {report['project_path']}")
    print(f"Read: {m.get('file_count', 0)} source files, {m.get('total_lines', 0)} lines")
    print(f"Pattern (name-based heuristic): {arch['detected_pattern'].replace('_', ' ')}, confidence {arch['confidence']}%")
    la = {d: l for d, l in sorted(arch['layer_assignments'].items())}
    if la:
        print("Layers: " + ", ".join(f"{d} -> {l}" for d, l in la.items()))
    for v in report['layer_violations']:
        print(f"\n[WARNING] Layer violation: {v['message']}")
        print(f"  Evidence: {v['evidence']}")
        print(f"  Fix: {v['suggestion']}")
    for i in report['code_quality']['issues']:
        print(f"\n[{i['severity'].upper()}] {i.get('file', '')} {i['message']}".replace('  ', ' ', 1))
        if i.get('details'):
            print("  Evidence: " + ", ".join(d['path'] for d in i['details']))
        if i.get('suggestion'):
            print(f"  Fix: {i['suggestion']}")
    for n in report['recommendations']:
        print(f"\nNote: {n}")
    print(f"\n{report['verdict']}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description='Detect the architecture pattern of a project and report layer violations and code-size smells',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''Examples:
  project_architect.py ./my-project
  project_architect.py ./my-project --format json
  project_architect.py ./my-project --check layers

Pattern and layers are read from folder names (heuristic), so a low confidence means "no clear pattern".
Exit codes: 0 clean, 1 findings (layer violation, oversized file or class), 2 unusable input.''')
    p.add_argument('project_path', nargs='?', help='Path to the project directory')
    p.add_argument('--input', dest='input_path', help='Path to the project directory (same as the positional)')
    p.add_argument('--format', '--output', '-o', dest='fmt', choices=['text', 'human', 'json'], default='text',
                   help='Output format: text (default) or json ("human" is a legacy alias for text)')
    p.add_argument('--json', action='store_true', help='Alias for --format json')
    p.add_argument('--check', choices=['all', 'pattern', 'layers', 'code'], default='all', help='What to check (default: all)')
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

    report = ProjectArchitect(project_path, verbose=args.verbose).analyze()
    if report['code_quality']['metrics'].get('file_count', 0) == 0:
        fail(f"no source files (.py .js .ts .jsx .tsx .go .rs .java) found under {raw}; nothing to assess")
    found = findings_of(report)
    report['findings'] = found
    report['verdict'] = f"FIX {len(found)} issue(s)" if found else "PASS"
    as_json = args.json or args.fmt == 'json'

    if args.save:
        try:
            Path(args.save).write_text(json.dumps(report, indent=2), encoding='utf-8')
        except OSError as e:
            fail(f"cannot write {args.save}: {e}")

    if args.check != 'all':
        arch = report['architecture']
        if args.check == 'pattern':
            sel, label = [], 'pattern'
        elif args.check == 'layers':
            sel, label = report['layer_violations'], 'layer violation'
        else:
            sel, label = [i for i in report['code_quality']['issues'] if i['severity'] == 'warning'], 'code issue'
        if as_json:
            print(json.dumps({"check": args.check, "passed": not sel, "pattern": arch['detected_pattern'],
                              "confidence": arch['confidence'], "findings": sel}, indent=2))
        else:
            if args.check == 'pattern':
                print(f"Pattern (name-based heuristic): {arch['detected_pattern']}, confidence {arch['confidence']}%")
            for f in sel:
                print(f"{f.get('file', '')}: {f['message']}\n  Fix: {f.get('suggestion', '')}")
            print(f"FIX {len(sel)} {label}(s)" if sel else f"PASS: no {label}s found" if args.check != 'pattern' else "PASS")
        sys.exit(1 if sel else 0)

    if as_json:
        print(json.dumps(report, indent=2))
    else:
        print_human_report(report)
    sys.exit(1 if found else 0)


if __name__ == "__main__":
    main()
