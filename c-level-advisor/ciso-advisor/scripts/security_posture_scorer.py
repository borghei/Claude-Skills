#!/usr/bin/env python3
"""Security posture scorer: self-assessed NIST CSF 2.0 control maturity (0-4) and
Zero Trust pillar checklists, read from a JSON file.

Exit codes: 0 no control below maturity 2, 1 gaps found, 2 unusable input.
Weights, the maturity-2 threshold and the stage cut-offs are internal heuristics.
"""
import argparse
import json
import sys

THRESHOLD = 2  # internal heuristic: below "Developing" is a gap

# id: (function, name, fix)
CONTROLS = {
    "GV-1": ("govern", "Security policy documented", "Write and have leadership sign a one-page security policy; record the approval date."),
    "GV-2": ("govern", "Risk management strategy", "Set a written risk appetite as a dollar ALE threshold (see risk_register_manager.py)."),
    "GV-3": ("govern", "Roles and responsibilities", "Name an accountable owner for each of identity, vulnerability, incident and vendor risk."),
    "GV-4": ("govern", "Supply chain risk policy", "Adopt a vendor tiering policy with a minimum evidence bar per tier (SOC 2 Type II or ISO 27001 for Tier 1)."),
    "GV-5": ("govern", "Security reporting to leadership", "Schedule a quarterly security report with posture, risk register and incident count."),
    "ID-1": ("identify", "Asset inventory", "Export assets from cloud, MDM and identity provider into one register with an owner column."),
    "ID-2": ("identify", "Data classification", "Define four classes (public, internal, confidential, restricted) and label the top 10 data stores."),
    "ID-3": ("identify", "Risk assessment", "Run an ALE risk register with at least 10 risks and review it annually."),
    "ID-4": ("identify", "Vulnerability management", "Scan weekly and set patch SLAs (critical 7 days, high 30, medium 90)."),
    "ID-5": ("identify", "Threat modeling", "Threat-model the one system holding your most sensitive data first (STRIDE worksheet)."),
    "PR-1": ("protect", "MFA enforcement", "Enforce MFA in the identity provider for 100% of users; phishing-resistant keys for admins."),
    "PR-2": ("protect", "Endpoint protection (EDR)", "Deploy EDR through MDM to every laptop and server; report unmanaged devices weekly."),
    "PR-3": ("protect", "Encryption at rest", "Turn on provider-managed encryption for every database, bucket and backup; verify with a config scan."),
    "PR-4": ("protect", "Encryption in transit", "Require TLS 1.2+ at load balancers and redirect plain HTTP."),
    "PR-5": ("protect", "Access control (RBAC)", "Run a quarterly access review of admin and production roles; remove standing admin."),
    "PR-6": ("protect", "Security awareness training", "Assign annual training and run a quarterly phishing simulation; track completion."),
    "PR-7": ("protect", "Backup and recovery", "Take daily backups to a separate account and do one full restore test this quarter."),
    "PR-8": ("protect", "Network segmentation", "Separate production from corporate networks; allow access only through a bastion or ZTNA."),
    "DE-1": ("detect", "Centralized logging", "Ship identity, cloud audit and endpoint logs to one store with 12 months retention."),
    "DE-2": ("detect", "Alerting rules", "Add alerts for impossible travel, new admin, disabled MFA and mass download."),
    "DE-3": ("detect", "Anomaly detection", "Enable the identity provider's risk-based sign-in detection and route it to on-call."),
    "DE-4": ("detect", "Penetration testing", "Commission an annual third-party pen test and track findings to closure."),
    "DE-5": ("detect", "Monitoring 24/7", "Define an on-call rotation for security alerts or contract an MDR provider."),
    "RS-1": ("respond", "Incident response plan", "Write an IR plan with P0-P3 severities, owners and notification clocks."),
    "RS-2": ("respond", "IR team defined", "Name the IR lead, deputy, legal and comms contacts with phone numbers."),
    "RS-3": ("respond", "Tabletop exercises", "Run a 90-minute ransomware tabletop and file the actions."),
    "RS-4": ("respond", "Communication plan", "Draft customer, regulator and board notification templates in advance."),
    "RS-5": ("respond", "Forensic capability", "Agree an incident-response retainer and document how to snapshot disks and preserve logs."),
    "RC-1": ("recover", "Recovery plan", "Document restore steps for the five most critical systems."),
    "RC-2": ("recover", "RTO/RPO defined", "Record an RTO and RPO per critical system and get business sign-off."),
    "RC-3": ("recover", "DR testing", "Run a DR failover test and record measured RTO."),
    "RC-4": ("recover", "Lessons learned", "Hold a blameless review within 10 days of every incident; track actions to closure."),
}
WEIGHTS = {"govern": 0.15, "identify": 0.15, "protect": 0.25, "detect": 0.20, "respond": 0.15, "recover": 0.10}
ZT = {
    "identity": ["MFA enforcement", "SSO", "Privileged access management", "Identity governance"],
    "devices": ["EDR", "Device compliance", "Patch management", "Mobile device management"],
    "networks": ["Micro-segmentation", "ZTNA/SDP", "DNS filtering", "DDoS protection"],
    "applications": ["SAST/DAST", "WAF", "API security", "Container security"],
    "data": ["Classification", "DLP", "Encryption", "Rights management"],
}
LABELS = ["Ad Hoc", "Initial", "Developing", "Managed", "Optimized"]


class Bad(Exception):
    pass


def load(path):
    try:
        text = open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad(f"cannot read {path}: {e}")
    if not text.strip():
        raise Bad(f"{path} is empty")
    try:
        data = json.loads(text)
    except ValueError as e:
        raise Bad(f"{path} is not valid JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("controls"), dict) or not data["controls"]:
        raise Bad('expected a JSON object with a non-empty "controls" object, e.g. {"controls": {"PR-1": 3}}')
    return data


def assess(data):
    raw = data["controls"]
    unknown = sorted(k for k in raw if k not in CONTROLS)
    scores = {}
    for k, v in raw.items():
        if k in CONTROLS:
            if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 4:
                raise Bad(f'control {k}: maturity must be an integer 0-4, got {v!r}')
            scores[k] = v
    if not scores:
        raise Bad("no recognised control IDs (expected " + ", ".join(list(CONTROLS)[:4]) + ", ...)")
    funcs, findings, wsum, wtot = {}, [], 0.0, 0.0
    for fn, w in WEIGHTS.items():
        ids = [i for i, c in CONTROLS.items() if c[0] == fn]
        got = [i for i in ids if i in scores]
        missing = [i for i in ids if i not in scores]
        avg = sum(scores[i] for i in got) / len(got) if got else None
        funcs[fn] = {"assessed": len(got), "total": len(ids), "not_assessed": missing,
                     "maturity": None if avg is None else round(avg, 2),
                     "score_pct": None if avg is None else round(avg / 4 * 100, 1), "weight": w}
        if avg is not None:
            wsum += avg / 4 * 100 * w
            wtot += w
        for i in got:
            if scores[i] < THRESHOLD:
                sev = "critical" if fn in ("protect", "detect") and scores[i] == 0 else "high" if scores[i] == 0 else "medium"
                findings.append({"control": i, "function": fn, "severity": sev,
                                 "evidence": f'{i} "{CONTROLS[i][1]}" scored {scores[i]} (threshold {THRESHOLD}, internal heuristic)',
                                 "fix": CONTROLS[i][2]})
    findings.sort(key=lambda f: ({"critical": 0, "high": 1, "medium": 2}[f["severity"]], f["control"]))
    zt, zt_pct, zt_w = {}, 0.0, 0.0
    ztin = data.get("zero_trust") if isinstance(data.get("zero_trust"), dict) else {}
    zw = {"identity": .25, "devices": .20, "networks": .15, "applications": .20, "data": .20}
    for p, names in ZT.items():
        pin = ztin.get(p)
        if not isinstance(pin, dict) or not any(n in pin for n in names):
            zt[p] = {"status": "not assessed"}
            continue
        done = [n for n in names if pin.get(n) is True]
        pct = len(done) / len(names) * 100
        zt[p] = {"implemented": len(done), "total": len(names), "pct": round(pct, 1),
                 "missing": [n for n in names if pin.get(n) is not True]}
        zt_pct += pct * zw[p]
        zt_w += zw[p]
    cov = len(scores)
    return {
        "company": data.get("company"),
        "read": {"controls_scored": cov, "controls_total": len(CONTROLS), "unrecognised_ids": unknown,
                 "zero_trust_pillars_assessed": sum(1 for z in zt.values() if "pct" in z)},
        "overall_score": round(wsum / wtot, 1) if wtot else None,
        "overall_maturity": LABELS[min(4, round(wsum / wtot / 25))] if wtot else None,
        "coverage_note": None if cov == len(CONTROLS) else f"{len(CONTROLS) - cov} controls not assessed and excluded from the score; the score covers only what you reported.",
        "functions": funcs, "zero_trust": zt,
        "zero_trust_pct": round(zt_pct / zt_w, 1) if zt_w else None,
        "findings": findings,
    }


def render(r):
    f = r["findings"]
    out = ["# Security posture", "", f"Company: {r['company'] or 'not given'}",
           f"Read: {r['read']['controls_scored']}/{r['read']['controls_total']} controls scored; "
           f"{r['read']['zero_trust_pillars_assessed']}/5 Zero Trust pillars"]
    if r["read"]["unrecognised_ids"]:
        out.append("Ignored unknown IDs: " + ", ".join(r["read"]["unrecognised_ids"]))
    out.append(f"Self-assessed score: {r['overall_score']}/100 ({r['overall_maturity']}); weights are internal heuristics")
    if r["coverage_note"]:
        out.append("Note: " + r["coverage_note"])
    out += ["", "| Function | Assessed | Maturity (0-4) | Score |", "|---|---|---|---|"]
    for k, v in r["functions"].items():
        out.append(f"| {k} | {v['assessed']}/{v['total']} | {v['maturity'] if v['maturity'] is not None else 'n/a'} | {str(v['score_pct']) + '%' if v['score_pct'] is not None else 'not assessed'} |")
    out += ["", "Zero Trust: " + (f"{r['zero_trust_pct']}% of assessed checks" if r["zero_trust_pct"] is not None else "not assessed")]
    for p, v in r["zero_trust"].items():
        out.append(f"- {p}: " + (v["status"] if "status" in v else f"{v['implemented']}/{v['total']} (missing: {', '.join(v['missing']) or 'none'})"))
    if f:
        out += ["", "## Findings"]
        for x in f:
            out.append(f"- [{x['severity'].upper()}] {x['evidence']}. Fix: {x['fix']}")
        out += ["", "## Next actions"]
        for i, x in enumerate(f[:3], 1):
            out.append(f"{i}. {x['fix']}")
        out += ["", f"FIX {len(f)} control gap(s)"]
    else:
        out += ["", "PASS: every assessed control is at maturity 2 or above"]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score self-assessed security posture from a JSON file of control maturities (0-4).")
    ap.add_argument("input_pos", nargs="?", help="JSON file (same as --input)")
    ap.add_argument("--input", "-i", help="JSON file with {'controls': {'PR-1': 3, ...}, 'zero_trust': {...}}")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args(argv)
    path = a.input or a.input_pos
    try:
        if not path:
            raise Bad("no input file given (use --input FILE)")
        r = assess(load(path))
    except Bad as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
