#!/usr/bin/env python3
"""
Security Risk Assessment Tool

Automated risk assessment following ISO 27001 Clause 6.1.2 methodology.
Identifies assets, threats, vulnerabilities, and calculates risk scores.

Usage:
    python3 risk_assessment.py --assets assets.csv --template healthcare
    python3 risk_assessment.py --assets assets.csv --format json
    python3 risk_assessment.py --demo --template cloud      # labelled DEMO DATA

Asset CSV columns: id (or asset_id), name, type, owner, classification
(critical|high|medium|low|minimal). Optional: impact (1-5, overrides
classification), likelihood (1-5, overrides the template default),
threats (semicolon list of threat ids or names to restrict the register),
control_effectiveness (0-1, enables a residual-risk figure for that asset).

Exit codes: 0 no critical/high risk and no data gaps, 1 findings, 2 unusable input.
"""

import argparse
import csv
import json
import os
import sys
from typing import Dict, List, Any, Optional


# Threat catalogs by template
THREAT_CATALOGS = {
    "general": [
        {"id": "T01", "name": "Unauthorized access", "category": "Access", "likelihood": 4},
        {"id": "T02", "name": "Data breach", "category": "Confidentiality", "likelihood": 3},
        {"id": "T03", "name": "Malware infection", "category": "Integrity", "likelihood": 4},
        {"id": "T04", "name": "Phishing attack", "category": "Social Engineering", "likelihood": 5},
        {"id": "T05", "name": "Denial of service", "category": "Availability", "likelihood": 3},
        {"id": "T06", "name": "Insider threat", "category": "Personnel", "likelihood": 2},
        {"id": "T07", "name": "Physical theft", "category": "Physical", "likelihood": 2},
        {"id": "T08", "name": "System misconfiguration", "category": "Technical", "likelihood": 4},
        {"id": "T09", "name": "Third-party compromise", "category": "Supply Chain", "likelihood": 3},
        {"id": "T10", "name": "Natural disaster", "category": "Environmental", "likelihood": 1},
    ],
    "healthcare": [
        {"id": "T01", "name": "Patient data breach", "category": "Confidentiality", "likelihood": 4},
        {"id": "T02", "name": "Ransomware attack", "category": "Availability", "likelihood": 4},
        {"id": "T03", "name": "Medical device tampering", "category": "Integrity", "likelihood": 3},
        {"id": "T04", "name": "EHR unauthorized access", "category": "Access", "likelihood": 4},
        {"id": "T05", "name": "HIPAA violation", "category": "Compliance", "likelihood": 3},
        {"id": "T06", "name": "Clinical data corruption", "category": "Integrity", "likelihood": 2},
        {"id": "T07", "name": "Telemedicine interception", "category": "Confidentiality", "likelihood": 3},
        {"id": "T08", "name": "Credential theft", "category": "Access", "likelihood": 5},
        {"id": "T09", "name": "Third-party vendor breach", "category": "Supply Chain", "likelihood": 3},
        {"id": "T10", "name": "Insider data theft", "category": "Personnel", "likelihood": 2},
    ],
    "cloud": [
        {"id": "T01", "name": "Cloud misconfiguration", "category": "Technical", "likelihood": 5},
        {"id": "T02", "name": "API vulnerability exploit", "category": "Application", "likelihood": 4},
        {"id": "T03", "name": "Account hijacking", "category": "Access", "likelihood": 4},
        {"id": "T04", "name": "Data exfiltration", "category": "Confidentiality", "likelihood": 3},
        {"id": "T05", "name": "Shared tenancy attack", "category": "Infrastructure", "likelihood": 2},
        {"id": "T06", "name": "Service outage", "category": "Availability", "likelihood": 3},
        {"id": "T07", "name": "Compliance violation", "category": "Compliance", "likelihood": 3},
        {"id": "T08", "name": "Shadow IT exposure", "category": "Governance", "likelihood": 4},
        {"id": "T09", "name": "Encryption key exposure", "category": "Cryptography", "likelihood": 2},
        {"id": "T10", "name": "CSP vendor lock-in", "category": "Strategic", "likelihood": 3},
    ],
}

# Vulnerability patterns
VULNERABILITY_PATTERNS = {
    "access": ["No MFA", "Weak passwords", "Excessive privileges", "Shared accounts"],
    "technical": ["Unpatched systems", "Weak encryption", "Missing logging", "Open ports"],
    "process": ["No incident response", "Missing backups", "No change control", "Lack of monitoring"],
    "people": ["Untrained staff", "No security awareness", "Social engineering susceptibility"],
}

# Asset classification criteria
CLASSIFICATION_CRITERIA = {
    "critical": {"description": "Business-critical, severe impact if compromised", "impact": 5},
    "high": {"description": "Important assets, significant impact", "impact": 4},
    "medium": {"description": "Standard business assets, moderate impact", "impact": 3},
    "low": {"description": "Limited business value, minor impact", "impact": 2},
    "minimal": {"description": "Public or non-sensitive, negligible impact", "impact": 1},
}

# Risk treatment options
TREATMENT_OPTIONS = {
    "critical": "Immediate mitigation required - implement controls within 7 days",
    "high": "Priority mitigation - implement controls within 30 days",
    "medium": "Planned mitigation - implement controls within 90 days",
    "low": "Accept risk with monitoring or implement low-cost controls",
    "minimal": "Accept risk - document acceptance decision",
}


def calculate_risk_score(likelihood: int, impact: int) -> int:
    """Calculate risk score as likelihood × impact."""
    return likelihood * impact


def get_risk_level(score: int) -> str:
    """Determine risk level from score."""
    if score >= 20:
        return "critical"
    elif score >= 15:
        return "high"
    elif score >= 10:
        return "medium"
    elif score >= 5:
        return "low"
    return "minimal"



# Threat categories that plausibly apply to each asset type (internal heuristic, not a standard)
TYPE_CATEGORIES = {
    "information": {"Confidentiality", "Access", "Personnel", "Compliance", "Supply Chain", "Cryptography", "Integrity"},
    "software": {"Technical", "Application", "Access", "Integrity", "Governance", "Confidentiality", "Availability", "Supply Chain"},
    "hardware": {"Physical", "Technical", "Availability", "Environmental", "Infrastructure"},
    "infrastructure": {"Physical", "Technical", "Availability", "Environmental", "Infrastructure", "Governance"},
    "service": {"Availability", "Technical", "Supply Chain", "Strategic", "Compliance", "Governance", "Infrastructure"},
    "access": {"Access", "Social Engineering", "Personnel", "Cryptography", "Confidentiality"},
    "people": {"Social Engineering", "Personnel"},
}
TYPE_ALIASES = {"info": "information", "data": "information", "app": "software", "application": "software",
                "server": "hardware", "network": "hardware", "credential": "access", "credentials": "access",
                "staff": "people", "personnel": "people", "cloud": "service"}
FIX_BY_CATEGORY = {
    "Access": "enforce MFA and least privilege; review access quarterly (Annex A 5.15, 5.18, 8.5)",
    "Confidentiality": "encrypt at rest and in transit; restrict by need-to-know (Annex A 8.24, 5.15)",
    "Integrity": "add integrity checks, change control and signed releases (Annex A 8.32, 8.9)",
    "Availability": "define RTO/RPO, test backups and failover (Annex A 8.13, 8.14)",
    "Social Engineering": "run phishing-resistant MFA and awareness training (Annex A 6.3, 8.5)",
    "Personnel": "screening, NDAs, leaver process, logging of privileged use (Annex A 6.1, 6.5, 8.15)",
    "Physical": "physical access control and equipment protection (Annex A 7.1-7.8)",
    "Technical": "baseline configs, patching, hardening (Annex A 8.8, 8.9)",
    "Supply Chain": "supplier risk tiering and contract security clauses (Annex A 5.19-5.22)",
    "Environmental": "continuity and site resilience plan (Annex A 5.29, 7.5)",
    "Compliance": "map obligations to controls and review legal register (Annex A 5.31)",
    "Application": "secure coding, dependency scanning, API authentication (Annex A 8.25-8.28)",
    "Infrastructure": "segregate tenants/networks; review provider isolation evidence (Annex A 8.22)",
    "Governance": "inventory and approve all services; shadow-IT discovery (Annex A 5.9, 5.23)",
    "Cryptography": "key management lifecycle and HSM/KMS storage (Annex A 8.24)",
    "Strategic": "document exit plan and portability requirements (Annex A 5.23)",
}


class InputError(Exception):
    pass


def _num(row, key, lo, hi, line, as_float=False):
    raw = (row.get(key) or "").strip()
    if raw == "":
        return None
    try:
        v = float(raw) if as_float else int(raw)
    except ValueError:
        raise InputError(f"line {line}: {key}={raw!r} is not a number")
    if not lo <= v <= hi:
        raise InputError(f"line {line}: {key}={raw} outside {lo}-{hi}")
    return v


def load_assets_from_csv(filepath: str) -> List[Dict[str, Any]]:
    """Load the asset inventory; raise InputError on unusable input."""
    try:
        with open(filepath, "r", encoding="utf-8-sig", newline="") as f:
            text = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {filepath}: {e}")
    if not text.strip():
        raise InputError(f"{filepath} is empty")
    reader = csv.DictReader(text.splitlines())
    if not reader.fieldnames:
        raise InputError(f"{filepath} has no header row")
    reader.fieldnames = [h.strip().lower() for h in reader.fieldnames]
    if "name" not in reader.fieldnames or "classification" not in reader.fieldnames and "impact" not in reader.fieldnames:
        raise InputError("header needs at least: name and classification (or impact); got " + ",".join(reader.fieldnames))
    assets = []
    for i, row in enumerate(reader, start=2):
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not any(row.values()):
            continue
        if not row.get("name"):
            raise InputError(f"line {i}: asset has no name")
        cls = row.get("classification", "").lower()
        impact = _num(row, "impact", 1, 5, i)
        if cls and cls not in CLASSIFICATION_CRITERIA:
            raise InputError(f"line {i}: classification {cls!r} for {row['name']!r} is not one of {', '.join(CLASSIFICATION_CRITERIA)}")
        if not cls and impact is None:
            raise InputError(f"line {i}: {row['name']!r} has neither classification nor impact")
        atype = row.get("type", "")
        key = atype.lower()
        key = TYPE_ALIASES.get(key, key)
        assets.append({
            "id": row.get("id") or row.get("asset_id") or f"A{len(assets)+1:03d}",
            "name": row["name"],
            "type": atype or "unspecified",
            "type_known": key in TYPE_CATEGORIES,
            "owner": row.get("owner", ""),
            "classification": cls or None,
            "impact_override": impact,
            "likelihood_override": _num(row, "likelihood", 1, 5, i),
            "threat_filter": [t.strip().lower() for t in row.get("threats", "").split(";") if t.strip()],
            "control_effectiveness": _num(row, "control_effectiveness", 0.0, 1.0, i, as_float=True),
            "_typekey": key,
        })
    if not assets:
        raise InputError(f"{filepath} has a header but no asset rows")
    return assets


def demo_assets(scope: str, template: str) -> List[Dict[str, Any]]:
    """DEMO DATA only, behind --demo."""
    rows = {
        "healthcare": [("Patient Database", "Information", "critical"), ("EHR Application", "Software", "critical"),
                       ("Database Servers", "Hardware", "high"), ("Admin Credentials", "Access", "critical")],
        "cloud": [("Cloud Storage Buckets", "Service", "high"), ("API Services", "Software", "critical"),
                  ("IAM Configuration", "Access", "critical"), ("Monitoring Systems", "Service", "medium")],
        "general": [("Corporate Data", "Information", "high"), ("Business Applications", "Software", "high"),
                    ("Server Infrastructure", "Hardware", "high"), ("Email System", "Service", "medium")],
    }[template]
    out = []
    for n, (name, t, c) in enumerate(rows, 1):
        out.append({"id": f"D{n:03d}", "name": name, "type": t, "type_known": True, "owner": "DEMO", "classification": c,
                    "impact_override": None, "likelihood_override": None, "threat_filter": [],
                    "control_effectiveness": None, "_typekey": t.lower()})
    return out


def assess_risks(assets: List[Dict[str, Any]], template: str) -> List[Dict[str, Any]]:
    """Score every plausible asset x threat pair from the asset's own fields."""
    threats = THREAT_CATALOGS[template]
    risks = []
    for asset in assets:
        impact = asset["impact_override"] or CLASSIFICATION_CRITERIA[asset["classification"]]["impact"]
        cats = TYPE_CATEGORIES.get(asset["_typekey"])
        selected = []
        for t in threats:
            if asset["threat_filter"]:
                if t["id"].lower() in asset["threat_filter"] or t["name"].lower() in asset["threat_filter"]:
                    selected.append(t)
            elif cats is None or t["category"] in cats:
                selected.append(t)
        for t in selected:
            likelihood = asset["likelihood_override"] or t["likelihood"]
            score = calculate_risk_score(likelihood, impact)
            level = get_risk_level(score)
            risk = {
                "asset_id": asset["id"], "asset_name": asset["name"],
                "threat_id": t["id"], "threat_name": t["name"], "threat_category": t["category"],
                "likelihood": likelihood,
                "likelihood_source": "asset row" if asset["likelihood_override"] else f"{template} template default (heuristic)",
                "impact": impact,
                "impact_source": "asset row impact" if asset["impact_override"] else f"classification '{asset['classification']}'",
                "score": score, "level": level,
                "treatment": TREATMENT_OPTIONS[level],
                "fix": FIX_BY_CATEGORY.get(t["category"], "select Annex A controls for this threat"),
            }
            if asset["control_effectiveness"] is not None:
                risk["residual"] = calculate_residual_risk(risk, asset["control_effectiveness"])
            risks.append(risk)
    risks.sort(key=lambda r: (-r["score"], r["asset_id"], r["threat_id"]))
    for n, r in enumerate(risks, 1):
        r["id"] = f"R{n:03d}"
    return risks


def calculate_residual_risk(risk: Dict[str, Any], control_effectiveness: float) -> Dict[str, Any]:
    """Residual risk after controls, from the asset's own control_effectiveness."""
    residual_likelihood = max(1, round(risk["likelihood"] * (1 - control_effectiveness)))
    residual_score = calculate_risk_score(residual_likelihood, risk["impact"])
    return {"control_effectiveness": control_effectiveness, "residual_likelihood": residual_likelihood,
            "residual_score": residual_score, "residual_level": get_risk_level(residual_score)}


def collect_gaps(assets, risks):
    gaps = []
    for a in assets:
        if not a["owner"]:
            gaps.append({"asset": a["name"], "gap": "no owner",
                         "fix": f"assign an owner to {a['name']!r} in the owner column (Annex A 5.9)"})
        if not a["type_known"]:
            gaps.append({"asset": a["name"], "gap": f"type {a['type']!r} not recognised; all threats considered",
                         "fix": "use one of: " + ", ".join(sorted(TYPE_CATEGORIES))})
    return gaps


def build_report(scope, template, demo, source, assets, risks, gaps):
    counts = {k: 0 for k in CLASSIFICATION_CRITERIA}
    for r in risks:
        counts[r["level"]] += 1
    urgent = counts["critical"] + counts["high"]
    findings = urgent + len(gaps)
    verdict = "PASS: no critical/high risk and no data gaps" if findings == 0 else \
        f"FIX {findings} issue{'s' if findings != 1 else ''}: {counts['critical']} critical, {counts['high']} high risks, {len(gaps)} data gaps"
    nxt = []
    if counts["critical"]:
        top = next(r for r in risks if r["level"] == "critical")
        nxt.append(f"{top['asset_name']} / {top['threat_name']} (score {top['score']}): {top['fix']}")
    if gaps:
        nxt.append(gaps[0]["fix"])
    if counts["high"] and len(nxt) < 3:
        top = next(r for r in risks if r["level"] == "high")
        nxt.append(f"{top['asset_name']} / {top['threat_name']} (score {top['score']}): {top['fix']}")
    return {
        "verdict": verdict, "findings": findings, "demo": demo,
        "read": {"source": source, "assets": len(assets), "risks": len(risks)},
        "metadata": {"scope": scope, "template": template, "methodology": "ISO 27001 Clause 6.1.2 (likelihood x impact, 1-5 scales; thresholds are an internal heuristic)"},
        "summary": counts, "data_gaps": gaps, "assets": [{k: v for k, v in a.items() if not k.startswith("_")} for a in assets],
        "risks": risks, "next_actions": nxt[:3],
    }


def render(rep, fmt):
    if fmt == "json":
        return json.dumps(rep, indent=2)
    if fmt == "csv":
        lines = ["risk_id,asset,threat,likelihood,impact,score,level,treatment,fix"]
        for r in rep["risks"]:
            lines.append(",".join('"%s"' % str(x).replace('"', '""') for x in (
                r["id"], r["asset_name"], r["threat_name"], r["likelihood"], r["impact"], r["score"], r["level"], r["treatment"], r["fix"])))
        return "\n".join(lines)
    m = rep["metadata"]
    out = ["# Security Risk Assessment", ""]
    if rep["demo"]:
        out += ["**DEMO DATA - not your assets**", ""]
    out += [f"**Scope:** {m['scope']}  |  **Template:** {m['template']}  |  **Read:** {rep['read']['assets']} assets from {rep['read']['source']}",
            f"**Method:** {m['methodology']}", "", "## Summary", "", "| Level | Risks |", "|---|---|"]
    out += [f"| {k.capitalize()} | {v} |" for k, v in rep["summary"].items()]
    if rep["data_gaps"]:
        out += ["", "## Data gaps", ""] + [f"- {g['asset']}: {g['gap']}. Fix: {g['fix']}" for g in rep["data_gaps"]]
    out += ["", "## Risk register (top 20)", "", "| Risk | Asset | Threat | L | I | Score | Level | Fix |", "|---|---|---|---|---|---|---|---|"]
    for r in rep["risks"][:20]:
        out.append(f"| {r['id']} | {r['asset_name']} | {r['threat_name']} | {r['likelihood']} | {r['impact']} | {r['score']} | {r['level']} | {r['fix']} |")
    res = [r for r in rep["risks"] if "residual" in r]
    if res:
        out += ["", "## Residual risk (from control_effectiveness column)", ""]
        out += [f"- {r['id']} {r['asset_name']} / {r['threat_name']}: {r['score']} -> {r['residual']['residual_score']} ({r['residual']['residual_level']})" for r in res[:10]]
    if rep["next_actions"]:
        out += ["", "## Next actions", ""] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)]
    out += ["", rep["verdict"]]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description="Security Risk Assessment Tool - ISO 27001 Clause 6.1.2. Reads your asset CSV.")
    parser.add_argument("--scope", "-s", help="System or area assessed (default: the asset file name)")
    parser.add_argument("--template", "-t", choices=["general", "healthcare", "cloud"], default="general",
                        help="Threat catalog (default: general)")
    parser.add_argument("--assets", "-a", help="CSV asset inventory (id,name,type,owner,classification[,impact,likelihood,threats,control_effectiveness])")
    parser.add_argument("--demo", action="store_true", help="use built-in DEMO DATA instead of --assets")
    parser.add_argument("--output", "-o", help="Output file path (default: stdout)")
    parser.add_argument("--format", "-f", choices=["text", "markdown", "json", "csv"], default="text",
                        help="Output format (default: text; markdown is an alias)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()
    fmt = "json" if args.json else args.format
    try:
        if args.assets:
            assets = load_assets_from_csv(args.assets)
            source = args.assets
        elif args.demo:
            assets = demo_assets(args.scope or "demo", args.template)
            source = "built-in demo"
        else:
            raise InputError("no input: pass --assets assets.csv (or --demo for labelled sample data)")
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        sys.exit(2)
    scope = args.scope or (os.path.basename(args.assets) if args.assets else "demo")
    risks = assess_risks(assets, args.template)
    if not risks:
        print("BLOCKED: no threats matched any asset (check the threats column)", file=sys.stderr)
        sys.exit(2)
    rep = build_report(scope, args.template, bool(args.demo and not args.assets), source, assets, risks, collect_gaps(assets, risks))
    text = render(rep, fmt)
    if args.output:
        try:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(text)
        except OSError as e:
            print(f"BLOCKED: cannot write {args.output}: {e}", file=sys.stderr)
            sys.exit(2)
        print(f"Report saved to: {args.output}")
        print(rep["verdict"])
    else:
        print(text)
    sys.exit(1 if rep["findings"] else 0)


if __name__ == "__main__":
    main()
