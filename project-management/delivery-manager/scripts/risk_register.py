#!/usr/bin/env python3
"""Risk Register - Score delivery risks and check their mitigation.

Reads a risk register (probability 1-5 x impact 1-5, mitigation status, owner, actions) and
reports severity, the risks that need action, and a fix for each. Nothing is defaulted: a
risk with no probability, impact or status is a finding, not a score of 1.

The severity matrix and the residual-risk step are internal heuristics, not a published
standard: the matrix is the table below; residual risk assumes mitigation "In Progress" lowers
probability by 1 and "Complete" lowers probability by 2 and impact by 1.

Exit codes: 0 clean, 1 findings, 2 unusable input.

Usage:
    python risk_register.py risks.json
    python risk_register.py --risks risks.json --format json
    python risk_register.py --example
"""

import argparse
import json
import sys

STATUSES = ("Not Started", "In Progress", "Complete", "Accepted")
UNOWNED = ("", "unassigned", "tbd", "none", "unknown")


class InputError(Exception):
    """Unusable input: reported as one line, exit code 2."""


SEVERITY_MAP = {
    (4, 4): "Critical", (4, 5): "Critical", (5, 4): "Critical", (5, 5): "Critical",
    (3, 4): "High", (3, 5): "High", (4, 3): "High", (5, 3): "High",
    (3, 3): "High", (4, 2): "High", (5, 2): "High",
    (2, 4): "Medium", (2, 5): "Medium", (2, 3): "Medium",
    (3, 2): "Medium", (4, 1): "Medium", (5, 1): "Medium",
    (1, 4): "Medium", (1, 5): "Medium",
    (2, 2): "Low", (3, 1): "Low", (1, 3): "Low",
    (1, 1): "Low", (1, 2): "Low", (2, 1): "Low",
}

def load_data(path: str) -> dict:
    """Load risk data from a JSON file ('-' reads stdin)."""
    try:
        if path == "-":
            data = json.load(sys.stdin)
        else:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
    except OSError as exc:
        raise InputError(f"cannot read {path}: {exc.strerror or exc}")
    except ValueError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with a 'risks' list")
    risks = data.get("risks")
    if not isinstance(risks, list) or not risks:
        raise InputError("no 'risks' list in the file; nothing to score (run with --example to see the shape)")
    if not all(isinstance(r, dict) for r in risks):
        raise InputError("'risks' must be a list of objects")
    return data


def is_unowned(owner) -> bool:
    return not isinstance(owner, str) or owner.strip().lower() in UNOWNED


def is_rating(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= 5


def score_risk(risk: dict, index: int, findings: list):
    """Score one risk. Returns None (and adds a finding) when probability or impact is unusable."""
    rid = risk.get("id") or f"risks[{index}]"
    title = risk.get("title") or "(untitled)"
    p, i = risk.get("probability"), risk.get("impact")
    if not (is_rating(p) and is_rating(i)):
        findings.append({
            "risk": rid,
            "rule": "probability and impact must each be a whole number 1-5; the risk is not scored",
            "input": f"{rid} '{title}': probability = {json.dumps(p)}, impact = {json.dumps(i)}",
            "fix": f'Set "probability" and "impact" on {rid} to integers from 1 to 5.',
        })
        return None
    score = p * i
    severity = SEVERITY_MAP[(p, i)]

    mitigation = risk.get("mitigation") if isinstance(risk.get("mitigation"), dict) else {}
    status = mitigation.get("status")
    actions = mitigation.get("actions") if isinstance(mitigation.get("actions"), list) else []
    owner = mitigation.get("owner")
    high = severity in ("Critical", "High")
    quote = f"{rid} '{title}': P{p} x I{i} = {score} ({severity})"

    if status not in STATUSES:
        findings.append({
            "risk": rid, "severity": severity,
            "rule": f"mitigation status must be one of {', '.join(STATUSES)}",
            "input": f"{quote}, mitigation.status = {json.dumps(status)}",
            "fix": f'Set "mitigation": {{"status": ...}} on {rid} to one of {", ".join(STATUSES)}.',
        })
    elif high and status in ("Not Started", "Accepted"):
        findings.append({
            "risk": rid, "severity": severity,
            "rule": f"a {severity} risk needs active mitigation (In Progress or Complete)",
            "input": f"{quote}, mitigation.status = {status}",
            "fix": f"Start the first action on {rid} this week, or take it to the steering group for an explicit written acceptance with a named approver.",
        })
    if high and is_unowned(owner):
        findings.append({
            "risk": rid, "severity": severity,
            "rule": f"a {severity} risk needs a named mitigation owner",
            "input": f"{quote}, mitigation.owner = {json.dumps(owner)}",
            "fix": f'Set "mitigation.owner" on {rid} to the person who answers for it.',
        })
    if high and status in ("In Progress", "Complete") and not actions:
        findings.append({
            "risk": rid, "severity": severity,
            "rule": f"mitigation marked {status} but no actions are listed",
            "input": f"{quote}, mitigation.actions = []",
            "fix": f'List the concrete actions under "mitigation.actions" on {rid}, or change the status to Not Started.',
        })
    if high and not str(risk.get("trigger") or "").strip():
        findings.append({
            "risk": rid, "severity": severity,
            "rule": f"a {severity} risk needs a trigger, the event that tells you it is happening",
            "input": f"{quote}, trigger missing",
            "fix": f'Add a "trigger" to {rid}, for example the alert, date or message that means the risk has landed.',
        })

    # Residual risk: internal heuristic (see module docstring)
    rp, ri = p, i
    if status == "Complete":
        rp, ri = max(1, p - 2), max(1, i - 1)
    elif status == "In Progress":
        rp = max(1, p - 1)
    residual_severity = SEVERITY_MAP[(rp, ri)]
    if status == "Complete" and residual_severity in ("Critical", "High"):
        findings.append({
            "risk": rid, "severity": severity,
            "rule": "mitigation Complete but the heuristic residual risk is still High or Critical",
            "input": f"{quote}, residual P{rp} x I{ri} = {rp * ri} ({residual_severity})",
            "fix": f"Add a second mitigation for {rid} that lowers impact (a rollback or fallback), or record why the residual risk is accepted and by whom.",
        })

    return {
        "id": rid,
        "title": title,
        "category": risk.get("category"),
        "probability": p,
        "impact": i,
        "score": score,
        "severity": severity,
        "residual_score": rp * ri,
        "mitigation_status": status,
        "mitigation_owner": owner if not is_unowned(owner) else None,
        "mitigation_actions": actions,
        "description": risk.get("description", ""),
        "trigger": risk.get("trigger", ""),
    }


def analyze_risks(data: dict) -> dict:
    """Analyze all risks and produce the aggregate report."""
    project = data.get("project") or "(unnamed project)"
    risks = data["risks"]
    findings = []

    ids = {}
    for n, r in enumerate(risks, 1):
        rid = r.get("id")
        if rid:
            if rid in ids:
                findings.append({
                    "risk": rid,
                    "rule": "risk ids must be unique",
                    "input": f"risks[{n}] repeats id {rid!r} from risks[{ids[rid]}]",
                    "fix": f"Rename risks[{n}] to an unused id.",
                })
            else:
                ids[rid] = n

    scored = []
    for n, r in enumerate(risks, 1):
        sr = score_risk(r, n, findings)
        if sr:
            scored.append(sr)
    scored.sort(key=lambda x: x["score"], reverse=True)

    severity_counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for r in scored:
        severity_counts[r["severity"]] += 1
    mitigation_counts = {k: 0 for k in STATUSES}
    mitigation_counts["Missing"] = 0
    for r in scored:
        mitigation_counts[r["mitigation_status"] if r["mitigation_status"] in STATUSES else "Missing"] += 1

    if not scored:
        overall = "not classified"
    elif severity_counts["Critical"]:
        overall = "Critical"
    elif severity_counts["High"] > 2:
        overall = "High"
    elif severity_counts["High"]:
        overall = "Elevated"
    else:
        overall = "Normal"

    order = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3, None: 4}
    findings.sort(key=lambda f: order.get(f.get("severity"), 4))
    next_actions = [f["fix"] for f in findings[:3]]
    if findings:
        verdict = f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}: overall risk {overall}"
    else:
        verdict = f"PASS: overall risk {overall}, every High/Critical risk is owned, mitigated and has a trigger"
    return {
        "verdict": verdict,
        "project": project,
        "read": {"risks": len(risks), "scored": len(scored), "not_scored": len(risks) - len(scored)},
        "overall_risk_level": overall,
        "total_exposure": sum(r["score"] for r in scored) if scored else None,
        "residual_exposure_heuristic": sum(r["residual_score"] for r in scored) if scored else None,
        "severity_distribution": severity_counts,
        "mitigation_status": mitigation_counts,
        "risks": scored,
        "findings": findings,
        "next_actions": next_actions,
    }


def print_report(result: dict) -> None:
    """Print human-readable risk register report."""
    r = result["read"]
    print(f"Risk Register: {result['project']}")
    print(f"Read: {r['risks']} risks, {r['scored']} scored, {r['not_scored']} not scored")
    print("=" * 70)
    if result["total_exposure"] is None:
        print("Overall risk level: not classified (no risk could be scored)")
    else:
        print(f"Overall risk level: {result['overall_risk_level']}  |  Exposure {result['total_exposure']}, "
              f"residual {result['residual_exposure_heuristic']} (heuristic)")
    sd = result["severity_distribution"]
    print(f"Severity: Critical={sd['Critical']}, High={sd['High']}, Medium={sd['Medium']}, Low={sd['Low']}")
    print(f"\n  {'ID':<10} {'Title':<30} {'P':>2} {'I':>2} {'Score':>5} {'Severity':<9} {'Mitigation':<12} Owner")
    for x in result["risks"]:
        t = x["title"][:28] + ".." if len(x["title"]) > 30 else x["title"]
        print(f"  {x['id']:<10} {t:<30} {x['probability']:>2} {x['impact']:>2} {x['score']:>5} {x['severity']:<9} "
              f"{str(x['mitigation_status'] or 'MISSING'):<12} {x['mitigation_owner'] or 'MISSING'}")
    if result["findings"]:
        print("\nFindings:")
        for i, f in enumerate(result["findings"], 1):
            print(f"  {i}. {f['input']}")
            print(f"     Rule: {f['rule']}")
            print(f"     Fix:  {f['fix']}")
        print("\nNext actions (ranked by severity):")
        for i, a in enumerate(result["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{result['verdict']}")


def print_example() -> None:
    """Print example risk register JSON."""
    example = {
        "project": "Platform Migration",
        "risks": [
            {
                "id": "RISK-001",
                "title": "Database migration data loss",
                "category": "Technical",
                "description": "Complex schema migration may cause data corruption",
                "trigger": "Migration script fails during production execution",
                "probability": 3,
                "impact": 5,
                "mitigation": {
                    "status": "In Progress",
                    "owner": "Alice Chen",
                    "actions": ["Run migration on staging with production data copy", "Create rollback script"],
                },
            },
            {
                "id": "RISK-002",
                "title": "Key engineer leaves during migration",
                "category": "Resource",
                "description": "Single point of failure on legacy system knowledge",
                "trigger": "Resignation notice during critical phase",
                "probability": 2,
                "impact": 4,
                "mitigation": {
                    "status": "Not Started",
                    "owner": "Unassigned",
                    "actions": ["Document legacy system architecture", "Cross-train second engineer"],
                },
            },
            {
                "id": "RISK-003",
                "title": "Third-party API rate limit changes",
                "category": "External",
                "description": "Vendor may reduce API limits in next billing cycle",
                "trigger": "Vendor announcement or unexpected 429 errors",
                "probability": 2,
                "impact": 3,
                "mitigation": {
                    "status": "Complete",
                    "owner": "Bob Martinez",
                    "actions": ["Implemented request caching", "Added rate limit monitoring"],
                },
            },
        ],
    }
    print(json.dumps(example, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Score delivery risks and check their mitigation. Exit 0 clean, 1 findings, 2 unusable input."
    )
    parser.add_argument("input", nargs="?", help="Risk register JSON file ('-' for stdin); same as --risks")
    parser.add_argument("--risks", "--input", dest="risks", help="Risk register JSON file")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format (default: text)")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    parser.add_argument("--example", action="store_true", help="Print the input shape (not analysed) and exit")
    args = parser.parse_args()

    if args.example:
        print_example()
        return 0
    path = args.risks or args.input
    if not path:
        print("error: give a risk register JSON file (use --example to see the shape)", file=sys.stderr)
        return 2
    result = analyze_risks(load_data(path))
    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print_report(result)
    return 1 if result["findings"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(2)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
