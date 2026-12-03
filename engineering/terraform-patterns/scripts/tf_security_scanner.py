#!/usr/bin/env python3
"""
Terraform Security Scanner - static scan of .tf files for common AWS misconfigurations.

Reads the files you point it at (a directory or one .tf file), finds the offending line in
each resource block, quotes it and gives the corrected setting. Nothing is evaluated:
variables, locals and module inputs are not resolved.

Exit codes: 0 no finding at or above --min-severity, 1 findings, 2 unusable input.
License: MIT
"""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hcl_lite import HclError, list_tf_files, parse_file  # noqa: E402

SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}

PUBLIC_ACLS = {"public-read", "public-read-write", "authenticated-read"}
SECRET_ATTRS = {"password", "master_password", "administrator_login_password", "secret_key",
                "secret_access_key", "access_key", "token", "private_key", "client_secret"}
SENSITIVE_OUTPUT_RE = re.compile(r"password|secret|token|credential|private_key|api_key|access_key", re.I)
ENCRYPTION_ATTR = {
    "aws_ebs_volume": "encrypted",
    "aws_db_instance": "storage_encrypted",
    "aws_rds_cluster": "storage_encrypted",
    "aws_redshift_cluster": "encrypted",
    "aws_efs_file_system": "encrypted",
    "aws_elasticache_replication_group": "at_rest_encryption_enabled",
}
DB_PORTS = {3306, 5432, 1433, 1521, 27017, 6379, 9200, 11211}

IAM_ACTION_RE = re.compile(r'["\']?Action["\']?\s*[:=]\s*(?:\[\s*)?"\*"')
IAM_RESOURCE_RE = re.compile(r'["\']?Resource["\']?\s*[:=]\s*(?:\[\s*)?"\*"')
IAM_PRINCIPAL_RE = re.compile(r'["\']?(?:Principal|AWS)["\']?\s*[:=]\s*(?:\[\s*)?"\*"')
IAM_DENY_RE = re.compile(r'Effect["\']?\s*[:=]\s*"Deny"')


def finding(sev, rule, category, path, line, resource, evidence, message, fix):
    return {"severity": sev, "rule": rule, "category": category, "file": str(path), "line": line,
            "resource": resource, "evidence": evidence.strip(), "message": message, "fix": fix}


def to_int(attr):
    lit = attr.literal() if attr else None
    try:
        return int(lit)
    except (TypeError, ValueError):
        return None


def exposure(block, from_a, to_a, proto_a):
    """Classify what an open ingress rule exposes. Returns (severity, label)."""
    proto = proto_a.literal() if proto_a else None
    lo, hi = to_int(from_a), to_int(to_a)
    if proto == "-1" or (lo is not None and hi is not None and lo <= 0 and hi >= 65535):
        return "critical", "all ports"
    if lo is None or hi is None:
        return "high", "ports not literal"
    for port, name in ((22, "SSH 22"), (3389, "RDP 3389")):
        if lo <= port <= hi:
            return "critical", name
    for port in sorted(DB_PORTS):
        if lo <= port <= hi:
            return "high", f"database port {port}"
    if lo >= 80 and hi <= 443 and {lo, hi} <= {80, 443}:
        return "medium", f"web port {lo}" + (f"-{hi}" if hi != lo else "")
    return "high", f"port {lo}" + (f"-{hi}" if hi != lo else "")


class Scanner:
    def __init__(self):
        self.findings = []
        self.blocks = []     # (path, Block)
        self.files_read = 0
        self.unreadable = []

    # ---- loading -------------------------------------------------------
    def load(self, files):
        for f in files:
            try:
                blocks = parse_file(f)
            except (HclError, OSError) as e:
                self.unreadable.append((str(f), str(e)))
                continue
            self.files_read += 1
            self.blocks.extend((f, b) for b in blocks)

    def add(self, *a):
        self.findings.append(finding(*a))

    # ---- checks --------------------------------------------------------
    def run(self):
        types = {b.labels[0] for _, b in self.blocks if b.kind == "resource" and b.labels}
        for path, b in self.blocks:
            if b.kind == "resource" and len(b.labels) == 2:
                self.check_resource(path, b)
            elif b.kind == "data" and b.labels[:1] == ["aws_iam_policy_document"]:
                self.check_policy_document(path, b)
            elif b.kind == "provider":
                self.check_secrets(path, b, critical=True)
            elif b.kind == "output" and b.labels:
                self.check_output(path, b)
            elif b.kind == "variable" and b.labels:
                self.check_variable(path, b)
        # project-level checks
        if "aws_flow_log" not in types:
            for path, b in self.blocks:
                if b.kind == "resource" and b.labels[:1] == ["aws_vpc"]:
                    self.add("medium", "TF-LOG-002", "logging", path, b.line, b.address, b.lines[0][1],
                             "VPC has no flow log resource anywhere in the scanned files.",
                             f'Add resource "aws_flow_log" with vpc_id = {b.address}.id, '
                             'traffic_type = "ALL" and a log_destination (or ignore if flow logs live in another stack).')
        if "aws_s3_bucket_logging" not in types:
            for path, b in self.blocks:
                if b.kind == "resource" and b.labels[:1] == ["aws_s3_bucket"] and not b.blocks("logging"):
                    self.add("low", "TF-LOG-003", "logging", path, b.line, b.address, b.lines[0][1],
                             "S3 bucket has no access logging (no aws_s3_bucket_logging resource or logging block).",
                             f'Add resource "aws_s3_bucket_logging" with bucket = {b.address}.id, '
                             "target_bucket and target_prefix.")
        self.findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["file"], f["line"]))

    def check_resource(self, path, b):
        rtype, addr = b.labels[0], b.address
        attrs = b.attrs()

        # network ingress
        if rtype == "aws_security_group":
            for ing in b.blocks("ingress"):
                self.check_ingress(path, addr, ing, ing.attrs(), ("cidr_blocks", "ipv6_cidr_blocks"))
        elif rtype == "aws_security_group_rule":
            t = attrs.get("type")
            if t and t.literal() == "ingress":
                self.check_ingress(path, addr, b, attrs, ("cidr_blocks", "ipv6_cidr_blocks"))
        elif rtype == "aws_vpc_security_group_ingress_rule":
            self.check_ingress(path, addr, b, attrs, ("cidr_ipv4", "cidr_ipv6"))

        # public access
        if rtype in ("aws_s3_bucket", "aws_s3_bucket_acl") and attrs.get("acl"):
            acl = attrs["acl"]
            if acl.literal() in PUBLIC_ACLS:
                self.add("critical", "TF-ACC-001", "access", path, acl.line, addr, acl.text,
                         f"S3 ACL {acl.literal()} makes objects readable beyond the bucket owner.",
                         'Replace with acl = "private" and grant access through a bucket policy for named principals.')
        if rtype == "aws_s3_bucket_public_access_block":
            for name in ("block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"):
                a = attrs.get(name)
                if a and a.literal() == "false":
                    self.add("high", "TF-ACC-002", "access", path, a.line, addr, a.text,
                             "S3 public access block is switched off.", f"Set {name} = true.")
        for name, a in attrs.items():
            if name == "publicly_accessible" and a.literal() == "true":
                self.add("high", "TF-ACC-003", "access", path, a.line, addr, a.text,
                         "Database is reachable from the public internet.", "Set publicly_accessible = false.")
            if name == "associate_public_ip_address" and a.literal() == "true":
                self.add("medium", "TF-ACC-004", "access", path, a.line, addr, a.text,
                         "Instance gets a public IP address.",
                         "Set associate_public_ip_address = false and put it behind a load balancer or NAT.")
        if rtype == "aws_lb_listener":
            p = attrs.get("protocol")
            if p and p.literal() == "HTTP" and "redirect" not in b.text():
                self.add("medium", "TF-ENC-002", "encryption", path, p.line, addr, p.text,
                         "Load balancer listener serves plain HTTP without a redirect to HTTPS.",
                         'Use protocol = "HTTPS" with a certificate_arn, or a default_action of type "redirect" to HTTPS.')

        # encryption at rest
        want = ENCRYPTION_ATTR.get(rtype)
        if want:
            a = attrs.get(want)
            inherits = rtype in ("aws_db_instance", "aws_rds_cluster") and any(
                k in attrs for k in ("replicate_source_db", "snapshot_identifier", "global_cluster_identifier"))
            if a is None and not inherits:
                self.add("high", "TF-ENC-001", "encryption", path, b.line, addr, b.lines[0][1],
                         f"{rtype} does not set {want}; it is created unencrypted.", f"Add {want} = true.")
            elif a is not None and a.literal() == "false":
                self.add("high", "TF-ENC-001", "encryption", path, a.line, addr, a.text,
                         f"Encryption at rest is explicitly disabled ({want}).", f"Set {want} = true.")
        if rtype in ("aws_instance", "aws_launch_template", "aws_launch_configuration"):
            for blk in b.blocks("root_block_device") + b.blocks("ebs_block_device"):
                a = blk.attr("encrypted")
                if a is not None and a.literal() == "false":
                    self.add("high", "TF-ENC-001", "encryption", path, a.line, addr, a.text,
                             "Block device volume is explicitly unencrypted.", "Set encrypted = true.")

        # IAM
        self.check_iam_text(path, b, addr)

        # logging
        if rtype == "aws_cloudtrail":
            a = attrs.get("is_multi_region_trail")
            if a is None or a.literal() != "true":
                self.add("medium", "TF-LOG-001", "logging", path, a.line if a else b.line, addr,
                         a.text if a else b.lines[0][1],
                         "CloudTrail records one region only.", "Set is_multi_region_trail = true.")

        self.check_secrets(path, b)

    def check_ingress(self, path, addr, blk, attrs, cidr_names):
        sev, label = exposure(blk, attrs.get("from_port"), attrs.get("to_port"), attrs.get("protocol"))
        for name in cidr_names:
            a = attrs.get(name)
            if not a:
                continue
            for cidr in ("0.0.0.0/0", "::/0"):
                if f'"{cidr}"' in a.value:
                    inner = "10.0.0.0/8" if cidr == "0.0.0.0/0" else "fd00::/8"
                    self.add(sev, "TF-NET-001", "network", path, a.line, addr, a.text,
                             f"Ingress open to {cidr} on {label}.",
                             f'Replace {cidr} with the source range that needs access, for example '
                             f'{name} = ["{inner}"], or a source security group; use SSM/VPN instead of public SSH/RDP.'
                             if sev == "critical" else
                             f'Replace {cidr} with the source range that needs access, for example {name} = ["{inner}"]'
                             + ("; keep it open only if this is a public web tier behind a load balancer/CDN." if sev == "medium" else "."))

    def check_iam_text(self, path, b, addr):
        if not any(b.labels[0].startswith(p) for p in ("aws_iam", "aws_s3_bucket_policy", "aws_sqs", "aws_sns", "aws_kms",
                                                       "aws_lambda_permission", "aws_secretsmanager", "aws_ecr")):
            return
        text = b.text()
        if IAM_DENY_RE.search(text):
            return  # a Deny statement with "*" is not a grant; skip rather than guess
        for n, line in b.lines:
            if IAM_ACTION_RE.search(line):
                self.add("critical", "TF-IAM-001", "iam", path, n, addr, line,
                         'IAM statement allows Action "*" (every API call).',
                         'List only the actions needed, e.g. Action = ["s3:GetObject", "s3:PutObject"].')
            if IAM_RESOURCE_RE.search(line):
                self.add("medium", "TF-IAM-002", "iam", path, n, addr, line,
                         'IAM statement applies to Resource "*" (every resource).',
                         "Scope Resource to the specific ARNs; keep * only for actions that do not support resource-level permissions.")
            if IAM_PRINCIPAL_RE.search(line):
                self.add("high", "TF-IAM-003", "iam", path, n, addr, line,
                         'Policy principal is "*" (anyone).',
                         "Name the AWS account, role or service principal, or add a Condition that restricts the caller.")

    def check_policy_document(self, path, b):
        for st in b.blocks("statement"):
            eff = st.attr("effect")
            if eff and eff.literal() == "Deny":
                continue
            a = st.attr("actions")
            if a and re.search(r'\[\s*"\*"\s*\]', a.value):
                self.add("critical", "TF-IAM-001", "iam", path, a.line, b.address, a.text,
                         'Policy document allows actions = ["*"].',
                         'List only the needed actions, e.g. actions = ["s3:GetObject"].')
            r = st.attr("resources")
            if r and re.search(r'\[\s*"\*"\s*\]', r.value):
                self.add("medium", "TF-IAM-002", "iam", path, r.line, b.address, r.text,
                         'Policy document applies to resources = ["*"].', "Scope resources to specific ARNs.")
            for pr in st.blocks("principals"):
                i = pr.attr("identifiers")
                if i and re.search(r'\[\s*"\*"\s*\]', i.value):
                    self.add("high", "TF-IAM-003", "iam", path, i.line, b.address, i.text,
                             'Policy principal is "*" (anyone).',
                             "Name the account, role or service principal, or add a condition block.")

    def check_secrets(self, path, b, critical=False):
        for name, a in b.attrs().items():
            if name in SECRET_ATTRS:
                lit = a.literal()
                if lit:
                    where = b.address
                    self.add("critical" if critical else "high", "TF-SEC-001", "secrets", path, a.line, where, a.text,
                             f"Credential {name} is hard-coded in the configuration (and so in version control and state).",
                             f"Set {name} = var.{name} (declare it with sensitive = true) or read it from a secrets manager data source.")

    def check_output(self, path, b):
        if SENSITIVE_OUTPUT_RE.search(b.labels[0]):
            s = b.attr("sensitive")
            if not (s and s.literal() == "true"):
                self.add("medium", "TF-SEC-002", "secrets", path, b.line, b.address, b.lines[0][1],
                         f"Output '{b.labels[0]}' looks like a credential but is not marked sensitive, so it prints in plan/apply logs.",
                         "Add sensitive = true to the output block.")

    def check_variable(self, path, b):
        if SENSITIVE_OUTPUT_RE.search(b.labels[0]):
            d = b.attr("default")
            if d and d.literal():
                self.add("high", "TF-SEC-003", "secrets", path, d.line, b.address, d.text,
                         f"Variable '{b.labels[0]}' ships a literal default value for a credential.",
                         "Remove the default so callers must supply it, and add sensitive = true.")


def next_actions(findings):
    groups = {}
    for f in findings:
        g = groups.setdefault(f["rule"], {"sev": f["severity"], "n": 0, "fix": f["fix"], "category": f["category"]})
        g["n"] += 1
    ranked = sorted(groups.items(), key=lambda kv: (SEVERITY_ORDER[kv[1]["sev"]], -kv[1]["n"]))[:3]
    return [f"{rule} ({g['sev']}, {g['n']} finding(s)): {g['fix']}" for rule, g in ranked]


def format_text(res):
    out = [res["verdict"], f"Read: {res['read']['files']} file(s), {res['read']['resources']} resource block(s)"
           + (f", {len(res['read']['unreadable'])} unreadable" if res["read"]["unreadable"] else "")
           + (f"; {res['hidden_below_threshold']} finding(s) below --min-severity hidden" if res["hidden_below_threshold"] else "")]
    for p, why in res["read"]["unreadable"]:
        out.append(f"  could not read {p}: {why}")
    for f in res["findings"]:
        out += ["", f"[{f['severity'].upper()}] {f['rule']} {f['file']}:{f['line']}  {f['resource']}",
                f"  Found: {f['evidence']}", f"  Why:   {f['message']}", f"  Fix:   {f['fix']}"]
    if res["next_actions"]:
        out += ["", "Next actions:"] + [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    out += ["", "Heuristic static scan of raw .tf text: variables and modules are not resolved, "
                "so a clean result is not proof of a secure deployment."]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Scan Terraform files for AWS security misconfigurations. "
                                "Exit 0 clean, 1 findings at or above --min-severity, 2 unusable input.")
    p.add_argument("input", nargs="?", help="directory or .tf file to scan (searched recursively)")
    p.add_argument("--path", "-p", dest="path", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--min-severity", choices=list(SEVERITY_ORDER), default="low",
                   help="lowest severity that is reported and fails the run (default: low)")
    args = p.parse_args()
    fmt = "json" if args.json else args.format

    target = args.path or args.input
    if not target:
        print("Error: give a directory or .tf file to scan", file=sys.stderr)
        return 2
    root = Path(target)
    if not root.exists():
        print(f"Error: path not found: {target}", file=sys.stderr)
        return 2
    files = list_tf_files(root)
    if not files:
        print(f"Error: no .tf files under {target}", file=sys.stderr)
        return 2

    sc = Scanner()
    sc.load(files)
    if sc.files_read == 0:
        print(f"Error: none of the {len(files)} .tf file(s) could be read as Terraform: "
              f"{sc.unreadable[0][0]}: {sc.unreadable[0][1]}", file=sys.stderr)
        return 2
    if not sc.blocks:
        print(f"Error: {target} holds no Terraform blocks (empty file?)", file=sys.stderr)
        return 2
    sc.run()

    cutoff = SEVERITY_ORDER[args.min_severity]
    kept = [f for f in sc.findings if SEVERITY_ORDER[f["severity"]] <= cutoff]
    counts = {s: sum(1 for f in kept if f["severity"] == s) for s in SEVERITY_ORDER}
    resources = sum(1 for _, b in sc.blocks if b.kind == "resource")
    if kept:
        detail = ", ".join(f"{s} {n}" for s, n in counts.items() if n)
        verdict = f"FIX {len(kept)} issue{'s' if len(kept) != 1 else ''} ({detail})"
    else:
        verdict = f"PASS: no findings at or above {args.min_severity} in {resources} resource block(s)"
    res = {"verdict": verdict, "read": {"files": sc.files_read, "resources": resources, "unreadable": sc.unreadable},
           "findings": kept, "hidden_below_threshold": len(sc.findings) - len(kept),
           "summary": {"total": len(kept), **counts}, "next_actions": next_actions(kept)}
    print(json.dumps(res, indent=2) if fmt == "json" else format_text(res))
    return 1 if kept else 0


if __name__ == "__main__":
    sys.exit(main())
