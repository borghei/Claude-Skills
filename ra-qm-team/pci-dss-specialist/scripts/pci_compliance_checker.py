#!/usr/bin/env python3
"""
PCI DSS v4.0 Compliance Checker

Checks the control answers you supply against the 12 PCI DSS v4.0 requirements and lists the
gaps. It does not score: PCI DSS is pass/fail per requirement, so the verdict is the count of
controls answered "false" plus the count not answered at all. Unanswered controls are reported
as NOT PROVIDED, never counted as passed or failed.

The control list is a checklist of the headline controls per requirement; it is not the full
set of sub-requirements. "critical" marks controls this tool ranks first (an internal ranking
heuristic, not a PCI SSC designation).

Usage:
    python3 pci_compliance_checker.py controls.json
    python3 pci_compliance_checker.py --input controls.json --format json
    python3 pci_compliance_checker.py controls.json --requirements 3,4,7,8 --output report.md

Exit codes: 0 every assessed control is met, 1 gaps or unanswered controls, 2 unusable input.
"""

import argparse
import json
import sys
from datetime import datetime
from typing import Any

# ---------------------------------------------------------------------------
# PCI DSS v4.0 Requirements and Controls
# ---------------------------------------------------------------------------

PCI_REQUIREMENTS: dict[str, dict[str, Any]] = {
    "1": {
        "title": "Install and Maintain Network Security Controls",
        "controls": {
            "network_segmentation": {
                "name": "Network segmentation implemented for CDE isolation",
                "weight": 15, "critical": True,
            },
            "firewall_rules_documented": {
                "name": "Firewall/NSC rules documented with business justification",
                "weight": 10, "critical": False,
            },
            "waf_deployed": {
                "name": "WAF deployed for web-facing payment applications",
                "weight": 10, "critical": True,
            },
            "inbound_traffic_restricted": {
                "name": "Inbound traffic to CDE restricted to necessary only",
                "weight": 15, "critical": True,
            },
            "outbound_traffic_restricted": {
                "name": "Outbound traffic from CDE restricted to necessary only",
                "weight": 15, "critical": True,
            },
            "wireless_networks_segmented": {
                "name": "Wireless networks segmented from CDE",
                "weight": 10, "critical": True,
            },
            "firewall_rules_reviewed_6mo": {
                "name": "Firewall rules reviewed at least every 6 months",
                "weight": 10, "critical": False,
            },
            "internal_ip_not_disclosed": {
                "name": "Internal IP addresses not disclosed externally",
                "weight": 10, "critical": False,
            },
            "remote_device_security": {
                "name": "Security controls on devices connecting via untrusted networks",
                "weight": 5, "critical": False,
            },
        },
    },
    "2": {
        "title": "Apply Secure Configurations to All System Components",
        "controls": {
            "config_standards_defined": {
                "name": "Configuration standards developed for all CDE system components",
                "weight": 15, "critical": False,
            },
            "default_credentials_changed": {
                "name": "All vendor default accounts changed, disabled, or removed",
                "weight": 20, "critical": True,
            },
            "unnecessary_services_disabled": {
                "name": "Only necessary services, protocols, and functions enabled",
                "weight": 15, "critical": True,
            },
            "hardening_baselines_applied": {
                "name": "System hardening baselines (CIS/DISA) applied",
                "weight": 20, "critical": True,
            },
            "admin_access_encrypted": {
                "name": "Non-console administrative access encrypted (SSH, TLS)",
                "weight": 15, "critical": True,
            },
            "single_primary_function": {
                "name": "One primary function per server (or containerized)",
                "weight": 15, "critical": False,
            },
        },
    },
    "3": {
        "title": "Protect Stored Account Data",
        "controls": {
            "pan_storage_minimized": {
                "name": "PAN storage minimized to business need only",
                "weight": 15, "critical": True,
            },
            "pan_masked_when_displayed": {
                "name": "PAN masked when displayed (max first 6 / last 4)",
                "weight": 10, "critical": True,
            },
            "pan_encrypted_at_rest": {
                "name": "PAN rendered unreadable when stored (encryption/tokenization)",
                "weight": 20, "critical": True,
            },
            "encryption_algorithm": {
                "name": "Strong cryptography used (AES-128/256 or RSA-2048+; 3DES is not accepted)",
                "weight": 10, "critical": True,
                "type": "text", "valid_values": ["AES-256", "AES-128", "RSA-2048", "RSA-3072", "RSA-4096"],
            },
            "key_management_procedures": {
                "name": "Cryptographic key management procedures defined and implemented",
                "weight": 15, "critical": True,
            },
            "tokenization_implemented": {
                "name": "Tokenization used to reduce PAN storage",
                "weight": 10, "critical": False,
            },
            "sad_not_stored_after_auth": {
                "name": "SAD (CVV, track data, PIN) NEVER stored after authorization",
                "weight": 20, "critical": True,
            },
            "data_retention_policy": {
                "name": "Data retention and disposal policies implemented",
                "weight": 10, "critical": False,
            },
        },
    },
    "4": {
        "title": "Protect Cardholder Data with Strong Cryptography During Transmission",
        "controls": {
            "tls_12_or_higher": {
                "name": "TLS 1.2+ used for all CHD transmission",
                "weight": 25, "critical": True,
            },
            "strong_cipher_suites": {
                "name": "Strong cipher suites configured (ECDHE, AES-GCM)",
                "weight": 20, "critical": True,
            },
            "trusted_certificates": {
                "name": "Trusted certificates used for PAN transmission",
                "weight": 15, "critical": True,
            },
            "hsts_enabled": {
                "name": "HSTS enabled on payment-related web pages",
                "weight": 15, "critical": False,
            },
            "internal_transmission_encrypted": {
                "name": "PAN encrypted during internal network transmission (v4.0 new)",
                "weight": 15, "critical": True,
            },
            "pan_not_sent_via_messaging": {
                "name": "PAN not sent via unencrypted messaging (email, chat, SMS)",
                "weight": 10, "critical": True,
            },
        },
    },
    "5": {
        "title": "Protect All Systems and Networks from Malicious Software",
        "controls": {
            "antimalware_deployed": {
                "name": "Anti-malware deployed on all applicable system components",
                "weight": 20, "critical": True,
            },
            "realtime_scanning_enabled": {
                "name": "Real-time scanning and periodic scans enabled",
                "weight": 15, "critical": True,
            },
            "definitions_current": {
                "name": "Anti-malware definitions kept current (automatic updates)",
                "weight": 15, "critical": True,
            },
            "antimalware_logs_enabled": {
                "name": "Anti-malware audit logs enabled and retained",
                "weight": 10, "critical": False,
            },
            "antimalware_tamper_protected": {
                "name": "Anti-malware cannot be disabled by users without authorization",
                "weight": 15, "critical": True,
            },
            "antiphishing_deployed": {
                "name": "Anti-phishing mechanisms deployed (v4.0 new: 5.4.1)",
                "weight": 15, "critical": True,
            },
            "removable_media_scanning": {
                "name": "Anti-malware scans on removable media insertion",
                "weight": 10, "critical": False,
            },
        },
    },
    "6": {
        "title": "Develop and Maintain Secure Systems and Software",
        "controls": {
            "secure_sdlc": {
                "name": "Secure SDLC practices implemented",
                "weight": 15, "critical": True,
            },
            "developer_training_annual": {
                "name": "Developer secure coding training at least annually",
                "weight": 10, "critical": False,
            },
            "code_review_before_release": {
                "name": "Custom code reviewed before release for vulnerabilities",
                "weight": 15, "critical": True,
            },
            "vulnerability_management_process": {
                "name": "Vulnerability management process established",
                "weight": 15, "critical": True,
            },
            "critical_patches_30_days": {
                "name": "Critical/high vulnerabilities patched within defined timeframes",
                "weight": 15, "critical": True,
            },
            "waf_blocking_mode": {
                "name": "WAF deployed in blocking mode for public web apps (v4.0: 6.4.2)",
                "weight": 10, "critical": True,
            },
            "payment_page_scripts_managed": {
                "name": "Payment page scripts managed, authorized, integrity ensured (v4.0: 6.4.3)",
                "weight": 15, "critical": True,
            },
            "software_inventory": {
                "name": "Software inventory maintained for vulnerability management (v4.0: 6.3.2)",
                "weight": 5, "critical": False,
            },
        },
    },
    "7": {
        "title": "Restrict Access to System Components and Cardholder Data by Business Need to Know",
        "controls": {
            "access_control_model_defined": {
                "name": "Access control model defined covering all CDE components",
                "weight": 20, "critical": True,
            },
            "rbac_implemented": {
                "name": "RBAC implemented with least privilege",
                "weight": 20, "critical": True,
            },
            "access_approved_by_authorized": {
                "name": "Access privileges approved by authorized personnel",
                "weight": 15, "critical": False,
            },
            "access_reviewed_6_months": {
                "name": "All user accounts and privileges reviewed every 6 months",
                "weight": 20, "critical": True,
            },
            "query_access_restricted": {
                "name": "User access to query CHD repositories restricted",
                "weight": 15, "critical": True,
            },
            "service_account_least_privilege": {
                "name": "Application/system accounts assigned based on least privilege",
                "weight": 10, "critical": False,
            },
        },
    },
    "8": {
        "title": "Identify Users and Authenticate Access to System Components",
        "controls": {
            "unique_ids": {
                "name": "All users assigned unique IDs",
                "weight": 10, "critical": True,
            },
            "no_shared_accounts": {
                "name": "No group, shared, or generic accounts in CDE",
                "weight": 10, "critical": True,
            },
            "mfa_all_cde_access": {
                "name": "MFA for ALL access into CDE (v4.0: 8.4.2)",
                "weight": 15, "critical": True,
            },
            "mfa_admin_access": {
                "name": "MFA for all administrative access to CDE",
                "weight": 15, "critical": True,
            },
            "mfa_remote_access": {
                "name": "MFA for all remote network access",
                "weight": 10, "critical": True,
            },
            "password_12_chars": {
                "name": "Minimum 12-character passwords (v4.0: 8.3.6)",
                "weight": 10, "critical": True,
            },
            "account_lockout": {
                "name": "Account lockout after max 10 invalid attempts (min 30 min)",
                "weight": 10, "critical": True,
            },
            "service_accounts_managed": {
                "name": "Service/system accounts managed, no hard-coded passwords (v4.0: 8.6.1-3)",
                "weight": 10, "critical": True,
            },
            "mfa_replay_resistant": {
                "name": "MFA not susceptible to replay attacks (v4.0: 8.5.1)",
                "weight": 10, "critical": True,
            },
        },
    },
    "9": {
        "title": "Restrict Physical Access to Cardholder Data",
        "controls": {
            "facility_entry_controls": {
                "name": "Facility entry controls for CDE areas",
                "weight": 20, "critical": True,
            },
            "visitor_management": {
                "name": "Visitor identification, badge, and escort procedures",
                "weight": 15, "critical": False,
            },
            "physical_access_reviewed": {
                "name": "Physical access authorization reviewed every 6 months",
                "weight": 10, "critical": False,
            },
            "media_physically_secured": {
                "name": "Media with CHD physically secured",
                "weight": 15, "critical": True,
            },
            "media_destroyed": {
                "name": "Media rendered unrecoverable when no longer needed",
                "weight": 15, "critical": True,
            },
            "poi_tamper_protection": {
                "name": "POI devices protected from tampering and substitution",
                "weight": 15, "critical": True,
            },
            "cctv_deployed": {
                "name": "CCTV monitoring CDE physical locations",
                "weight": 10, "critical": False,
            },
        },
    },
    "10": {
        "title": "Log and Monitor All Access to System Components and Cardholder Data",
        "controls": {
            "audit_logs_all_access": {
                "name": "Audit logs capture all individual access to CHD",
                "weight": 15, "critical": True,
            },
            "audit_logs_admin_actions": {
                "name": "All administrative actions logged",
                "weight": 10, "critical": True,
            },
            "log_details_complete": {
                "name": "Logs include user ID, event type, date/time, success/failure, origin",
                "weight": 10, "critical": True,
            },
            "logs_protected": {
                "name": "Audit log files protected from unauthorized modification",
                "weight": 10, "critical": True,
            },
            "logs_centralized": {
                "name": "Logs backed up to central log server (SIEM)",
                "weight": 10, "critical": True,
            },
            "fim_on_logs": {
                "name": "File integrity monitoring on audit logs",
                "weight": 10, "critical": True,
            },
            "automated_log_review": {
                "name": "Automated mechanisms perform log reviews (v4.0: 10.4.1.1)",
                "weight": 10, "critical": True,
            },
            "logs_retained_12_months": {
                "name": "Logs retained 12 months (3 months immediately available)",
                "weight": 10, "critical": True,
            },
            "ntp_synchronized": {
                "name": "System clocks synchronized using NTP",
                "weight": 10, "critical": False,
            },
            "security_control_failure_detection": {
                "name": "Failures of critical security controls detected and reported (v4.0: 10.7.2)",
                "weight": 5, "critical": True,
            },
        },
    },
    "11": {
        "title": "Test Security of Systems and Networks Regularly",
        "controls": {
            "internal_vuln_scans_quarterly": {
                "name": "Internal vulnerability scans at least quarterly",
                "weight": 15, "critical": True,
            },
            "external_asv_scans_quarterly": {
                "name": "External ASV scans at least quarterly",
                "weight": 15, "critical": True,
            },
            "external_pen_test_annual": {
                "name": "External penetration testing at least annually",
                "weight": 15, "critical": True,
            },
            "internal_pen_test_annual": {
                "name": "Internal penetration testing at least annually",
                "weight": 10, "critical": True,
            },
            "segmentation_testing": {
                "name": "Network segmentation tested annually (6 months for SP)",
                "weight": 10, "critical": True,
            },
            "ids_ips_deployed": {
                "name": "IDS/IPS deployed at CDE perimeter and critical points",
                "weight": 10, "critical": True,
            },
            "fim_deployed": {
                "name": "File integrity monitoring on critical system files",
                "weight": 10, "critical": True,
            },
            "wireless_scanning_quarterly": {
                "name": "Wireless analyzer scans at least quarterly",
                "weight": 5, "critical": False,
            },
            "payment_page_tamper_detection": {
                "name": "Payment page change/tamper detection (v4.0: 11.6.1)",
                "weight": 10, "critical": True,
            },
        },
    },
    "12": {
        "title": "Support Information Security with Organizational Policies and Programs",
        "controls": {
            "security_policy": {
                "name": "Information security policy established and reviewed annually",
                "weight": 10, "critical": True,
            },
            "roles_responsibilities_defined": {
                "name": "Roles and responsibilities defined for all requirements",
                "weight": 10, "critical": False,
            },
            "acceptable_use_policies": {
                "name": "Acceptable use policies for end-user technologies",
                "weight": 5, "critical": False,
            },
            "targeted_risk_analysis": {
                "name": "Targeted risk analysis performed for applicable requirements (v4.0: 12.3.1)",
                "weight": 10, "critical": True,
            },
            "scope_documented_annually": {
                "name": "PCI DSS scope documented and confirmed annually",
                "weight": 10, "critical": True,
            },
            "awareness_training": {
                "name": "Security awareness training upon hire and annually",
                "weight": 10, "critical": True,
            },
            "phishing_training": {
                "name": "Training includes phishing and social engineering awareness (v4.0: 12.6.3.1)",
                "weight": 10, "critical": True,
            },
            "tpsp_managed": {
                "name": "Third-party service providers managed with compliance attestations",
                "weight": 10, "critical": True,
            },
            "incident_response_plan": {
                "name": "Incident response plan created and tested annually",
                "weight": 10, "critical": True,
            },
            "irp_includes_unexpected_pan": {
                "name": "IRP includes procedures for unexpected stored PAN discovery (v4.0: 12.10.7)",
                "weight": 5, "critical": True,
            },
            "executive_responsibility": {
                "name": "Executive management responsible for CHD protection",
                "weight": 10, "critical": False,
            },
        },
    },
}


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


def load_input(path: str) -> dict:
    """Load and shape-check the controls JSON. Raises InputError."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}")
    except UnicodeDecodeError:
        raise InputError(f"{path} is not UTF-8 text")
    if not text.strip():
        raise InputError(f"{path} is empty; expected a JSON object with a \"requirements\" map")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise InputError(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a \"requirements\" map")
    reqs = data.get("requirements")
    if not isinstance(reqs, dict) or not reqs:
        raise InputError('missing or empty "requirements" map (e.g. {"requirements": {"1": {"network_segmentation": true}}})')
    known = [k for k in reqs if k in PCI_REQUIREMENTS]
    if not known:
        raise InputError(f"no recognised requirement ids in \"requirements\" (got: {', '.join(map(str, reqs))}; valid: 1-12)")
    for rid in known:
        block = reqs[rid]
        if not isinstance(block, dict):
            raise InputError(f"requirements.{rid} must be an object of control answers")
        for cid, val in block.items():
            if cid == "notes":
                continue
            cdef = PCI_REQUIREMENTS[rid]["controls"].get(cid)
            if cdef is None:
                continue
            if cdef.get("type") == "text":
                if not isinstance(val, str):
                    raise InputError(f"requirements.{rid}.{cid} must be a string, got {json.dumps(val)}")
            elif not isinstance(val, bool):
                raise InputError(f"requirements.{rid}.{cid} must be true or false, got {json.dumps(val)}")
    return data


def assess_requirement(req_id: str, req_def: dict, controls_data: dict) -> dict:
    """Assess one requirement. Each control is MET, GAP (answered false/invalid) or NOT PROVIDED."""
    user_controls = controls_data.get(req_id)
    provided_block = isinstance(user_controls, dict)
    user_controls = user_controls if provided_block else {}
    notes = user_controls.get("notes", "")

    results: list[dict] = []
    gaps: list[dict] = []
    for ctrl_id, ctrl_def in req_def["controls"].items():
        if ctrl_id not in user_controls:
            status, shown = "NOT PROVIDED", None
        else:
            shown = user_controls[ctrl_id]
            if ctrl_def.get("type") == "text":
                ok = shown in ctrl_def["valid_values"]
            else:
                ok = shown is True
            status = "MET" if ok else "GAP"
        res = {"control": ctrl_id, "name": ctrl_def["name"], "status": status,
               "critical": ctrl_def["critical"], "input": shown}
        results.append(res)
        if status != "MET":
            gaps.append({**res, "fix": _fix_for(req_id, req_def, ctrl_id, ctrl_def, status, shown)})

    met = sum(1 for c in results if c["status"] == "MET")
    gap_n = sum(1 for c in results if c["status"] == "GAP")
    missing = sum(1 for c in results if c["status"] == "NOT PROVIDED")
    if not provided_block:
        status = "NOT ASSESSED"
    elif gap_n:
        status = "GAPS"
    elif missing:
        status = "INCOMPLETE"
    else:
        status = "MET"
    return {
        "requirement": req_id, "title": req_def["title"], "status": status,
        "controls_met": met, "controls_gap": gap_n, "controls_not_provided": missing,
        "controls_total": len(results), "controls": results, "gaps": gaps, "notes": notes,
    }


def _fix_for(req_id: str, req_def: dict, ctrl_id: str, ctrl_def: dict, status: str, shown: Any) -> str:
    key = f"requirements.{req_id}.{ctrl_id}"
    if status == "NOT PROVIDED":
        return (f"Answer {key} (true/false) with evidence for: {ctrl_def['name']}. "
                f"Until then it cannot be treated as met (PCI DSS v4.0 Req {req_id}).")
    if ctrl_def.get("type") == "text":
        return (f"Replace {key} = {json.dumps(shown)} with an accepted value "
                f"({', '.join(ctrl_def['valid_values'])}) and migrate data still using the old algorithm "
                f"(PCI DSS v4.0 Req {req_id}).")
    return (f"Implement and evidence: {ctrl_def['name']}; then set {key} to true "
            f"(PCI DSS v4.0 Req {req_id}, {req_def['title']}).")


def run_assessment(data: dict, filter_reqs: list[str] | None = None) -> dict:
    """Run the assessment over the requirements asked for."""
    controls_data = data["requirements"]
    results = [assess_requirement(rid, rdef, controls_data)
               for rid, rdef in PCI_REQUIREMENTS.items()
               if not filter_reqs or rid in filter_reqs]

    gap_n = sum(r["controls_gap"] for r in results)
    missing = sum(r["controls_not_provided"] for r in results)
    critical_open = sum(1 for r in results for g in r["gaps"] if g["critical"])
    total = sum(r["controls_total"] for r in results)
    met = sum(r["controls_met"] for r in results)
    not_assessed = [r["requirement"] for r in results if r["status"] == "NOT ASSESSED"]

    if gap_n or missing:
        verdict = f"FIX {gap_n + missing} controls ({gap_n} gaps, {missing} not provided)"
    else:
        verdict = f"PASS: all {total} assessed controls met"

    remediation = _build_remediation(results)
    return {
        "verdict": verdict,
        "metadata": {
            "organization": data.get("organization", "not provided"),
            "assessment_date": data.get("assessment_date", "not provided"),
            "merchant_level": data.get("merchant_level", "not provided"),
            "report_generated": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            "pci_dss_version": "4.0",
        },
        "read": {
            "requirements_in_input": sorted((k for k in controls_data if k in PCI_REQUIREMENTS), key=int),
            "requirements_ignored": [k for k in controls_data if k not in PCI_REQUIREMENTS],
            "requirements_not_assessed": not_assessed,
            "controls_checked": total,
        },
        "summary": {
            "requirements_checked": len(results),
            "controls_met": met,
            "controls_gap": gap_n,
            "controls_not_provided": missing,
            "critical_open": critical_open,
        },
        "requirements": results,
        "next_actions": [f"Req {g['requirement']}: {g['fix']}" for g in remediation[:3]],
        "remediation_priorities": remediation,
    }


def _build_remediation(results: list[dict]) -> list[dict]:
    """Ranked gap list: critical first, answered-false before not-provided, then requirement number."""
    out: list[dict] = []
    for r in results:
        for g in r["gaps"]:
            out.append({
                "requirement": r["requirement"], "requirement_title": r["title"],
                "control": g["control"], "control_name": g["name"], "status": g["status"],
                "critical": g["critical"], "input": g["input"], "fix": g["fix"],
            })
    out.sort(key=lambda g: (0 if g["critical"] else 1, 0 if g["status"] == "GAP" else 1,
                            int(g["requirement"])))
    return out


def format_text(report: dict) -> str:
    """Markdown/text report: verdict first and last."""
    meta, s, rd = report["metadata"], report["summary"], report["read"]
    L: list[str] = [report["verdict"], "", "# PCI DSS v4.0 Control Check", ""]
    L.append(f"**Organization:** {meta['organization']}  ")
    L.append(f"**Assessment date:** {meta['assessment_date']}  ")
    L.append(f"**Merchant level:** {meta['merchant_level']}  ")
    L.append(f"**Read:** {s['requirements_checked']} requirements, {rd['controls_checked']} controls; "
             f"{s['controls_met']} met, {s['controls_gap']} gaps, {s['controls_not_provided']} not provided")
    if rd["requirements_not_assessed"]:
        L.append(f"**Not in input:** Req {', '.join(rd['requirements_not_assessed'])}")
    if rd["requirements_ignored"]:
        L.append(f"**Ignored keys:** {', '.join(rd['requirements_ignored'])}")
    L += ["", "## Requirements", "", "| Req | Title | Status | Met | Gap | Not provided |",
          "|-----|-------|--------|-----|-----|--------------|"]
    for r in report["requirements"]:
        L.append(f"| {r['requirement']} | {r['title']} | {r['status']} | {r['controls_met']} | "
                 f"{r['controls_gap']} | {r['controls_not_provided']} |")
    L.append("")
    if report["remediation_priorities"]:
        L += ["## Findings (critical first)", ""]
        for g in report["remediation_priorities"]:
            tag = "CRITICAL" if g["critical"] else "HIGH"
            given = "not provided" if g["status"] == "NOT PROVIDED" else f"input: {json.dumps(g['input'])}"
            L.append(f"- **[{tag}] Req {g['requirement']} {g['control']}** ({given}) - {g['control_name']}")
            L.append(f"  - Fix: {g['fix']}")
        L.append("")
        L += ["## Next actions", ""]
        for i, a in enumerate(report["next_actions"], 1):
            L.append(f"{i}. {a}")
        L.append("")
    notes = [(r["requirement"], r["notes"]) for r in report["requirements"] if r["notes"]]
    if notes:
        L += ["## Notes from input", ""] + [f"- Req {rid}: {n}" for rid, n in notes] + [""]
    L.append(report["verdict"])
    return "\n".join(L)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="PCI DSS v4.0 control checker: lists gaps and unanswered controls per requirement. "
                    "Exit 0 all met, 1 gaps, 2 unusable input."
    )
    parser.add_argument("input_pos", nargs="?", metavar="INPUT", help="controls JSON file (or use --input)")
    parser.add_argument("--input", "-i", help="controls JSON file")
    parser.add_argument("--output", "-o", help="write the report here instead of stdout")
    parser.add_argument("--format", "-f", choices=["text", "json", "markdown"], default="text",
                        help="text (default, markdown) or json; 'markdown' is an alias of text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--requirements", "-r", help="comma-separated requirement numbers (e.g. 3,4,7,8)")
    args = parser.parse_args()

    path = args.input or args.input_pos
    if not path:
        print("error: no input file given (pass INPUT or --input)", file=sys.stderr)
        return 2
    try:
        data = load_input(path)
        filter_reqs = None
        if args.requirements:
            filter_reqs = [r.strip() for r in args.requirements.split(",") if r.strip()]
            invalid = [r for r in filter_reqs if r not in PCI_REQUIREMENTS]
            if invalid or not filter_reqs:
                raise InputError(f"unknown requirements: {', '.join(invalid) or '(none)'}; valid: 1-12")
            if not any(r in data["requirements"] for r in filter_reqs):
                raise InputError("none of the requested requirements appear in the input")
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2

    report = run_assessment(data, filter_reqs)
    content = json.dumps(report, indent=2) if (args.json or args.format == "json") else format_text(report)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(content + "\n")
        except OSError as e:
            print(f"error: cannot write {args.output}: {e.strerror}", file=sys.stderr)
            return 2
        print(report["verdict"])
        print(f"Report written to {args.output}")
    else:
        print(content)
    s = report["summary"]
    return 1 if (s["controls_gap"] or s["controls_not_provided"]) else 0


if __name__ == "__main__":
    sys.exit(main())
