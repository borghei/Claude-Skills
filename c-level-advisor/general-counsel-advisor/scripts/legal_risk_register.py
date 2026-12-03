#!/usr/bin/env python3
"""
legal_risk_register.py - build and prioritize a legal risk register.

Reads a JSON of risk entries, scores exposure = severity x likelihood, adjusts for
velocity, detection and mitigation (internal heuristic, not a market standard),
and reports findings with a fix per finding plus the ranked register.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 scripts/legal_risk_register.py assets/sample_risks.json
    python3 scripts/legal_risk_register.py --input risks.json --format json --top-n 10

Input: {"as_of": "YYYY-MM-DD", "org_name": "...", "risks": [{
  "id", "title", "category" (commercial|regulatory|privacy|security|ip|employment|
  corporate|litigation), "description", "severity" 1-5, "likelihood" 1-5,
  "velocity" 1-3 (optional), "detection" 1-3 (optional), "mitigation_strength" 0-5,
  "current_controls": [...], "owner_hint" (optional)}]}
"""
from __future__ import annotations

import argparse
import math
import sys
from typing import Any

from gc_common import (InputError, add_common_args, as_int, finding, finish, load_object,
                       next_actions, render_findings, resolve_args)

VALID_CATEGORIES = {"commercial", "regulatory", "privacy", "security", "ip",
                    "employment", "corporate", "litigation"}
CATEGORY_OWNERS = {
    "commercial": "Commercial counsel", "regulatory": "Regulatory counsel + sector lead",
    "privacy": "DPO + Privacy counsel", "security": "CISO + Security counsel",
    "ip": "IP counsel + outside IP firm", "employment": "Employment counsel + CHRO",
    "corporate": "Corporate counsel + CFO", "litigation": "Litigation counsel + GC",
}
# Internal heuristics (no external source): band cut-offs and multipliers.
HIGH_CUT, CRIT_CUT, MED_CUT = 12.0, 18.0, 6.0
VEL = {1: 0.85, 2: 1.0, 3: 1.2}
DET = {1: 1.2, 2: 1.0, 3: 0.85}


def band_for(adj: float) -> tuple[str, int]:
    if adj >= CRIT_CUT:
        return "critical", 1
    if adj >= HIGH_CUT:
        return "high", 3
    if adj >= MED_CUT:
        return "medium", 6
    return "low", 12


def build(raw: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    unparsed: list[dict[str, str]] = []
    risks: list[dict[str, Any]] = []
    for i, r in enumerate(raw["risks"], 1):
        rid = str(r.get("id") or f"row {i}")
        sev, lik = as_int(r.get("severity"), 1, 5), as_int(r.get("likelihood"), 1, 5)
        if sev is None or lik is None:
            bad = f"severity={r.get('severity')!r}, likelihood={r.get('likelihood')!r}"
            unparsed.append({"id": rid, "reason": f"severity and likelihood must be integers 1-5 ({bad})"})
            findings.append(finding("risk cannot be scored", f"{rid}: {bad}",
                                    "severity and likelihood are required integers 1-5",
                                    f"set severity and likelihood on {rid}", "high", rid))
            continue
        cat = str(r.get("category") or "").lower()
        if cat not in VALID_CATEGORIES:
            findings.append(finding("unknown category", f"{rid}: category={r.get('category')!r}",
                                    "one of " + "|".join(sorted(VALID_CATEGORIES)),
                                    f"set {rid} category to one of the listed values (not silently defaulted)",
                                    "medium", rid))
            cat = "uncategorised"
        vel = as_int(r.get("velocity"), 1, 3) or 2
        det = as_int(r.get("detection"), 1, 3) or 2
        mit = as_int(r.get("mitigation_strength"), 0, 5)
        controls = [str(c) for c in (r.get("current_controls") or []) if c]
        if mit is None:
            mit = 0
            findings.append(finding("mitigation_strength missing or not 0-5",
                                    f"{rid}: mitigation_strength={r.get('mitigation_strength')!r}",
                                    "integer 0-5; treated as 0 (no credit) until set",
                                    f"rate the controls on {rid} 0-5", "medium", rid))
        exposure = sev * lik
        base = exposure * VEL[vel] * DET[det]
        adj = round(base * (1 - mit / 10), 2)
        band, cadence = band_for(adj)
        if mit > 0 and not controls:
            findings.append(finding("mitigation credit without a named control",
                                    f"{rid}: mitigation_strength={mit}, current_controls=[]",
                                    "any mitigation > 0 must list at least one control",
                                    f"list the control(s) behind the rating on {rid}, or set mitigation_strength to 0",
                                    "medium", rid))
        if band in ("critical", "high"):
            need = next((m for m in range(mit, 6) if base * (1 - m / 10) < HIGH_CUT), None)
            if need is None:
                fix = (f"mitigation alone cannot bring {rid} below {HIGH_CUT:g}; reduce likelihood or "
                       f"severity (avoid, insure, transfer) and escalate to the GC")
            elif need == mit:
                fix = f"review {rid} every {cadence} month(s) with the named owner"
            else:
                fix = (f"add controls that raise mitigation_strength from {mit} to {need}; "
                       f"that brings adjusted exposure under {HIGH_CUT:g}")
            findings.append(finding(f"{band} risk",
                                    f"{rid} \"{r.get('title', '')}\": severity {sev} x likelihood {lik}, "
                                    f"adjusted {adj}, mitigation {mit}",
                                    f"adjusted exposure >= {HIGH_CUT:g} is high, >= {CRIT_CUT:g} critical "
                                    f"(internal heuristic)", fix,
                                    "critical" if band == "critical" else "high", rid))
        risks.append({
            "id": rid, "title": str(r.get("title", "")), "category": cat,
            "description": str(r.get("description", "")), "severity": sev, "likelihood": lik,
            "velocity": vel, "detection": det, "mitigation_strength": mit,
            "exposure": exposure, "adjusted_exposure": adj, "priority_band": band,
            "review_cadence_months": cadence, "current_controls": controls,
            "suggested_owner": str(r.get("owner_hint") or CATEGORY_OWNERS.get(cat, "GC")),
        })
    risks.sort(key=lambda x: x["adjusted_exposure"], reverse=True)
    bands = {b: sum(1 for r in risks if r["priority_band"] == b) for b in ("critical", "high", "medium", "low")}
    return {"as_of": str(raw.get("as_of", "")), "org_name": str(raw.get("org_name", "")),
            "read": {"risks_in_file": len(raw["risks"]), "scored": len(risks), "unparsed": unparsed},
            "band_counts": bands, "findings": findings, "next_actions": next_actions(findings),
            "risks": risks,
            "method": "adjusted = severity x likelihood x velocity x detection x (1 - mitigation/10); "
                      "multipliers and band cut-offs are internal heuristics"}


def render_text(rep: dict[str, Any], top_n: int | None) -> str:
    f = rep["findings"]
    b = rep["band_counts"]
    verdict = (f"FIX {len(f)} issue(s)" if f else "PASS: no findings")
    L = [f"Legal risk register - {rep['org_name'] or '(unnamed)'} (as of {rep['as_of'] or 'n/a'})",
         f"Read: {rep['read']['scored']} of {rep['read']['risks_in_file']} risks scored; "
         f"{len(rep['read']['unparsed'])} could not be parsed",
         f"Bands: critical {b['critical']} | high {b['high']} | medium {b['medium']} | low {b['low']}",
         f"VERDICT: {verdict}", ""]
    if f:
        L += ["Findings", *render_findings(f), ""]
        L += ["Next actions"] + [f"{i}. {a}" for i, a in enumerate(rep["next_actions"], 1)] + [""]
    rows = rep["risks"][:top_n] if top_n else rep["risks"]
    L += ["Register (ranked by adjusted exposure)", "",
          "| ID | Title | Category | Sev | Lik | Mit | Adj | Band | Owner | Review |",
          "|----|-------|----------|-----|-----|-----|-----|------|-------|--------|"]
    for r in rows:
        L.append(f"| {r['id']} | {r['title']} | {r['category']} | {r['severity']} | {r['likelihood']} | "
                 f"{r['mitigation_strength']} | {r['adjusted_exposure']} | {r['priority_band']} | "
                 f"{r['suggested_owner']} | {r['review_cadence_months']}mo |")
    L += ["", "Method: " + rep["method"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_common_args(p, "JSON file with a 'risks' array")
    p.add_argument("--top-n", type=int, help="limit the register table to the top N risks")
    args = p.parse_args()
    path, fmt = resolve_args(args)
    try:
        if not path:
            raise InputError("no input given (pass a JSON file or --input FILE)")
        raw = load_object(path, "risks")
        rep = build(raw)
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    if rep["read"]["scored"] == 0:
        print("error: no risk could be scored (severity and likelihood 1-5 required)", file=sys.stderr)
        return 2
    if args.top_n:
        rep["risks"] = rep["risks"][:args.top_n]
    return finish(fmt, rep, render_text(rep, args.top_n), args.output)


if __name__ == "__main__":
    sys.exit(main())
