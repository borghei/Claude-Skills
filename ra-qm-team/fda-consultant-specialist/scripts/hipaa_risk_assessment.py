#!/usr/bin/env python3
"""HIPAA Security Rule evidence scan for medical device software.

Reads a project folder (policies, docs and source code) and reports, per Security
Rule control (45 CFR 164.308 / .310 / .312), whether a matching document and/or
code pattern exists, plus hard-coded secrets, cleartext HTTP and disabled TLS
verification, and which source files handle PHI-like identifiers. Every hit quotes
the file and line. It is a pattern scan, not a risk analysis under 164.308(a)(1).

Usage:
    python3 hipaa_risk_assessment.py <project_dir> [--category technical] [--format text|json]

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import re
import sys

from fda_common import (DOC_EXTS, InputError, emit, fail, iter_files, name_matches,
                        read_text, resolve_dir, suggested_name, verdict_line)

CODE_EXTS = {".py", ".js", ".ts", ".java", ".cs", ".go", ".rb"}
CONFIG_EXTS = {".yaml", ".yml", ".json"}

# HIPAA Security Rule safeguards
HIPAA_SAFEGUARDS = {
    "administrative": {
        "title": "Administrative Safeguards (§164.308)",
        "controls": {
            "security_management": {
                "title": "Security Management Process",
                "requirement": "Risk analysis, risk management, sanction policy",
                "doc_patterns": ["risk_assessment*", "security_policy*", "sanction*"],
                "code_patterns": [],
                "weight": 10
            },
            "security_officer": {
                "title": "Assigned Security Responsibility",
                "requirement": "Designated security official",
                "doc_patterns": ["security_officer*", "hipaa_officer*", "privacy_officer*"],
                "code_patterns": [],
                "weight": 5
            },
            "workforce_security": {
                "title": "Workforce Security",
                "requirement": "Authorization/supervision, clearance, termination procedures",
                "doc_patterns": ["access_control*", "termination*", "hr_security*"],
                "code_patterns": [],
                "weight": 5
            },
            "access_management": {
                "title": "Information Access Management",
                "requirement": "Access authorization, establishment, modification",
                "doc_patterns": ["access_management*", "role_definition*", "access_control*"],
                "code_patterns": [r"role.*based", r"permission", r"authorization"],
                "weight": 8
            },
            "security_training": {
                "title": "Security Awareness and Training",
                "requirement": "Training program, security reminders",
                "doc_patterns": ["training*", "security_awareness*"],
                "code_patterns": [],
                "weight": 5
            },
            "incident_procedures": {
                "title": "Security Incident Procedures",
                "requirement": "Incident response and reporting",
                "doc_patterns": ["incident*", "breach*", "security_event*"],
                "code_patterns": [r"incident.*report", r"security.*alert", r"breach.*notify"],
                "weight": 8
            },
            "contingency_plan": {
                "title": "Contingency Plan",
                "requirement": "Backup, disaster recovery, emergency mode",
                "doc_patterns": ["contingency*", "disaster_recovery*", "backup*", "dr_plan*"],
                "code_patterns": [r"backup", r"recovery", r"failover"],
                "weight": 8
            },
            "evaluation": {
                "title": "Evaluation",
                "requirement": "Periodic security evaluations",
                "doc_patterns": ["security_audit*", "hipaa_audit*", "compliance_review*"],
                "code_patterns": [],
                "weight": 5
            },
            "baa": {
                "title": "Business Associate Contracts",
                "requirement": "Written contracts with business associates",
                "doc_patterns": ["baa*", "business_associate*", "vendor_agreement*"],
                "code_patterns": [],
                "weight": 5
            }
        }
    },
    "physical": {
        "title": "Physical Safeguards (§164.310)",
        "controls": {
            "facility_access": {
                "title": "Facility Access Controls",
                "requirement": "Physical access procedures and controls",
                "doc_patterns": ["facility_access*", "physical_security*", "access_control*"],
                "code_patterns": [],
                "weight": 5
            },
            "workstation_use": {
                "title": "Workstation Use",
                "requirement": "Policies for workstation use and security",
                "doc_patterns": ["workstation*", "endpoint*", "device_policy*"],
                "code_patterns": [],
                "weight": 3
            },
            "device_media": {
                "title": "Device and Media Controls",
                "requirement": "Disposal, media re-use, accountability",
                "doc_patterns": ["media_disposal*", "device_disposal*", "data_sanitization*"],
                "code_patterns": [r"secure.*delete", r"wipe", r"sanitize"],
                "weight": 5
            }
        }
    },
    "technical": {
        "title": "Technical Safeguards (§164.312)",
        "controls": {
            "access_control": {
                "title": "Access Control",
                "requirement": "Unique user ID, emergency access, auto logoff, encryption",
                "doc_patterns": ["access_control*", "authentication*", "session*"],
                "code_patterns": [
                    r"authentication",
                    r"authorize",
                    r"session.*timeout",
                    r"auto.*logout",
                    r"unique.*id",
                    r"user.*id"
                ],
                "weight": 10
            },
            "audit_controls": {
                "title": "Audit Controls",
                "requirement": "Record and examine activity in systems with ePHI",
                "doc_patterns": ["audit_log*", "access_log*", "security_log*"],
                "code_patterns": [
                    r"audit.*log",
                    r"access.*log",
                    r"log.*access",
                    r"security.*event",
                    r"logger"
                ],
                "weight": 10
            },
            "integrity": {
                "title": "Integrity Controls",
                "requirement": "Mechanism to authenticate ePHI",
                "doc_patterns": ["data_integrity*", "checksum*", "hash*"],
                "code_patterns": [
                    r"checksum",
                    r"hash",
                    r"hmac",
                    r"integrity.*check",
                    r"digital.*signature"
                ],
                "weight": 8
            },
            "authentication": {
                "title": "Person or Entity Authentication",
                "requirement": "Verify identity of person or entity seeking access",
                "doc_patterns": ["authentication*", "identity*", "mfa*", "2fa*"],
                "code_patterns": [
                    r"authenticate",
                    r"mfa",
                    r"two.*factor",
                    r"2fa",
                    r"multi.*factor",
                    r"oauth",
                    r"jwt"
                ],
                "weight": 10
            },
            "transmission_security": {
                "title": "Transmission Security",
                "requirement": "Encryption during transmission",
                "doc_patterns": ["encryption*", "tls*", "ssl*", "transport_security*"],
                "code_patterns": [
                    r"https",
                    r"tls",
                    r"ssl",
                    r"encrypt.*transit",
                    r"secure.*connection"
                ],
                "weight": 10
            }
        }
    }
}

# PHI identifiers (HIPAA Safe Harbor list, 45 CFR 164.514(b)(2)); word-bounded to limit noise.
PHI_PATTERNS = [
    (r"\bpatient[_ ]?name\b", "Patient name"),
    (r"\bssn\b|social[_ ]?security", "Social Security number"),
    (r"\bdate[_ ]?of[_ ]?birth\b|\bdob\b|\bbirth[_ ]?date\b", "Date of birth"),
    (r"\bmedical[_ ]?record([_ ]?(number|no))?\b|\bmrn\b", "Medical record number"),
    (r"\bhealth[_ ]?plan\b|\bbeneficiary\b", "Health plan beneficiary number"),
    (r"\bdiagnosis\b|\bicd[-_ ]?(9|10)\b", "Diagnosis / ICD code"),
    (r"\bprescription\b|\bmedication\b", "Medication / prescription"),
    (r"\binsurance[_ ]?(id|number|policy)\b", "Insurance identifier"),
    (r"\bphone[_ ]?number\b|\btelephone\b", "Phone number"),
    (r"\bemail[_ ]?address\b", "Email address"),
    (r"\bstreet[_ ]?address\b|\bzip[_ ]?code\b|\bpostal[_ ]?code\b", "Geographic identifier"),
    (r"\bbiometric", "Biometric identifier"),
]

# (regex, label, fix). Applied per line; comment-only lines are skipped.
VULN_PATTERNS = [
    (r"""\b(password|passwd|pwd)\b\s*[:=]\s*["'][^"']{3,}["']""", "Hard-coded password",
     "Read it from an environment variable or secrets manager and rotate the exposed value."),
    (r"""\b(api[_-]?key|secret|token)\b\s*[:=]\s*["'][^"']{6,}["']""", "Hard-coded secret or key",
     "Move it to a secrets manager and rotate it; keep only a reference in code."),
    (r"""http://(?!localhost|127\.0\.0\.1|0\.0\.0\.0|www\.w3\.org|schemas\.)""", "Cleartext HTTP URL",
     "Switch the URL to https:// (TLS 1.2+ per 164.312(e)(1) addressable transmission security)."),
    (r"""verify\s*=\s*False|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true""",
     "TLS certificate verification disabled", "Remove the override so certificates are verified; pin a CA bundle if needed."),
    (r"""\beval\s*\(""", "Dynamic code execution (eval)", "Replace eval with explicit parsing of the input."),
]

FIX_HINTS = {
    "access_control": "Give every user a unique ID and add session timeout / auto-logoff, then document it in docs/access_control.md.",
    "audit_controls": "Log every read/write of ePHI with user, time and record ID (e.g. an audit_log table) and describe it in docs/audit_log.md.",
    "integrity": "Add a hash or HMAC check on stored and transmitted ePHI and describe it in docs/data_integrity.md.",
    "authentication": "Require authentication (MFA recommended) before ePHI access and describe it in docs/authentication.md.",
    "transmission_security": "Enforce TLS 1.2+ on every ePHI connection and describe it in docs/encryption.md.",
}


def load_files(root):
    docs = [rel for rel, _ in iter_files(root, DOC_EXTS)]
    code = {}
    for rel, p in iter_files(root, CODE_EXTS | CONFIG_EXTS):
        t = read_text(p)
        if t is not None:
            code[rel] = t.splitlines()
    return docs, code


def first_line_match(lines, patterns):
    for i, line in enumerate(lines, 1):
        for pat in patterns:
            if re.search(pat, line, re.IGNORECASE):
                return i, line.strip()[:120]
    return None


def assess_control(docs, code, cid, ctl):
    doc_hits = [d for d in docs if name_matches(d, ctl["doc_patterns"])]
    code_hits = []
    if ctl["code_patterns"]:
        for rel, lines in code.items():
            if not rel.endswith(tuple(CODE_EXTS)):
                continue
            m = first_line_match(lines, ctl["code_patterns"])
            if m:
                code_hits.append({"file": rel, "line": m[0], "text": m[1]})
    needs_code = bool(ctl["code_patterns"])
    if doc_hits and (code_hits or not needs_code):
        status = "evidenced"
    elif doc_hits or code_hits:
        status = "partial"
    else:
        status = "missing"
    return {"control": cid, "title": ctl["title"], "requirement": ctl["requirement"], "status": status,
            "documents": doc_hits[:3], "code": code_hits[:3], "needs_code": needs_code,
            "suggested_file": "docs/" + suggested_name(ctl["doc_patterns"][0])}


def control_finding(cat, c):
    if c["status"] == "missing":
        ev = f"no document named like {c['suggested_file']}" + (" and no matching code" if c["needs_code"] else "")
    elif c["documents"]:
        ev = f"document {c['documents'][0]} exists but no code implements it"
    else:
        h = c["code"][0]
        ev = f"code at {h['file']}:{h['line']} ('{h['text']}') but no document"
    fix = FIX_HINTS.get(c["control"]) or f"Write {c['suggested_file']} covering: {c['requirement']}."
    if c["status"] == "partial" and c["code"] and not c["documents"]:
        fix = f"Write {c['suggested_file']} describing how {c['code'][0]['file']} meets: {c['requirement']}."
    return {"category": cat, "control": c["control"], "title": c["title"], "status": c["status"],
            "evidence": ev, "fix": fix, "rank": 0 if (cat == "technical" and c["status"] == "missing") else 1 if cat == "technical" else 2}


def scan_vulns(code):
    out = []
    for rel, lines in code.items():
        for i, line in enumerate(lines, 1):
            s = line.strip()
            if s.startswith(("#", "//", "*", "/*")):
                continue
            for pat, label, fix in VULN_PATTERNS:
                if re.search(pat, line, re.IGNORECASE):
                    out.append({"file": rel, "line": i, "vulnerability": label, "text": s[:120], "fix": fix})
    return out


def scan_phi(code):
    out = []
    for rel, lines in code.items():
        if not rel.endswith(tuple(CODE_EXTS)):
            continue
        for pat, label in PHI_PATTERNS:
            m = first_line_match(lines, [pat])
            if m:
                out.append({"file": rel, "line": m[0], "phi_type": label, "text": m[1]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Scan a project for HIPAA Security Rule evidence and obvious security defects.")
    ap.add_argument("project_dir", help="folder with policies, docs and source")
    ap.add_argument("--category", choices=["administrative", "physical", "technical"])
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--detailed", action="store_true", help="also list controls that are evidenced")
    args = ap.parse_args(argv)
    fmt = "json" if args.json else args.format
    try:
        root = resolve_dir(args.project_dir)
        docs, code = load_files(root)
        if not docs and not code:
            raise InputError(f"no documents or source/config files found under {args.project_dir}")
    except InputError as e:
        return fail(str(e))

    cats = {args.category: HIPAA_SAFEGUARDS[args.category]} if args.category else HIPAA_SAFEGUARDS
    controls, findings = [], []
    for cat, cdata in cats.items():
        for cid, ctl in cdata["controls"].items():
            c = assess_control(docs, code, cid, ctl)
            c["category"] = cat
            controls.append(c)
            if c["status"] != "evidenced":
                findings.append(control_finding(cat, c))
    findings.sort(key=lambda f: f["rank"])
    vulns = scan_vulns(code)
    phi = scan_phi(code)
    n = len(findings) + len(vulns)
    actions = []
    for v in vulns[:3]:
        actions.append(f"{v['file']}:{v['line']}: {v['fix']}")
    for f in findings:
        if len(actions) >= 3:
            break
        actions.append(f"{f['title']}: {f['fix']}")
    actions = actions[:3]

    counts = {s: sum(1 for c in controls if c["status"] == s) for s in ("evidenced", "partial", "missing")}
    result = {"project_dir": str(root), "read": {"documents": len(docs), "code_and_config_files": len(code)},
              "controls_checked": len(controls), "counts": counts,
              "note": "Pattern scan only; a HIPAA risk analysis (164.308(a)(1)(ii)(A)) is still required.",
              "findings": [{k: v for k, v in f.items() if k != "rank"} for f in findings],
              "vulnerabilities": vulns,
              "phi_files": phi, "next_actions": actions}
    if args.detailed:
        result["controls"] = controls

    lines = [f"HIPAA Security Rule scan: {root}",
             f"Read {len(docs)} documents and {len(code)} code/config files. "
             f"{len(controls)} controls: {counts['evidenced']} evidenced, {counts['partial']} partial, {counts['missing']} missing.",
             "Pattern scan only; not a 164.308(a)(1) risk analysis."]
    if args.detailed:
        for c in controls:
            if c["status"] == "evidenced":
                lines.append(f"  [OK] {c['title']}: {', '.join(c['documents'] + [h['file'] for h in c['code']])}")
    for f in findings:
        lines += [f"  [{f['status'].upper()}] {f['category']}: {f['title']}", f"      evidence: {f['evidence']}", f"      fix: {f['fix']}"]
    for v in vulns:
        lines += [f"  [SECURITY] {v['vulnerability']} at {v['file']}:{v['line']}: {v['text']}", f"      fix: {v['fix']}"]
    if phi:
        types = sorted({p["phi_type"] for p in phi})
        lines.append(f"PHI-like identifiers in {len({p['file'] for p in phi})} source file(s): {', '.join(types)} "
                     f"(e.g. {phi[0]['file']}:{phi[0]['line']}). HIPAA likely applies; confirm with counsel.")
    else:
        lines.append("No PHI-like identifiers found in source files.")
    if actions:
        lines.append("Next actions:")
        lines += [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
    lines.append(verdict_line(n))
    return emit(result, fmt, lines, n)


if __name__ == "__main__":
    sys.exit(main())
