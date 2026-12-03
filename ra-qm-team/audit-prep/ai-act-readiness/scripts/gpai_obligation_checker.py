#!/usr/bin/env python3
"""Check declared GPAI provider obligations (EU AI Act Articles 53 and 55).

Reads a model YAML file you fill in. Each obligation is true, false, a mapping
({complete: bool, notes: text}) or absent (reported as no evidence). Systemic-risk status
comes from the declared flag or the training compute you enter (Art. 51(2): 10^25 FLOP
presumption). The tool checks declarations; it does not inspect the model or documents.

Exit codes: 0 applicable obligations all complete (or GPAI rules not applicable);
1 obligations incomplete or status undeterminable; 2 unusable input.

Usage:
    python3 gpai_obligation_checker.py model.yaml
    python3 gpai_obligation_checker.py --model model.yaml --format json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from _yaml_lite import parse_yaml

# obligation -> (description, fix)
STANDARD = {
    "technical_documentation_annex_xi": ("Technical documentation per Annex XI (Art. 53(1)(a))",
        "Draft the Annex XI documentation (training process, evaluation, compute, energy) and keep it ready for the AI Office on request."),
    "training_data_summary_public": ("Public training data summary (Art. 53(1)(d))",
        "Publish the training content summary using the Commission template."),
    "copyright_policy": ("Copyright policy honouring text-and-data-mining opt-outs (Art. 53(1)(c))",
        "Write and publish a copyright policy that states how machine-readable opt-outs are detected and respected."),
    "information_to_downstream_providers": ("Information for downstream providers (Art. 53(1)(b))",
        "Prepare model documentation covering capabilities, limits and integration guidance for downstream providers."),
}
SYSTEMIC = {
    "model_evaluations_state_of_the_art": ("State-of-the-art model evaluations (Art. 55(1)(a))",
        "Run and file standardised evaluations including adversarial testing; record protocol and results."),
    "adversarial_testing": ("Adversarial testing / red-teaming (Art. 55(1)(a))",
        "Commission a red-team exercise on systemic-risk scenarios and file the report."),
    "systemic_risk_assessment": ("Systemic risk assessment and mitigation (Art. 55(1)(b))",
        "Write the Union-level systemic risk assessment with mitigations and owners."),
    "serious_incident_reporting": ("Serious incident reporting to the AI Office (Art. 55(1)(c))",
        "Define the incident process and the contact path to the AI Office; name an owner."),
    "cybersecurity_protection": ("Cybersecurity protection (Art. 55(1)(d))",
        "Document security controls for the model and its infrastructure."),
    "physical_security_protection": ("Physical security of model weights (Art. 55(1)(d))",
        "Document access control and storage protection for the weights."),
}
CODE = {
    "code_of_practice_signed": "Signed GPAI Code of Practice",
    "transparency_disclosures": "Transparency disclosures per Code of Practice",
    "copyright_chapter_compliance": "Copyright chapter compliance",
}
THRESHOLD = 1e25


def status_of(ev) -> tuple[str, str]:
    if ev is True:
        return "complete", "confirmed"
    if ev is False:
        return "missing", "declared false"
    if isinstance(ev, dict):
        notes = str(ev.get("notes") or "")
        if ev.get("complete") is True:
            return "complete", notes or "confirmed"
        return "partial", notes or "in progress"
    if ev is None:
        return "missing", "no evidence provided"
    return "missing", f"unrecognised value {ev!r} (expected true, false or mapping)"


def systemic_status(model: dict) -> tuple[str, str]:
    """Return (yes|no|unknown, reason)."""
    if model.get("declared_systemic_risk") is True:
        return "yes", "declared_systemic_risk: true"
    raw = model.get("training_compute_flops")
    if raw is None:
        return "unknown", "training_compute_flops not provided"
    try:
        val = float(raw)
    except (ValueError, TypeError):
        return "unknown", f"training_compute_flops: {raw!r} is not a number"
    if val >= THRESHOLD:
        return "yes", f"training_compute_flops: {raw} >= 1e25 (Art. 51(2) presumption)"
    return "no", f"training_compute_flops: {raw} < 1e25 (Commission can still designate a model)"


def evaluate(model: dict) -> dict:
    name = model.get("model_name") or "<unnamed>"
    gp = model.get("is_general_purpose")
    if gp is None:
        gp = model.get("declared_gpai")
    findings: list[dict] = []
    base = {"model_name": name, "is_gpai": bool(gp)}
    if gp is not True:
        return {**base, "applicable": False, "verdict": "PASS (GPAI obligations not applicable)",
                "systemic_risk": "n/a", "systemic_reason": "", "obligations": [], "code_of_practice": [],
                "findings": [], "next_actions": [],
                "note": "Declared not general-purpose. If you integrate another provider's GPAI model, "
                        "downstream-provider duties may apply; this tool does not check them."}
    sys_state, sys_reason = systemic_status(model)
    data = model.get("obligations") or {}
    if not isinstance(data, dict):
        data = {}
    rows = []
    groups = [("standard", STANDARD)] + ([("systemic", SYSTEMIC)] if sys_state == "yes" else [])
    for grp, table in groups:
        for key, (desc, fix) in table.items():
            st, notes = status_of(data.get(key))
            rows.append({"group": grp, "obligation": key, "description": desc, "status": st, "notes": notes})
            if st != "complete":
                findings.append({"issue": st, "input": f"obligations.{key}: {notes}", "fix": fix,
                                 "obligation": key})
    if sys_state == "unknown":
        findings.append({"issue": "undetermined", "obligation": "systemic_risk",
                         "input": sys_reason,
                         "fix": "Enter training_compute_flops as a number (e.g. 3.2e24), or set declared_systemic_risk: true/false after your own assessment."})
    code = []
    for key, desc in CODE.items():
        st, notes = status_of(data.get(key))
        if data.get(key) is None:
            st, notes = "undeclared", "not answered in the file"
        code.append({"item": key, "description": desc, "status": st, "notes": notes})
    nxt = [f"{f['input']} -> {f['fix']}" for f in
           sorted(findings, key=lambda f: (f["issue"] != "undetermined", f["obligation"] not in SYSTEMIC))[:3]]
    done = sum(1 for r in rows if r["status"] == "complete")
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}"
    return {**base, "applicable": True, "systemic_risk": sys_state, "systemic_reason": sys_reason,
            "read": {"obligations_checked": len(rows), "complete": done},
            "obligations": rows, "code_of_practice": code, "findings": findings,
            "next_actions": nxt, "verdict": verdict}


def render_text(r: dict) -> str:
    o = [f"# GPAI obligations: {r['model_name']}", ""]
    if not r["applicable"]:
        return "\n".join(o + [r["note"], "", r["verdict"]])
    o += [f"Systemic risk (Art. 55): {r['systemic_risk']} ({r['systemic_reason']})",
          f"Read: {r['read']['complete']}/{r['read']['obligations_checked']} obligations complete.", "",
          "| Obligation | Status | Notes |", "|---|---|---|"]
    for x in r["obligations"]:
        o.append(f"| {x['description']} | {x['status']} | {x['notes']} |")
    o += ["", "Code of Practice (voluntary, so unanswered items do not affect the verdict; "
          "adherence may support a presumption of conformity):"]
    for x in r["code_of_practice"]:
        o.append(f"- {x['description']}: {x['status']}")
    if r["findings"]:
        o += ["", "## Findings", ""]
        for f in r["findings"]:
            o += [f"- [{f['issue']}] `{f['input']}`", f"  Fix: {f['fix']}"]
        o += ["", "## Next actions", ""]
        o += [f"{i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    o += ["", r["verdict"] if r["verdict"] == "PASS" else
          f"{r['verdict']} (declared answers only; not legal advice)"]
    return "\n".join(o)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Check declared GPAI provider obligations (EU AI Act Art. 53/55).",
                                epilog="Exit: 0 clean, 1 findings, 2 unusable input.")
    p.add_argument("input", nargs="?", help="model YAML file")
    p.add_argument("--model", help="model YAML file (same as positional)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    return p.parse_args(argv)


def main() -> int:
    args = parse_args()
    path = args.model or args.input
    if not path:
        print("error: provide the model YAML file (positional or --model)", file=sys.stderr)
        return 2
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    doc = parse_yaml(text)
    if not doc:
        print(f"error: {path} is empty or not a YAML mapping", file=sys.stderr)
        return 2
    gp = doc.get("is_general_purpose")
    if gp is None:
        gp = doc.get("declared_gpai")
    if not isinstance(gp, bool):
        shown = "not declared" if gp is None else f"got {gp!r}"
        print(f"error: {path}: is_general_purpose must be true or false ({shown})", file=sys.stderr)
        return 2
    r = evaluate(doc)
    out = json.dumps(r, indent=2) if (args.json or args.format == "json") else render_text(r)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}")
    else:
        print(out)
    return 0 if r["verdict"].startswith("PASS") else 1


if __name__ == "__main__":
    sys.exit(main())
