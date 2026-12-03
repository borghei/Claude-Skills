#!/usr/bin/env python3
"""
Architecture Diagram Generator

Draws a component, layer or deployment diagram of a project directory in
Mermaid, PlantUML or ASCII. Everything drawn is read from the project: top-level
code directories, the imports between them, package manifests and deployment
files. Nothing is invented; a deployment diagram only shows what the files prove.

Exit codes: 0 diagram produced, 2 unusable input (missing path, not a directory,
no code directories found).
"""

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Set, Tuple

IGNORE_DIRS = {'.git', 'node_modules', '__pycache__', '.venv', 'venv', 'dist', 'build',
               '.next', '.nuxt', 'coverage', '.pytest_cache', 'target', '.idea', '.tox'}
CODE_EXT = {'.py', '.js', '.ts', '.jsx', '.tsx', '.go', '.rs', '.java', '.vue'}

# Directory-name heuristics (substring match, plural-insensitive).
LAYER_PATTERNS = {
    'presentation': ['controller', 'handler', 'view', 'page', 'component', 'ui'],
    'api': ['api', 'route', 'endpoint', 'rest', 'graphql'],
    'business': ['service', 'usecase', 'domain', 'logic', 'core'],
    'data': ['repository', 'dao', 'model', 'entity', 'schema', 'migration'],
    'infrastructure': ['config', 'util', 'helper', 'middleware', 'plugin'],
}
LAYER_ORDER = ['presentation', 'api', 'business', 'data', 'infrastructure', 'other']

# Dependency names that prove a data store (matched against manifest dependencies).
DATASTORE_HINTS = {
    'PostgreSQL': ['psycopg2', 'psycopg', 'asyncpg', 'pg', 'postgres', 'postgresql'],
    'MySQL': ['mysqlclient', 'pymysql', 'mysql', 'mysql2', 'mariadb'],
    'MongoDB': ['pymongo', 'motor', 'mongoose', 'mongodb'],
    'Redis': ['redis', 'ioredis', 'aioredis'],
    'SQLite': ['sqlite3', 'better-sqlite3'],
    'Kafka': ['kafka-python', 'kafkajs', 'confluent-kafka'],
    'RabbitMQ': ['pika', 'amqplib', 'celery'],
}
FRONTEND_DEPS = {'react', 'vue', 'angular', '@angular/core', 'svelte', 'next', 'nuxt'}


def name_matches(name: str, pattern: str) -> bool:
    name = name.lower()
    if pattern in name:
        return True
    return pattern.endswith('y') and (pattern[:-1] + 'ies') in name


def import_segments(imp: str) -> Set[str]:
    return {s.lower() for s in re.split(r'[./\\\\@~:\s]+', imp) if s}


class ProjectScanner:
    def __init__(self, project_path: Path):
        self.root = project_path
        self.components: Dict[str, Dict] = {}
        self.relationships: List[Tuple[str, str, str]] = []
        self.layers: Dict[str, List[str]] = defaultdict(list)
        self.technologies: Set[str] = set()
        self.external_deps: Set[str] = set()
        self.root_files: List[str] = []
        self.manifests: List[str] = []
        self.deploy_files: List[str] = []

    def scan(self) -> Dict:
        self._scan_components()
        self._scan_manifests_and_deploy()
        self._detect_relationships()
        self._classify_layers()
        return {
            'components': self.components,
            'relationships': self.relationships,
            'layers': dict(self.layers),
            'technologies': sorted(self.technologies),
            'external_deps': sorted(self.external_deps),
            'manifests': sorted(self.manifests),
            'deployment_files': sorted(self.deploy_files),
            'root_code_files': sorted(self.root_files),
        }

    def _scan_components(self):
        for item in sorted(self.root.iterdir()):
            if item.is_file() and item.suffix in CODE_EXT:
                self.root_files.append(item.name)
            if not item.is_dir() or item.name in IGNORE_DIRS or item.name.startswith('.'):
                continue
            code_files = []
            for dp, dns, fns in os.walk(item):
                dns[:] = [d for d in dns if d not in IGNORE_DIRS]
                code_files += [Path(dp) / f for f in fns if Path(f).suffix in CODE_EXT]
            if not code_files:
                continue
            imports: Set[str] = set()
            for f in code_files:
                imports |= self._extract_imports(f)
            self.components[item.name] = {
                'path': item.name,
                'files': len(code_files),
                'imports': sorted(imports),
                'type': self._guess_type(item.name),
            }

    @staticmethod
    def _extract_imports(file_path: Path) -> Set[str]:
        imports: Set[str] = set()
        try:
            content = file_path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            return imports
        imports.update(re.findall(r'^\s*(?:from|import)\s+([\w.]+)', content, re.MULTILINE))
        imports.update(re.findall(r'(?:import|require)\s*\(?\s*[\'"]([^\'"\s]+)[\'"]', content))
        imports.update(re.findall(r'^\s*"([^"\s]+/[^"\s]+)"\s*$', content, re.MULTILINE) if file_path.suffix == '.go' else [])
        return imports

    @staticmethod
    def _guess_type(name: str) -> str:
        for layer, patterns in LAYER_PATTERNS.items():
            if any(name_matches(name, p) for p in patterns):
                return layer
        return 'unknown'

    def _scan_manifests_and_deploy(self):
        names: Dict[str, str] = {}
        for dp, dns, fns in os.walk(self.root):
            dns[:] = [d for d in dns if d not in IGNORE_DIRS and not d.startswith('.')]
            depth = len(Path(dp).relative_to(self.root).parts)
            if depth > 2:
                continue
            for f in fns:
                names.setdefault(f, str(Path(dp, f).relative_to(self.root)))
        lower = {n.lower(): p for n, p in names.items()}

        def has(*files):
            return any(f.lower() in lower for f in files)

        if has('Dockerfile') or any(n.startswith('dockerfile') for n in lower):
            self.technologies.add('docker')
        if has('docker-compose.yml', 'docker-compose.yaml', 'compose.yml', 'compose.yaml'):
            self.technologies.add('docker-compose')
        if any(p.lower().startswith(('k8s/', 'kubernetes/', 'manifests/')) or n in ('kustomization.yaml',)
               for n, p in lower.items()) or has('Chart.yaml'):
            self.technologies.add('kubernetes')
        for n in lower:
            if n.startswith('dockerfile') or n.startswith('docker-compose') or n in (
                    'compose.yml', 'compose.yaml', 'chart.yaml', 'kustomization.yaml'):
                self.deploy_files.append(lower[n])
        for tech, files in (('node', ['package.json']), ('python', ['requirements.txt', 'pyproject.toml', 'setup.py']),
                            ('go', ['go.mod']), ('rust', ['Cargo.toml']), ('java', ['pom.xml', 'build.gradle'])):
            if has(*files):
                self.technologies.add(tech)
        for m in ['package.json', 'requirements.txt', 'pyproject.toml', 'go.mod', 'Cargo.toml']:
            if m.lower() in lower:
                self.manifests.append(lower[m.lower()])
        self._parse_package_json()
        self._parse_requirements()
        self._parse_go_mod()
        if self.external_deps & FRONTEND_DEPS:
            self.technologies.add('frontend')

    def _parse_package_json(self):
        p = self.root / 'package.json'
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding='utf-8', errors='ignore'))
                self.external_deps.update((data.get('dependencies') or {}).keys())
            except (ValueError, AttributeError):
                pass

    def _parse_requirements(self):
        p = self.root / 'requirements.txt'
        if p.is_file():
            content = p.read_text(encoding='utf-8', errors='ignore')
            self.external_deps.update(re.findall(r'^([A-Za-z0-9_.\-]+)', content, re.MULTILINE))

    def _parse_go_mod(self):
        p = self.root / 'go.mod'
        if p.is_file():
            content = p.read_text(encoding='utf-8', errors='ignore')
            self.external_deps.update(d.split('/')[-1] for d in re.findall(r'^\s+([^\s]+)\s+v', content, re.MULTILINE))

    def _detect_relationships(self):
        names = {n.lower(): n for n in self.components}
        seen = set()
        for comp, info in self.components.items():
            for imp in info['imports']:
                for seg in import_segments(imp):
                    other = names.get(seg)
                    if other and other != comp and (comp, other) not in seen:
                        seen.add((comp, other))
                        self.relationships.append((comp, other, 'uses'))

    def _classify_layers(self):
        for name, info in sorted(self.components.items()):
            self.layers[info['type'] if info['type'] != 'unknown' else 'other'].append(name)


def datastores(scan: Dict) -> List[str]:
    deps = {d.lower() for d in scan['external_deps']}
    return [store for store, hints in DATASTORE_HINTS.items() if deps & set(hints)]


def deployment_model(scan: Dict) -> Dict:
    """Nodes and edges proven by files. Returns {'nodes': [(id, label, kind)], 'edges': [(a, b)]}."""
    tech = set(scan['technologies'])
    nodes, edges = [], []
    runtime = [t for t in ('python', 'node', 'go', 'rust', 'java') if t in tech]
    app_label = 'Application (' + ', '.join(runtime) + ')' if runtime else 'Application'
    nodes.append(('app', app_label, 'app'))
    host = None
    if 'kubernetes' in tech:
        host = ('host', 'Kubernetes manifests', 'host')
    elif 'docker-compose' in tech:
        host = ('host', 'Docker Compose', 'host')
    elif 'docker' in tech:
        host = ('host', 'Docker image', 'host')
    if host:
        nodes.append(host)
        edges.append(('host', 'app'))
    if 'frontend' in tech:
        nodes.insert(0, ('client', 'Browser client', 'client'))
        edges.append(('client', 'app'))
    for i, store in enumerate(datastores(scan)):
        nodes.append((f'store{i}', store, 'store'))
        edges.append(('app', f'store{i}'))
    return {'nodes': nodes, 'edges': edges}


def sid(name: str) -> str:
    return re.sub(r'[^a-zA-Z0-9]', '_', name)


class Renderer:
    def __init__(self, scan: Dict):
        self.s = scan

    def generate(self, kind: str) -> str:
        return getattr(self, f'_{kind}')()


class MermaidGenerator(Renderer):
    def _component(self) -> str:
        out = ['graph TD']
        for n, info in sorted(self.s['components'].items()):
            out.append(f'    {sid(n)}["{n}<br/>{info["files"]} files"]')
        for a, b, _ in self.s['relationships']:
            out.append(f'    {sid(a)} --> {sid(b)}')
        if self.s['external_deps']:
            out += ['', '    subgraph External']
            for d in self.s['external_deps']:
                out.append(f'        ext_{sid(d)}(("{d}"))')
            out.append('    end')
        return '\n'.join(out)

    def _layer(self) -> str:
        out = ['graph TB']
        for layer in LAYER_ORDER:
            comps = self.s['layers'].get(layer, [])
            if comps:
                out.append(f'    subgraph {layer.title()}["{layer.title()} layer"]')
                out += [f'        {sid(c)}["{c}"]' for c in comps]
                out += ['    end', '']
        for a, b, _ in self.s['relationships']:
            out.append(f'    {sid(a)} --> {sid(b)}')
        return '\n'.join(out)

    def _deployment(self) -> str:
        m = deployment_model(self.s)
        out = ['graph LR']
        for i, label, kind in m['nodes']:
            out.append(f'    {i}[("{label}")]' if kind == 'store' else f'    {i}["{label}"]')
        out += [f'    {a} --> {b}' for a, b in m['edges']]
        return '\n'.join(out)


class PlantUMLGenerator(Renderer):
    def _component(self) -> str:
        out = ['@startuml']
        for n, info in sorted(self.s['components'].items()):
            out.append(f'component "{n} ({info["files"]} files)" as {sid(n)}')
        for a, b, _ in self.s['relationships']:
            out.append(f'{sid(a)} --> {sid(b)}')
        for d in self.s['external_deps']:
            out.append(f'cloud "{d}" as ext_{sid(d)}')
        out.append('@enduml')
        return '\n'.join(out)

    def _layer(self) -> str:
        out = ['@startuml']
        for layer in LAYER_ORDER:
            comps = self.s['layers'].get(layer, [])
            if comps:
                out.append(f'package "{layer.title()} layer" {{')
                out += [f'  component "{c}" as {sid(c)}' for c in comps]
                out.append('}')
        for a, b, _ in self.s['relationships']:
            out.append(f'{sid(a)} --> {sid(b)}')
        out.append('@enduml')
        return '\n'.join(out)

    def _deployment(self) -> str:
        m = deployment_model(self.s)
        out = ['@startuml']
        for i, label, kind in m['nodes']:
            out.append(f'database "{label}" as {i}' if kind == 'store' else f'node "{label}" as {i}')
        out += [f'{a} --> {b}' for a, b in m['edges']]
        out.append('@enduml')
        return '\n'.join(out)


class ASCIIGenerator(Renderer):
    def _component(self) -> str:
        out = ['COMPONENT DIAGRAM', '-' * 40]
        rel = defaultdict(list)
        for a, b, _ in self.s['relationships']:
            rel[a].append(b)
        for n, info in sorted(self.s['components'].items()):
            out.append(f'[{n}] ({info["files"]} files, {info["type"]})')
            for b in rel.get(n, []):
                out.append(f'    +--> [{b}]')
        if self.s['external_deps']:
            out += ['', 'External dependencies: ' + ', '.join(self.s['external_deps'])]
        return '\n'.join(out)

    def _layer(self) -> str:
        out = ['LAYER DIAGRAM', '-' * 40]
        for layer in LAYER_ORDER:
            comps = self.s['layers'].get(layer, [])
            if comps:
                out.append(f'{layer.upper():16} ' + '  '.join(f'[{c}]' for c in comps))
        out.append('')
        for a, b, _ in self.s['relationships']:
            out.append(f'  {a} --> {b}')
        return '\n'.join(out)

    def _deployment(self) -> str:
        m = deployment_model(self.s)
        label = {i: l for i, l, _ in m['nodes']}
        out = ['DEPLOYMENT DIAGRAM (only what the files prove)', '-' * 40]
        out += [f'[{label[a]}] --> [{label[b]}]' for a, b in m['edges']]
        if not m['edges']:
            out.append(f'[{m["nodes"][0][1]}]  (no Dockerfile, compose/k8s files, data-store or frontend dependency found)')
        return '\n'.join(out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description='Draw an architecture diagram from a project directory (read from its folders, imports and manifests)',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''Examples:
  architecture_diagram_generator.py ./my-project --format mermaid
  architecture_diagram_generator.py ./my-project --format plantuml --type layer
  architecture_diagram_generator.py ./my-project --format json
  architecture_diagram_generator.py ./my-project --format ascii -o architecture.txt

Formats: mermaid (default), plantuml, ascii (alias: text), json (scan results plus all three diagrams).
Types:   component (default), layer, deployment.
Exit codes: 0 diagram produced, 2 unusable input.''')
    p.add_argument('project_path', nargs='?', help='Path to the project directory')
    p.add_argument('--input', dest='input_path', help='Path to the project directory (same as the positional)')
    p.add_argument('--format', '-f', choices=['mermaid', 'plantuml', 'ascii', 'text', 'json'], default='mermaid')
    p.add_argument('--type', '-t', choices=['component', 'layer', 'deployment'], default='component')
    p.add_argument('--output', '-o', help='Write the result to this file instead of stdout')
    p.add_argument('--verbose', '-v', action='store_true', help='Print scan details to stderr')
    p.add_argument('--json', action='store_true', help='Alias for --format json')
    return p


def fail(msg: str):
    print(f'BLOCKED: {msg}', file=sys.stderr)
    sys.exit(2)


def main():
    args = build_parser().parse_args()
    raw = args.input_path or args.project_path
    if not raw:
        fail('no project path given')
    root = Path(raw).resolve()
    if not root.exists():
        fail(f'project path does not exist: {raw}')
    if not root.is_dir():
        fail(f'project path is not a directory: {raw}')

    scan = ProjectScanner(root).scan()
    if not scan['components']:
        extra = (f' (only top-level files: {", ".join(scan["root_code_files"][:5])})'
                 if scan['root_code_files'] else '')
        fail(f'no code directories found under {raw}; a diagram needs at least one folder with source files{extra}')

    fmt = 'json' if args.json else args.format
    if fmt == 'json':
        gens = {'mermaid': MermaidGenerator, 'plantuml': PlantUMLGenerator, 'ascii': ASCIIGenerator}
        scan = dict(scan)
        scan['verdict'] = 'OK'
        scan['diagram_type'] = args.type
        scan['diagrams'] = {k: g(scan).generate(args.type) for k, g in gens.items()}
        result = json.dumps(scan, indent=2)
    else:
        gen = {'mermaid': MermaidGenerator, 'plantuml': PlantUMLGenerator,
               'ascii': ASCIIGenerator, 'text': ASCIIGenerator}[fmt]
        result = gen(scan).generate(args.type)

    note = (f'OK: {len(scan["components"])} components, {len(scan["relationships"])} relationships, '
            f'{len(scan["external_deps"])} external dependencies read from {root.name}/')
    if args.output:
        try:
            Path(args.output).write_text(result + '\n', encoding='utf-8')
        except OSError as e:
            fail(f'cannot write {args.output}: {e}')
        print(f'{note}; written to {args.output}')
    else:
        print(result)
        print(note, file=sys.stderr)
    if args.verbose:
        print(f'technologies: {", ".join(scan["technologies"]) or "none detected"}', file=sys.stderr)


if __name__ == '__main__':
    main()
