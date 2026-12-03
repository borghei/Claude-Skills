#!/usr/bin/env python3
"""
Helm Values Validator - Validate values.yaml against chart requirements.

Checks for missing resource limits, security contexts, image tag best practices,
and other Kubernetes configuration requirements.

License: MIT
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import List, Dict, Any, Optional


@dataclass
class Finding:
    """A validation finding."""
    severity: str
    category: str
    path: str  # YAML path like "resources.limits.memory"
    message: str
    recommendation: str


class ValuesParser:
    """Parse values.yaml with stdlib only."""

    def parse(self, content: str) -> Dict[str, Any]:
        """Parse YAML-like content into nested dict."""
        result: Dict[str, Any] = {}
        # (indent of the key that opened the block, that block's dict): lines indented
        # deeper than the key belong to the block.
        stack: List[tuple] = []
        current = result

        for line in content.split("\n"):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue

            indent = len(line) - len(line.lstrip())

            # Pop stack to find parent at this indent level
            while stack and stack[-1][0] >= indent:
                stack.pop()
            if stack:
                current = stack[-1][1]
            else:
                current = result

            # Handle list items
            if stripped.startswith("- "):
                continue  # Skip list items for this validation

            if ":" in stripped:
                key, _, value = stripped.partition(":")
                key = key.strip()
                value = value.strip()

                value = re.sub(r"\s+#.*$", "", value)  # trailing comment
                if value:
                    # Strip quotes
                    value = value.strip('"').strip("'")
                    # Try to parse booleans and numbers
                    if value.lower() == "true":
                        current[key] = True
                    elif value.lower() == "false":
                        current[key] = False
                    elif value.lower() in ("null", "~"):
                        current[key] = None
                    else:
                        try:
                            current[key] = int(value)
                        except ValueError:
                            try:
                                current[key] = float(value)
                            except ValueError:
                                current[key] = value
                else:
                    # Nested dict
                    current[key] = {}
                    stack.append((indent, current[key]))
                    current = current[key]

        return result

    def get_nested(self, data: Dict, path: str, default=None):
        """Get a nested value by dot-separated path."""
        keys = path.split(".")
        current = data
        for key in keys:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return default
        return current


class ValuesValidator:
    """Validates Helm chart values files."""

    def __init__(self, values: Dict[str, Any], values_file: str, raw: str = ""):
        self.raw = raw  # original text: list items (env:) are not in the parsed dict
        self.values = values
        self.values_file = values_file
        self.findings: List[Finding] = []
        self.parser = ValuesParser()

    def validate(self) -> List[Finding]:
        """Run all validation checks."""
        self._check_resources()
        self._check_security_context()
        self._check_image()
        self._check_replicas()
        self._check_service()
        self._check_ingress()
        self._check_probes()
        self._check_autoscaling()
        self._check_plaintext_secrets()
        return self.findings

    SECRET_KEY_RE = re.compile(r"^\s*-?\s*(?:name:\s*)?\"?([\w.-]*(?:password|passwd|secret|token|api_?key)[\w.-]*)\"?\s*:\s*[\"']?([^\"'\s#{][^\"'#]{5,})", re.I | re.M)
    CRED_URL_RE = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s:/@\"']+:[^\s@\"']+@", re.I)

    def _check_plaintext_secrets(self):
        """Literal credentials in values end up in the release secret history and in git."""
        # existingSecret / secretName / secretKeyRef point at a Secret; they are not secrets.
        hits = [m.group(1) for m in self.SECRET_KEY_RE.finditer(self.raw)
                if not re.search(r"^existing|(name|ref|secretkey)$", m.group(1), re.I)]
        if self.CRED_URL_RE.search(self.raw):
            hits.append("connection string with embedded password")
        for what in dict.fromkeys(hits):
            self.findings.append(Finding(
                severity="critical",
                category="security",
                path=what,
                message=f"Plaintext secret in values: `{what}` (value not echoed).",
                recommendation=(f"Remove the literal and set `existingSecret: <secret-name>`; read it in the template with secretKeyRef (or use External Secrets / SOPS). Rotate the exposed credential." ),
            ))

    def _get(self, path: str, default=None):
        """Helper to get nested values."""
        return self.parser.get_nested(self.values, path, default)

    def _check_resources(self):
        """Check for resource limits and requests."""
        resources = self._get("resources", {})

        if not resources or not isinstance(resources, dict):
            self.findings.append(Finding(
                severity="warning",
                category="resources",
                path="resources",
                message="No `resources:` block found in values.",
                recommendation="Add `resources:\n  requests: {cpu: 100m, memory: 128Mi}\n  limits: {memory: 256Mi}` (sizes are placeholders: set from observed usage).",
            ))
            return

        limits = resources.get("limits", {})
        requests = resources.get("requests", {})

        if not limits or not isinstance(limits, dict):
            self.findings.append(Finding(
                severity="warning",
                category="resources",
                path="resources.limits",
                message="No resource limits defined.",
                recommendation="Add resources.limits.cpu and resources.limits.memory.",
            ))
        else:
            if "cpu" not in limits:
                self.findings.append(Finding(
                    severity="info",
                    category="resources",
                    path="resources.limits.cpu",
                    message="CPU limit not set (heuristic: many teams omit CPU limits on purpose to avoid throttling).",
                    recommendation="Set resources.limits.cpu only if you need a hard cap, e.g. `cpu: 500m` (placeholder).",
                ))
            if "memory" not in limits:
                self.findings.append(Finding(
                    severity="warning",
                    category="resources",
                    path="resources.limits.memory",
                    message="Memory limit not set.",
                    recommendation="Set resources.limits.memory (e.g., '256Mi').",
                ))

        if not requests or not isinstance(requests, dict):
            self.findings.append(Finding(
                severity="info",
                category="resources",
                path="resources.requests",
                message="No resource requests defined.",
                recommendation="Add resources.requests for proper scheduling.",
            ))

    def _check_security_context(self):
        """Check security context settings."""
        sec_ctx = self._get("securityContext", {})
        pod_sec = self._get("podSecurityContext", {})

        if not sec_ctx and not pod_sec:
            self.findings.append(Finding(
                severity="warning",
                category="security",
                path="securityContext",
                message="Neither `securityContext` nor `podSecurityContext` is set.",
                recommendation="Add `securityContext:\n  runAsNonRoot: true\n  readOnlyRootFilesystem: true\n  allowPrivilegeEscalation: false`.",
            ))
            return

        if isinstance(sec_ctx, dict):
            if sec_ctx.get("runAsNonRoot") is not True:
                self.findings.append(Finding(
                    severity="warning",
                    category="security",
                    path="securityContext.runAsNonRoot",
                    message=f"securityContext.runAsNonRoot is `{sec_ctx.get('runAsNonRoot', 'unset')}`, not true.",
                    recommendation="Set securityContext.runAsNonRoot: true.",
                ))

            if sec_ctx.get("readOnlyRootFilesystem") is not True:
                self.findings.append(Finding(
                    severity="info",
                    category="security",
                    path="securityContext.readOnlyRootFilesystem",
                    message="readOnlyRootFilesystem is not enabled.",
                    recommendation="Set securityContext.readOnlyRootFilesystem: true where possible.",
                ))

            if sec_ctx.get("allowPrivilegeEscalation") is not False:
                self.findings.append(Finding(
                    severity="warning",
                    category="security",
                    path="securityContext.allowPrivilegeEscalation",
                    message=f"securityContext.allowPrivilegeEscalation is `{sec_ctx.get('allowPrivilegeEscalation', 'unset')}`, not false.",
                    recommendation="Set securityContext.allowPrivilegeEscalation: false.",
                ))

    def _check_image(self):
        """Check image configuration."""
        image = self._get("image", {})
        if not image or not isinstance(image, dict):
            return

        tag = image.get("tag", "")
        if not tag:
            self.findings.append(Finding(
                severity="warning",
                category="image",
                path="image.tag",
                message=f"image.tag is `{tag!r}` (empty or unset).",
                recommendation="Set `image.tag: \"<release you deploy, e.g. 2.4.1>\"` or an image digest.",
            ))
        elif str(tag).lower() == "latest":
            self.findings.append(Finding(
                severity="warning",
                category="image",
                path="image.tag",
                message="image.tag is `latest`, which is non-deterministic.",
                recommendation="Replace `tag: latest` with `tag: \"<release you deploy, e.g. 2.4.1>\"`.",
            ))

        pull_policy = image.get("pullPolicy", "")
        if pull_policy == "Always" and tag and str(tag).lower() != "latest":
            self.findings.append(Finding(
                severity="info",
                category="image",
                path="image.pullPolicy",
                message="pullPolicy is 'Always' with a pinned tag.",
                recommendation="Consider 'IfNotPresent' for pinned tags to reduce pull overhead.",
            ))

    def _check_replicas(self):
        """Check replica count."""
        replicas = self._get("replicaCount")
        autoscaling = self._get("autoscaling", {})

        if isinstance(autoscaling, dict) and autoscaling.get("enabled") is True:
            return  # Autoscaling handles replicas

        if replicas is not None and isinstance(replicas, (int, float)):
            if replicas < 2:
                self.findings.append(Finding(
                    severity="info",
                    category="availability",
                    path="replicaCount",
                    message=f"replicaCount is {replicas}: a single replica has no redundancy (heuristic, ignore for dev).",
                    recommendation="Set `replicaCount: 2` (or more) in the production values file.",
                ))

    def _check_service(self):
        """Check service configuration."""
        service = self._get("service", {})
        if not service or not isinstance(service, dict):
            return

        svc_type = service.get("type", "ClusterIP")
        if svc_type == "NodePort":
            self.findings.append(Finding(
                severity="info",
                category="networking",
                path="service.type",
                message="service.type is `NodePort`.",
                recommendation="Set `service.type: ClusterIP` and expose it through `ingress.enabled: true`.",
            ))
        elif svc_type == "LoadBalancer":
            self.findings.append(Finding(
                severity="info",
                category="networking",
                path="service.type",
                message="service.type is `LoadBalancer` (one cloud load balancer per service).",
                recommendation="Set `service.type: ClusterIP` and expose it through `ingress.enabled: true`.",
            ))

    def _check_ingress(self):
        """Check ingress configuration."""
        ingress = self._get("ingress", {})
        if not ingress or not isinstance(ingress, dict):
            return

        if ingress.get("enabled") is not True:
            return

        if not ingress.get("tls"):
            self.findings.append(Finding(
                severity="warning",
                category="networking",
                path="ingress.tls",
                message="ingress.enabled is `true` but ingress.tls is not set.",
                recommendation="Add `ingress.tls:` with a `secretName` and `hosts` list (or cert-manager annotations).",
            ))

        if not ingress.get("className") and not ingress.get("ingressClassName"):
            self.findings.append(Finding(
                severity="info",
                category="networking",
                path="ingress.className",
                message="No ingress class specified.",
                recommendation="Set ingress.className to specify the ingress controller.",
            ))

    def _check_probes(self):
        """Check liveness and readiness probes."""
        liveness = self._get("livenessProbe", {})
        readiness = self._get("readinessProbe", {})

        if not liveness:
            self.findings.append(Finding(
                severity="info",
                category="reliability",
                path="livenessProbe",
                message="No liveness probe configured.",
                recommendation="Add `livenessProbe: {httpGet: {path: /healthz, port: http}}` (path/port are placeholders).",
            ))

        if not readiness:
            self.findings.append(Finding(
                severity="info",
                category="reliability",
                path="readinessProbe",
                message="No readiness probe configured.",
                recommendation="Add `readinessProbe: {httpGet: {path: /ready, port: http}}` (path/port are placeholders).",
            ))

    def _check_autoscaling(self):
        """Check autoscaling configuration."""
        autoscaling = self._get("autoscaling", {})
        if not isinstance(autoscaling, dict) or autoscaling.get("enabled") is not True:
            return

        if not autoscaling.get("minReplicas"):
            self.findings.append(Finding(
                severity="info",
                category="scaling",
                path="autoscaling.minReplicas",
                message="Autoscaling minReplicas not set.",
                recommendation="Set minReplicas >= 2 for production availability.",
            ))


SEV_ORDER = {"critical": 0, "warning": 1, "info": 2}


def verdict(findings: List[Finding]) -> str:
    n = sum(1 for f in findings if f.severity in ("critical", "warning"))
    return "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''}"


def next_actions(findings: List[Finding]) -> List[str]:
    ranked = sorted(findings, key=lambda f: SEV_ORDER[f.severity])
    return [f"{f.path}: {f.recommendation.splitlines()[0]}" for f in ranked[:3]]


def format_text(findings: List[Finding], values_file: str, top_keys: int) -> str:
    """Format as human-readable text."""
    lines = [f"HELM VALUES VALIDATION: {values_file}",
             f"Read: {top_keys} top-level keys"]
    critical = [f for f in findings if f.severity == "critical"]
    warnings = [f for f in findings if f.severity == "warning"]
    info = [f for f in findings if f.severity == "info"]
    lines.append(f"Findings: {len(critical)} critical, {len(warnings)} warnings, {len(info)} info")

    for severity, group in [("CRITICAL", critical), ("WARNING", warnings), ("INFO", info)]:
        if not group:
            continue
        lines.append(f"\n[{severity}]")
        for f in group:
            lines.append(f"  [{f.category}] {f.path}: {f.message}")
            for i, fix in enumerate(f.recommendation.splitlines()):
                lines.append(("    Fix: " if i == 0 else "         ") + fix)

    acts = next_actions(findings)
    if acts:
        lines.append("\nNext actions:")
        for i, a in enumerate(acts, 1):
            lines.append(f"  {i}. {a}")
    lines.append(f"\n{verdict(findings)}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Validate Helm values files against best practices. "
                    "Exit 0 clean (info findings allowed), 1 critical or warning findings, "
                    "2 unusable input (missing, unreadable or not key: value YAML)."
    )
    parser.add_argument("files", nargs="*", help="Values file(s) (same as --values)")
    parser.add_argument("--chart", "-c", help="Path to Helm chart directory (to locate relative values files)")
    parser.add_argument("--values", "-v", nargs="+", default=[], help="Path(s) to values file(s)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    as_json = args.format == "json" or args.json

    targets = list(args.values) + list(args.files)
    if not targets:
        print("Error: give at least one values file (positional or --values).", file=sys.stderr)
        sys.exit(2)

    exit_code = 0
    unusable = False
    all_results = []

    for values_file in targets:
        path = Path(values_file)
        if not path.is_file() and args.chart:
            path = Path(args.chart) / values_file
        if not path.is_file():
            print(f"Error: Values file not found: {values_file}", file=sys.stderr)
            unusable = True
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            print(f"Error: {path} is not readable UTF-8 text.", file=sys.stderr)
            unusable = True
            continue

        values = ValuesParser().parse(content)
        if not values:
            print(f"Error: {path} has no `key: value` YAML content.", file=sys.stderr)
            unusable = True
            continue

        findings = ValuesValidator(values, str(path), raw=content).validate()

        if as_json:
            all_results.append({
                "file": str(path),
                "verdict": verdict(findings),
                "read": {"top_level_keys": len(values)},
                "findings": [asdict(f) for f in findings],
                "next_actions": next_actions(findings),
            })
        else:
            print(format_text(findings, str(path), len(values)))

        if any(f.severity in ("critical", "warning") for f in findings):
            exit_code = 1

    if as_json:
        print(json.dumps({"results": all_results}, indent=2))

    sys.exit(2 if unusable else exit_code)


if __name__ == "__main__":
    main()
