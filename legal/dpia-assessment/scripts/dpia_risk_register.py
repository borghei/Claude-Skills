#!/usr/bin/env python3
"""
DPIA Risk Register

Keeps a DPIA risk register in a JSON file: add risks, record mitigations,
recompute residual risk, and check whether the residual risks call for
Art. 36 prior consultation. Scores use an internal 5x5 likelihood x severity
matrix (a heuristic, see references/risk_scoring_methodology.md); the
mitigation reductions are the assessor's own estimates, summed and floored at 1.

Usage:
    python3 dpia_risk_register.py init --output dpia_risks.json
    python3 dpia_risk_register.py add --register dpia_risks.json --description "Unauthorized access" \
        --rights-category right-to-privacy --likelihood 4 --severity 3
    python3 dpia_risk_register.py mitigate --register dpia_risks.json --risk-id 1 \
        --measure "RBAC" --likelihood-reduction 2 --severity-reduction 1
    python3 dpia_risk_register.py view --register dpia_risks.json
    python3 dpia_risk_register.py summary --register dpia_risks.json --format json
    python3 dpia_risk_register.py art36-check --register dpia_risks.json

Exit codes: 0 = done / no action needed, 1 = summary or art36-check found risks that need
action, 2 = unusable input (missing or corrupt register, value out of range, empty register).
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

VALID_RIGHTS_CATEGORIES: List[str] = [
    "right-to-privacy", "non-discrimination", "freedom-of-expression", "right-to-information",
    "right-to-not-be-subject-to-automated-decisions", "right-to-physical-safety"]
LEVELS = ["Low", "Medium", "High", "Very High"]
RISK_KEYS = ["id", "description", "likelihood", "severity", "score", "level",
             "residual_likelihood", "residual_severity", "residual_score", "residual_level"]


def fail(msg: str) -> None:
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def get_risk_level(score: int) -> str:
    """Internal 5x5 matrix bands (heuristic): 1-4 Low, 5-9 Medium, 10-15 High, 16-25 Very High."""
    if score <= 4:
        return "Low"
    if score <= 9:
        return "Medium"
    if score <= 15:
        return "High"
    return "Very High"


def clamp(value: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, value))


def need_range(name: str, value: int, lo: int, hi: int) -> int:
    if not lo <= value <= hi:
        fail(f"{name} must be {lo}-{hi}, got {value}")
    return value


def load_register(filepath: str) -> Dict[str, Any]:
    path = Path(filepath)
    if not path.is_file():
        fail(f"register file not found: {filepath} (create one with: init --output {filepath})")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
        fail(f"{filepath} is not a readable JSON register: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("risks"), list):
        fail(f"{filepath} has no 'risks' list; it is not a DPIA register")
    for i, r in enumerate(data["risks"], 1):
        if not isinstance(r, dict):
            fail(f"{filepath}: risk entry {i} is not an object")
        missing = [k for k in RISK_KEYS if k not in r]
        if missing:
            fail(f"{filepath}: risk entry {i} is missing {', '.join(missing)}")
        if r["level"] not in LEVELS or r["residual_level"] not in LEVELS:
            fail(f"{filepath}: risk #{r['id']} has an unknown level")
        r.setdefault("mitigations", [])
        r.setdefault("rights_category", "unknown")
    return data


def save_register(filepath: str, register: Dict[str, Any]) -> None:
    register["last_modified"] = datetime.now().isoformat()
    try:
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(register, f, indent=2)
    except OSError as e:
        fail(f"cannot write {filepath}: {e}")


def wants_json(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "json", False)) or getattr(args, "format", "text") == "json"


def cmd_init(args: argparse.Namespace) -> int:
    output = args.output or "dpia_risks.json"
    if Path(output).exists() and not args.force:
        fail(f"{output} already exists; pass --force to overwrite it")
    now = datetime.now().isoformat()
    save_register(output, {"dpia_title": "", "processing_activity": "", "controller": "",
                           "created": now, "last_modified": now, "risks": [], "next_id": 1})
    print(f"Register initialized: {output}\nNext: add --register {output} --description ... --rights-category ... --likelihood 1-5 --severity 1-5")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    if not args.description.strip():
        fail("description is empty")
    if args.rights_category not in VALID_RIGHTS_CATEGORIES:
        fail(f"unknown rights category '{args.rights_category}'; valid: {', '.join(VALID_RIGHTS_CATEGORIES)}")
    likelihood = need_range("likelihood", args.likelihood, 1, 5)
    severity = need_range("severity", args.severity, 1, 5)
    register = load_register(args.register)
    risk_id = max([r["id"] for r in register["risks"]] + [0]) + 1
    score = likelihood * severity
    level = get_risk_level(score)
    risk: Dict[str, Any] = {
        "id": risk_id, "description": args.description, "rights_category": args.rights_category,
        "likelihood": likelihood, "severity": severity, "score": score, "level": level, "mitigations": [],
        "residual_likelihood": likelihood, "residual_severity": severity, "residual_score": score,
        "residual_level": level, "added": datetime.now().isoformat()}
    register["risks"].append(risk)
    register["next_id"] = risk_id + 1
    save_register(args.register, register)
    if wants_json(args):
        print(json.dumps(risk, indent=2))
    else:
        print(f"Risk #{risk_id} added: {args.description}")
        print(f"  {likelihood} x {severity} = {score} ({level}); rights: {args.rights_category}")
        if level in ("High", "Very High"):
            print(f"  Next: mitigate --register {args.register} --risk-id {risk_id} --measure ... --likelihood-reduction N --severity-reduction N")
    return 0


def cmd_mitigate(args: argparse.Namespace) -> int:
    if not args.measure.strip():
        fail("measure is empty")
    lred = need_range("likelihood-reduction", args.likelihood_reduction, 0, 4)
    sred = need_range("severity-reduction", args.severity_reduction, 0, 4)
    if lred == 0 and sred == 0:
        fail("a mitigation must reduce likelihood or severity by at least 1")
    register = load_register(args.register)
    risk = next((r for r in register["risks"] if r["id"] == args.risk_id), None)
    if risk is None:
        fail(f"risk #{args.risk_id} not found; ids present: {', '.join(str(r['id']) for r in register['risks']) or 'none'}")
    risk["mitigations"].append({"measure": args.measure, "likelihood_reduction": lred,
                                "severity_reduction": sred, "added": datetime.now().isoformat()})
    risk["residual_likelihood"] = clamp(risk["likelihood"] - sum(m["likelihood_reduction"] for m in risk["mitigations"]), 1, 5)
    risk["residual_severity"] = clamp(risk["severity"] - sum(m["severity_reduction"] for m in risk["mitigations"]), 1, 5)
    risk["residual_score"] = risk["residual_likelihood"] * risk["residual_severity"]
    risk["residual_level"] = get_risk_level(risk["residual_score"])
    save_register(args.register, register)
    if wants_json(args):
        print(json.dumps(risk, indent=2))
    else:
        print(f"Mitigation recorded on risk #{risk['id']}: {args.measure}")
        print(f"  Inherent: {risk['score']} ({risk['level']})  ->  residual: {risk['residual_score']} ({risk['residual_level']})")
    return 0


def risks_table(risks: List[Dict[str, Any]]) -> str:
    rows = ["| ID | Description | Rights | L x S | Score | Level | Mitigations | Residual | Residual level |",
            "|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(risks, key=lambda r: (-r["residual_score"], r["id"])):
        rows.append(f"| {r['id']} | {r['description'].replace('|', '/')} | {r['rights_category']} | "
                    f"{r['likelihood']}x{r['severity']} | {r['score']} | {r['level']} | {len(r['mitigations'])} | "
                    f"{r['residual_score']} | {r['residual_level']} |")
    return "\n".join(rows)


def cmd_view(args: argparse.Namespace) -> int:
    register = load_register(args.register)
    if wants_json(args):
        print(json.dumps(register, indent=2))
        return 0
    risks = register["risks"]
    print(f"Register {args.register}: {len(risks)} risk(s) read")
    if not risks:
        print("No risks recorded yet.")
        return 0
    print(risks_table(risks))
    return 0


def analyse(register: Dict[str, Any]) -> Dict[str, Any]:
    risks = register["risks"]
    if not risks:
        fail("the register has no risks; a DPIA without identified risks is not assessable (use add)")
    very_high = [r for r in risks if r["residual_level"] == "Very High"]
    high = [r for r in risks if r["residual_level"] == "High"]
    unmitigated = [r for r in risks if r["level"] in ("High", "Very High") and not r["mitigations"]]
    findings: List[Dict[str, Any]] = []
    for r in very_high:
        findings.append({"risk_id": r["id"], "input": f"#{r['id']} \"{r['description']}\" residual {r['residual_score']} ({r['residual_level']})",
                         "rule": "residual score 16-25 (internal matrix) = Art. 36 prior consultation",
                         "fix": f"Add mitigations that bring #{r['id']} below 16, or prepare the Art. 36 consultation file before processing starts."})
    for r in high:
        findings.append({"risk_id": r["id"], "input": f"#{r['id']} \"{r['description']}\" residual {r['residual_score']} ({r['residual_level']})",
                         "rule": "residual score 10-15 (internal matrix): extra mitigation or documented acceptance by the DPO; consultation is a judgment call",
                         "fix": f"Add a mitigation (mitigate --risk-id {r['id']}) or record why the residual risk is accepted and who accepted it."})
    for r in unmitigated:
        if r["residual_level"] in ("High", "Very High"):
            continue
        findings.append({"risk_id": r["id"], "input": f"#{r['id']} \"{r['description']}\" inherent {r['score']} ({r['level']}), no mitigation",
                         "rule": "High or Very High inherent risk with no recorded mitigation", "fix": f"Record the measure that was applied: mitigate --risk-id {r['id']}."})
    mitigated = sum(1 for r in risks if r["mitigations"])
    return {"risks": risks, "very_high": very_high, "high": high, "findings": findings, "mitigated": mitigated}


def distribution(risks: List[Dict[str, Any]], key: str) -> Dict[str, int]:
    d = {lv: 0 for lv in LEVELS}
    for r in risks:
        d[r[key]] += 1
    return d


def cmd_summary(args: argparse.Namespace) -> int:
    register = load_register(args.register)
    a = analyse(register)
    risks = a["risks"]
    total = len(risks)
    art36 = bool(a["very_high"])
    actions: List[str] = []
    if art36:
        actions.append("Prepare Art. 36 prior consultation (SA advice due within 8 weeks, extendable by 6) or redesign until residual risk drops below 16.")
    if a["high"]:
        actions.append("Mitigate or document acceptance for the High residual risks: " + ", ".join(f"#{r['id']}" for r in a["high"]) + ".")
    if a["findings"] and len(actions) < 3 and any("no mitigation" in f["input"] for f in a["findings"]):
        actions.append("Record the mitigations already applied to the unmitigated High risks.")
    summary = {"verdict": "FIX" if a["findings"] else "PASS", "read": {"risks": total, "register": args.register},
               "total_risks": total, "mitigated_count": a["mitigated"],
               "mitigated_percentage": round(100 * a["mitigated"] / total, 1),
               "original_distribution": distribution(risks, "level"),
               "residual_distribution": distribution(risks, "residual_level"),
               "art36_consultation_indicated": art36, "findings": a["findings"],
               "next_actions": actions[:3], "register_markdown": risks_table(risks)}
    if wants_json(args):
        print(json.dumps(summary, indent=2))
    else:
        print(f"{'FIX ' + str(len(a['findings'])) + ' issue(s)' if a['findings'] else 'PASS'}")
        print(f"Read: {total} risk(s) from {args.register}; {a['mitigated']} with mitigations ({summary['mitigated_percentage']}%)")
        for label, key in (("Inherent", "original_distribution"), ("Residual", "residual_distribution")):
            print(f"{label}: " + ", ".join(f"{lv} {summary[key][lv]}" for lv in reversed(LEVELS)))
        print(f"Art. 36 consultation: {'INDICATED' if art36 else 'not indicated'} (internal matrix, see references)")
        for f in a["findings"]:
            print(f"- {f['input']}\n    rule: {f['rule']}\n    fix: {f['fix']}")
        if actions:
            print("Next actions:")
            for i, x in enumerate(actions[:3], 1):
                print(f"  {i}. {x}")
        print("\nPaste-ready register:\n" + summary["register_markdown"])
    return 1 if a["findings"] else 0


def cmd_art36(args: argparse.Namespace) -> int:
    register = load_register(args.register)
    a = analyse(register)
    if a["very_high"]:
        rec = "CONSULTATION INDICATED: consult the supervisory authority before processing begins (Art. 36(1)); advice is due within 8 weeks, extendable by 6 (Art. 36(2))."
    elif a["high"]:
        rec = "NOT STRICTLY INDICATED: High residual risk remains; the DPO should decide, and record, whether to consult voluntarily."
    else:
        rec = "NOT INDICATED: every residual risk is Medium or Low."
    result = {"art36_indicated": bool(a["very_high"]), "very_high_count": len(a["very_high"]),
              "high_count": len(a["high"]), "read": {"risks": len(a["risks"]), "register": args.register},
              "very_high_risks": [{"id": r["id"], "description": r["description"], "residual_score": r["residual_score"]} for r in a["very_high"]],
              "recommendation": rec}
    if wants_json(args):
        print(json.dumps(result, indent=2))
    else:
        print("Art. 36 consultation: " + rec)
        print(f"Read: {len(a['risks'])} risk(s) from {args.register}")
        for r in a["very_high"]:
            print(f"- #{r['id']} \"{r['description']}\" residual {r['residual_score']}\n    fix: add mitigations that bring it below 16, or file the consultation")
    return 1 if (a["very_high"] or a["high"]) else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="DPIA risk register")
    sub = parser.add_subparsers(dest="command")

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--format", choices=["text", "json"], default="text")
        p.add_argument("--json", action="store_true", help="alias for --format json")

    p = sub.add_parser("init", help="create an empty register")
    p.add_argument("--output", help="register file to create (default dpia_risks.json)")
    p.add_argument("--force", action="store_true", help="overwrite an existing file")
    p = sub.add_parser("add", help="add a risk")
    p.add_argument("--register", required=True); p.add_argument("--description", required=True)
    p.add_argument("--rights-category", required=True, help=", ".join(VALID_RIGHTS_CATEGORIES))
    p.add_argument("--likelihood", type=int, required=True, help="1-5"); p.add_argument("--severity", type=int, required=True, help="1-5")
    common(p)
    p = sub.add_parser("mitigate", help="record a mitigation on a risk")
    p.add_argument("--register", required=True); p.add_argument("--risk-id", type=int, required=True)
    p.add_argument("--measure", required=True)
    p.add_argument("--likelihood-reduction", type=int, required=True, help="0-4")
    p.add_argument("--severity-reduction", type=int, required=True, help="0-4")
    common(p)
    for name, h in (("view", "table of risks"), ("summary", "residual-risk summary and findings"),
                    ("art36-check", "Art. 36 consultation check")):
        p = sub.add_parser(name, help=h)
        p.add_argument("--register", required=True)
        common(p)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(2)
    handlers = {"init": cmd_init, "add": cmd_add, "mitigate": cmd_mitigate, "view": cmd_view,
                "summary": cmd_summary, "art36-check": cmd_art36}
    sys.exit(handlers[args.command](args))


if __name__ == "__main__":
    main()
