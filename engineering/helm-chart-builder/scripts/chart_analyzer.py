#!/usr/bin/env python3
"""
Helm Chart Analyzer - Analyze Helm chart structure, metadata, and templates.

Checks for required files, validates Chart.yaml metadata, inspects templates
for common issues, and reviews dependency configurations.

License: MIT
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Dict, Optional, Any


@dataclass
class Finding:
    """An analysis finding."""
    severity: str  # critical, warning, info
    category: str
    message: str
    recommendation: str


@dataclass
class ChartMetadata:
    """Parsed Chart.yaml metadata."""
    api_version: str
    name: str
    version: str
    app_version: str
    description: str
    type: str
    dependencies: List[Dict[str, str]]


def read_text(path: Path) -> Optional[str]:
    """Read a text file; None when it cannot be decoded or opened."""
    try:
        return path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None


class SimpleYamlParser:
    """Minimal YAML parser for Helm chart files (stdlib only)."""

    def parse(self, content: str) -> Dict[str, Any]:
        """Parse simple YAML into a dict."""
        result: Dict[str, Any] = {}
        current_key = None
        current_list: Optional[List] = None
        current_list_item: Optional[Dict] = None

        for line in content.split("\n"):
            line = re.sub(r"\s+#.*$", "", line)  # trailing comment
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue

            indent = len(line) - len(line.lstrip())

            # Top-level key: value
            if indent == 0 and ":" in stripped:
                if current_list_item and current_list is not None:
                    current_list.append(current_list_item)
                    current_list_item = None
                current_list = None

                key, _, value = stripped.partition(":")
                key = key.strip()
                value = value.strip()
                current_key = key
                if value:
                    result[key] = value.strip('"').strip("'")
                else:
                    result[key] = None

            # List item
            elif stripped.startswith("- "):
                if current_key and result.get(current_key) is None:
                    result[current_key] = []
                    current_list = result[current_key]

                if current_list_item and current_list is not None:
                    current_list.append(current_list_item)

                item_content = stripped[2:].strip()
                if ":" in item_content:
                    k, _, v = item_content.partition(":")
                    current_list_item = {k.strip(): v.strip().strip('"').strip("'")}
                elif current_list is not None:
                    current_list.append(item_content)
                    current_list_item = None

            # Continuation of list item
            elif indent >= 4 and current_list_item is not None and ":" in stripped:
                k, _, v = stripped.partition(":")
                current_list_item[k.strip()] = v.strip().strip('"').strip("'")

        if current_list_item and current_list is not None:
            current_list.append(current_list_item)

        return result


class ChartAnalyzer:
    """Analyzes Helm chart structure and quality."""

    REQUIRED_FILES = ["Chart.yaml", "values.yaml"]
    REQUIRED_DIRS = ["templates"]
    RECOMMENDED_FILES = ["templates/NOTES.txt", "templates/_helpers.tpl"]
    CHART_REQUIRED_FIELDS = ["apiVersion", "name", "version"]
    SEMVER_PATTERN = re.compile(r'^\d+\.\d+\.\d+(-[\w.]+)?(\+[\w.]+)?$')

    def __init__(self, chart_path: Path, strict: bool = False):
        self.chart_path = chart_path
        self.strict = strict
        self.findings: List[Finding] = []
        self.metadata: Optional[ChartMetadata] = None
        self.templates_read = 0
        self.fields_parsed = 0

    def analyze(self) -> List[Finding]:
        """Run full chart analysis."""
        self._check_structure()
        self._check_chart_yaml()
        self._check_templates()
        self._check_dependencies()
        self._check_documentation()
        return self.findings

    def _check_structure(self):
        """Check required files and directories exist."""
        for req_file in self.REQUIRED_FILES:
            if not (self.chart_path / req_file).exists():
                self.findings.append(Finding(
                    severity="critical",
                    category="structure",
                    message=f"Required file missing: {req_file}",
                    recommendation=f"Create {req_file} in the chart root directory.",
                ))

        for req_dir in self.REQUIRED_DIRS:
            if not (self.chart_path / req_dir).is_dir():
                self.findings.append(Finding(
                    severity="critical",
                    category="structure",
                    message=f"Required directory missing: {req_dir}/",
                    recommendation=f"Create {req_dir}/ directory with template files.",
                ))

        for rec_file in self.RECOMMENDED_FILES:
            if not (self.chart_path / rec_file).exists():
                self.findings.append(Finding(
                    severity="info",
                    category="structure",
                    message=f"Recommended file missing: {rec_file}",
                    recommendation=f"Add {rec_file} for better chart usability.",
                ))

        # Check for Chart.lock if dependencies exist
        if (self.chart_path / "Chart.yaml").exists():
            chart_content = read_text(self.chart_path / "Chart.yaml") or ""
            if "dependencies:" in chart_content and not (self.chart_path / "Chart.lock").exists():
                self.findings.append(Finding(
                    severity="warning",
                    category="dependencies",
                    message="Chart has dependencies but no Chart.lock file.",
                    recommendation="Run 'helm dependency update' to generate Chart.lock.",
                ))

    def _check_chart_yaml(self):
        """Validate Chart.yaml metadata."""
        chart_file = self.chart_path / "Chart.yaml"
        if not chart_file.exists():
            return

        content = read_text(chart_file) or ""
        parser = SimpleYamlParser()
        data = parser.parse(content)
        self.fields_parsed = len(data)

        # Check required fields
        for field_name in self.CHART_REQUIRED_FIELDS:
            if field_name not in data or not data[field_name]:
                self.findings.append(Finding(
                    severity="critical",
                    category="metadata",
                    message=f"Required field missing in Chart.yaml: {field_name}",
                    recommendation=f"Add '{field_name}' to Chart.yaml.",
                ))

        # Check apiVersion
        api_version = data.get("apiVersion", "")
        if api_version and api_version != "v2":
            self.findings.append(Finding(
                severity="warning",
                category="metadata",
                message=f"Chart.yaml has `apiVersion: {api_version}`; Helm 3 and Helm 4 charts use v2.",
                recommendation="Set apiVersion to 'v2' (v1 is the Helm 2 format; move requirements.yaml into Chart.yaml dependencies).",
            ))

        # Check version format
        version = data.get("version", "")
        if version and not self.SEMVER_PATTERN.match(version):
            self.findings.append(Finding(
                severity="warning",
                category="metadata",
                message=f"Chart.yaml has `version: {version}`, which is not valid SemVer.",
                recommendation=f"Change `version: {version}` to MAJOR.MINOR.PATCH, e.g. `version: 0.1.0`.",
            ))

        # Check description
        if not data.get("description"):
            self.findings.append(Finding(
                severity="info",
                category="metadata",
                message="Chart.yaml missing 'description' field.",
                recommendation="Add a brief description of the chart's purpose.",
            ))

        # Check appVersion
        if not data.get("appVersion"):
            self.findings.append(Finding(
                severity="info",
                category="metadata",
                message="Chart.yaml missing 'appVersion' field.",
                recommendation="Add appVersion to track the application version deployed.",
            ))

        # Store metadata
        deps = data.get("dependencies", [])
        if not isinstance(deps, list):
            deps = []
        self.metadata = ChartMetadata(
            api_version=data.get("apiVersion", ""),
            name=data.get("name", ""),
            version=data.get("version", ""),
            app_version=data.get("appVersion", ""),
            description=data.get("description", ""),
            type=data.get("type", "application"),
            dependencies=[d for d in deps if isinstance(d, dict)],
        )

    def _check_templates(self):
        """Inspect template files for common issues."""
        templates_dir = self.chart_path / "templates"
        if not templates_dir.is_dir():
            return

        template_files = sorted(templates_dir.rglob("*.yaml")) + sorted(templates_dir.rglob("*.yml"))
        tpl_files = list(templates_dir.rglob("*.tpl"))

        if not template_files and not tpl_files:
            self.findings.append(Finding(
                severity="warning",
                category="templates",
                message="No template files found in templates/ directory.",
                recommendation="Add Kubernetes manifest templates (deployment.yaml, service.yaml, etc.).",
            ))
            return

        for tpl in template_files:
            content = read_text(tpl)
            if content is None:
                self.findings.append(Finding(
                    severity="warning", category="templates",
                    message=f"{tpl.name} is not readable UTF-8 text and was skipped.",
                    recommendation=f"Re-save {tpl.name} as UTF-8 text.",
                ))
                continue
            self.templates_read += 1

            for line in content.split("\n"):
                text = line.strip()
                if text.startswith("#") or "{{" in text:
                    continue
                if re.match(r"namespace:\s*[\"']?[\w.-]+[\"']?$", text):
                    self.findings.append(Finding(
                        severity="warning",
                        category="templates",
                        message=f"{tpl.name}: hardcoded namespace `{text}`.",
                        recommendation=f"Replace with `namespace: {{{{ .Release.Namespace }}}}` in {tpl.name}.",
                    ))
                    break

            for line in content.split("\n"):
                text = line.strip()
                if text.startswith("#") or "{{" in text:
                    continue
                if re.match(r"-?\s*image:\s*[\"']?[\w/.:-]+", text):
                    self.findings.append(Finding(
                        severity="warning",
                        category="templates",
                        message=f"{tpl.name}: hardcoded image reference `{text}`.",
                        recommendation='Use `image: "{{ .Values.image.repository }}:{{ .Values.image.tag | default .Chart.AppVersion }}"` in '
                                       + tpl.name + ".",
                    ))
                    break

    def _check_dependencies(self):
        """Check subchart dependency configurations."""
        if not self.metadata or not self.metadata.dependencies:
            return

        for dep in self.metadata.dependencies:
            name = dep.get("name", "unknown")
            version = dep.get("version", "")

            if not version:
                self.findings.append(Finding(
                    severity="warning",
                    category="dependencies",
                    message=f"Dependency '{name}' has no `version:` in Chart.yaml.",
                    recommendation=f"Add `version: \"~X.Y.Z\"` under the '{name}' dependency (X.Y.Z = the release you tested).",
                ))
            elif re.match(r"^[xX*]$", version.strip()) or re.match(r"^>=?\s*[\d.]+$", version.strip()):
                self.findings.append(Finding(
                    severity="warning",
                    category="dependencies",
                    message=f"Dependency '{name}' uses open version range `{version}`.",
                    recommendation=f"Replace `version: {version}` with a bounded range (`~X.Y.Z` or `>=X.Y.Z <X+1.0.0`, X.Y.Z = the release you tested) and commit Chart.lock.",
                ))

            if not dep.get("repository"):
                self.findings.append(Finding(
                    severity="warning",
                    category="dependencies",
                    message=f"Dependency '{name}' has no repository specified.",
                    recommendation=f"Add `repository: <chart repo URL>` under the '{name}' dependency.",
                ))

    def _check_documentation(self):
        """Check for chart documentation."""
        readme = self.chart_path / "README.md"
        if not readme.exists():
            self.findings.append(Finding(
                severity="info",
                category="documentation",
                message="No README.md found in chart directory.",
                recommendation="Add README.md documenting chart usage, values, and examples.",
            ))


SEV_ORDER = {"critical": 0, "warning": 1, "info": 2}


def verdict(findings: List[Finding], strict: bool) -> str:
    blocking = [f for f in findings if f.severity in ("critical", "warning") or (strict and f.severity == "info")]
    if not blocking:
        return "PASS"
    return f"FIX {len(blocking)} issue{'s' if len(blocking) != 1 else ''}"


def next_actions(findings: List[Finding]) -> List[str]:
    ranked = sorted(findings, key=lambda f: SEV_ORDER[f.severity])
    return [f.recommendation for f in ranked[:3]]


def read_summary(analyzer: "ChartAnalyzer") -> str:
    return (f"Read: Chart.yaml ({analyzer.fields_parsed} top-level fields), "
            f"{analyzer.templates_read} template file(s)")


def format_text(findings: List[Finding], chart_path: str, metadata: Optional[ChartMetadata],
                analyzer: "ChartAnalyzer") -> str:
    """Format as human-readable text."""
    lines = [f"HELM CHART ANALYSIS: {chart_path}", read_summary(analyzer)]
    if metadata:
        lines.append(f"Chart: {metadata.name} {metadata.version} (appVersion {metadata.app_version or 'not set'}), "
                     f"{len(metadata.dependencies)} dependencies")

    critical = [f for f in findings if f.severity == "critical"]
    warnings = [f for f in findings if f.severity == "warning"]
    info = [f for f in findings if f.severity == "info"]
    lines.append(f"Findings: {len(critical)} critical, {len(warnings)} warnings, {len(info)} info")

    for severity, group in [("CRITICAL", critical), ("WARNING", warnings), ("INFO", info)]:
        if not group:
            continue
        lines.append(f"\n[{severity}]")
        for f in group:
            lines.append(f"  [{f.category}] {f.message}")
            lines.append(f"    Fix: {f.recommendation}")

    acts = next_actions(findings)
    if acts:
        lines.append("\nNext actions:")
        for i, a in enumerate(acts, 1):
            lines.append(f"  {i}. {a}")
    lines.append(f"\n{verdict(findings, analyzer.strict)}")
    return "\n".join(lines)


def format_json(findings: List[Finding], chart_path: str, metadata: Optional[ChartMetadata],
                analyzer: "ChartAnalyzer") -> str:
    """Format as JSON."""
    return json.dumps({
        "chart_path": chart_path,
        "verdict": verdict(findings, analyzer.strict),
        "read": {"chart_yaml_fields": analyzer.fields_parsed, "template_files": analyzer.templates_read},
        "metadata": asdict(metadata) if metadata else None,
        "findings": [asdict(f) for f in findings],
        "next_actions": next_actions(findings),
        "summary": {
            "total": len(findings),
            "critical": sum(1 for f in findings if f.severity == "critical"),
            "warnings": sum(1 for f in findings if f.severity == "warning"),
            "info": sum(1 for f in findings if f.severity == "info"),
        }
    }, indent=2)


def main():
    parser = argparse.ArgumentParser(
        description="Analyze Helm chart structure, metadata, and templates. "
                    "Exit 0 clean, 1 findings (critical or warning; info too with --strict), 2 not a chart."
    )
    parser.add_argument("chart", nargs="?", help="Path to Helm chart directory (same as --path)")
    parser.add_argument("--path", "-p", help="Path to Helm chart directory")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--strict", action="store_true", help="Also fail on info findings")
    args = parser.parse_args()

    target = args.path or args.chart
    if not target:
        print("Error: give a chart directory (positional or --path).", file=sys.stderr)
        sys.exit(2)
    chart_path = Path(target)
    if not chart_path.is_dir():
        print(f"Error: Not a directory: {target}", file=sys.stderr)
        sys.exit(2)
    chart_yaml = chart_path / "Chart.yaml"
    if not chart_yaml.is_file():
        print(f"Error: {target} is not a Helm chart (no Chart.yaml).", file=sys.stderr)
        sys.exit(2)
    text = read_text(chart_yaml)
    if text is None or not SimpleYamlParser().parse(text):
        print(f"Error: {chart_yaml} is unreadable or has no `key: value` fields.", file=sys.stderr)
        sys.exit(2)

    analyzer = ChartAnalyzer(chart_path, strict=args.strict)
    findings = analyzer.analyze()

    if args.format == "json" or args.json:
        print(format_json(findings, str(chart_path), analyzer.metadata, analyzer))
    else:
        print(format_text(findings, str(chart_path), analyzer.metadata, analyzer))

    blocking = any(f.severity in ("critical", "warning") or (args.strict and f.severity == "info")
                   for f in findings)
    sys.exit(1 if blocking else 0)


if __name__ == "__main__":
    main()
