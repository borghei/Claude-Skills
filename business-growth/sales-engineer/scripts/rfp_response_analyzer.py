#!/usr/bin/env python3
"""RFP/RFI Response Analyzer - score coverage, list gaps, recommend bid/no-bid.

Reads a JSON file of requirements, each with a priority and a coverage status.
Requirements whose status or priority cannot be read are reported and left out
of the score; they are never scored as zero.

Exit codes: 0 BID with no must-have gaps, 1 findings, 2 unusable input.

Usage:
    python3 rfp_response_analyzer.py rfp_data.json
    python3 rfp_response_analyzer.py rfp_data.json --format json
"""

import argparse
import json
import math
import sys
from typing import Any

from se_common import block, load_json_object, top3

# Internal heuristics (not an external benchmark). Adjust to your bid policy.
COVERAGE_SCORES: dict[str, float] = {"full": 1.0, "partial": 0.5, "planned": 0.25, "gap": 0.0}
PRIORITY_WEIGHTS: dict[str, float] = {"must-have": 3.0, "should-have": 2.0, "nice-to-have": 1.0}
BID_THRESHOLD = 0.70
CONDITIONAL_THRESHOLD = 0.50
MAX_MUST_HAVE_GAPS_FOR_BID = 3
RESPONSE_LABEL = {"full": "Compliant", "partial": "Partially compliant",
                  "planned": "Roadmap", "gap": "Non-compliant"}


def safe_divide(n: float, d: float, default: float = 0.0) -> float:
    return default if d == 0 else n / d


def load_rfp_data(path: str) -> dict[str, Any]:
    data = load_json_object(path)
    reqs = data.get("requirements")
    if not isinstance(reqs, list) or not reqs:
        block("'requirements' must be a non-empty array")
    return data


def analyze_requirement(req: Any, index: int) -> dict[str, Any]:
    """Return an analyzed requirement, or one with an 'unparsed' reason."""
    if not isinstance(req, dict):
        return {"id": f"#{index}", "unparsed": f"entry is {type(req).__name__}, not an object",
                "requirement": str(req)[:80]}
    rid = str(req.get("id") or f"#{index}")
    text = str(req.get("requirement") or "").strip()
    status = str(req.get("coverage_status", "")).strip().lower()
    priority = str(req.get("priority", "")).strip().lower()
    base = {"id": rid, "requirement": text or "(no requirement text)",
            "category": str(req.get("category") or "Uncategorized")}
    if not text:
        base["unparsed"] = "'requirement' text is missing or empty"
        return base
    if status not in COVERAGE_SCORES:
        base["unparsed"] = (f"coverage_status {req.get('coverage_status')!r} is not one of "
                            f"{'/'.join(COVERAGE_SCORES)}")
        return base
    if priority not in PRIORITY_WEIGHTS:
        base["unparsed"] = (f"priority {req.get('priority')!r} is not one of "
                            f"{'/'.join(PRIORITY_WEIGHTS)}")
        return base
    effort = req.get("effort_hours")
    effort_ok = (isinstance(effort, (int, float)) and not isinstance(effort, bool)
                 and math.isfinite(effort) and effort >= 0)
    effort_bad = effort is not None and not effort_ok
    score = COVERAGE_SCORES[status]
    weight = PRIORITY_WEIGHTS[priority]
    base.update({
        "priority": priority, "coverage_status": status, "coverage_score": score,
        "weight": weight, "weighted_score": score * weight, "max_weighted": weight,
        "effort_hours": effort if effort_ok else None,
        "effort_invalid": repr(effort) if effort_bad else None,
        "notes": str(req.get("notes") or ""), "mitigation": str(req.get("mitigation") or ""),
    })
    return base


def _fix_for(r: dict[str, Any]) -> str:
    if r["mitigation"]:
        return r["mitigation"]
    rid, st, eff = r["id"], r["coverage_status"], r["effort_hours"]
    est = f" (input estimate: {eff}h)" if eff else " (no effort_hours given: get a build estimate)"
    if st == "gap":
        if r["priority"] == "must-have":
            return (f"{rid}: answer 'Non-compliant' with a named alternative, a partner, or a build "
                    f"commitment{est}; or ask the buyer in the Q&A window whether it is waivable.")
        return f"{rid}: answer 'Non-compliant', state the workaround in one sentence{est}."
    if st == "planned":
        return (f"{rid}: get a dated release commitment from product and quote it; "
                f"until then answer 'Roadmap' with an interim workaround{est}.")
    return (f"{rid}: state exactly which part is not met and the configuration that covers the rest; "
            f"answer 'Partially compliant'{est}.")


def generate_gap_analysis(reqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    gaps = []
    for r in reqs:
        if r["coverage_status"] == "full":
            continue
        sev = {"must-have": "critical", "should-have": "high"}.get(r["priority"], "low")
        gaps.append({
            "id": r["id"], "requirement": r["requirement"], "category": r["category"],
            "priority": r["priority"], "coverage_status": r["coverage_status"], "severity": sev,
            "effort_hours": r["effort_hours"],
            "rule": f"{r['priority']} requirement scored {r['coverage_status']} "
                    f"({COVERAGE_SCORES[r['coverage_status']]:.0%} credit, weight {r['weight']:g}x)",
            "fix": _fix_for(r),
        })
    gaps.sort(key=lambda g: {"critical": 0, "high": 1, "low": 2}[g["severity"]])
    return gaps


def compute_category_scores(reqs: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    cats: dict[str, dict[str, Any]] = {}
    for r in reqs:
        c = cats.setdefault(r["category"], {"w": 0.0, "m": 0.0, "n": 0, "full": 0, "partial": 0,
                                            "planned": 0, "gap": 0, "effort": 0})
        c["w"] += r["weighted_score"]
        c["m"] += r["max_weighted"]
        c["n"] += 1
        c[r["coverage_status"]] += 1
        c["effort"] += r["effort_hours"] or 0
    return {k: {"coverage_percentage": round(safe_divide(v["w"], v["m"]) * 100, 1),
                "requirements_count": v["n"], "full": v["full"], "partial": v["partial"],
                "planned": v["planned"], "gap": v["gap"], "effort_hours": v["effort"]}
            for k, v in cats.items()}


def determine_bid_recommendation(coverage_pct: float, must_gaps: int, strategic: str) -> dict[str, Any]:
    ratio = coverage_pct / 100.0
    reasons: list[str] = []
    if must_gaps > MAX_MUST_HAVE_GAPS_FOR_BID:
        decision = "NO-BID"
        reasons.append(f"{must_gaps} must-have gaps exceed the maximum of {MAX_MUST_HAVE_GAPS_FOR_BID}")
        if ratio < CONDITIONAL_THRESHOLD:
            reasons.append(f"coverage {coverage_pct:.1f}% is below {CONDITIONAL_THRESHOLD:.0%}")
    elif ratio >= BID_THRESHOLD:
        decision = "BID"
        reasons.append(f"coverage {coverage_pct:.1f}% meets the {BID_THRESHOLD:.0%} threshold")
        if must_gaps:
            reasons.append(f"{must_gaps} must-have gap(s) need a written answer (max {MAX_MUST_HAVE_GAPS_FOR_BID})")
    elif ratio >= CONDITIONAL_THRESHOLD:
        decision = "CONDITIONAL BID"
        reasons.append(f"coverage {coverage_pct:.1f}% is between {CONDITIONAL_THRESHOLD:.0%} and {BID_THRESHOLD:.0%}")
        if strategic == "low":
            decision = "NO-BID"
            reasons.append("strategic_value is low, which does not justify a conditional bid")
        elif strategic == "high":
            reasons.append("strategic_value is high, which supports pursuing despite the gaps")
    else:
        decision = "NO-BID"
        reasons.append(f"coverage {coverage_pct:.1f}% is below {CONDITIONAL_THRESHOLD:.0%}")
    return {"decision": decision, "overall_coverage_percentage": round(coverage_pct, 1),
            "must_have_gaps": must_gaps, "strategic_value": strategic, "reasons": reasons,
            "basis": "internal heuristic thresholds, not an external benchmark"}


def generate_risk_assessment(reqs: list[dict[str, Any]], gaps: list[dict[str, Any]]) -> list[dict[str, str]]:
    risks = []
    crit = [g for g in gaps if g["severity"] == "critical"]
    if crit:
        risks.append({"risk": "Must-have requirements not fully met", "impact": "high",
                      "description": f"{len(crit)} must-have requirement(s): "
                                     + ", ".join(g["id"] for g in crit),
                      "mitigation": "Resolve each with the fix listed in the gap analysis before submitting."})
    open_effort = sum(r["effort_hours"] or 0 for r in reqs if r["coverage_status"] != "full")
    if open_effort > 80:
        risks.append({"risk": "Customization effort", "impact": "high" if open_effort > 200 else "medium",
                      "description": f"{open_effort}h estimated across non-full requirements "
                                     "(thresholds 80h / 200h are heuristics)",
                      "mitigation": "Confirm engineering capacity against the delivery date before committing."})
    planned = [r["id"] for r in reqs if r["coverage_status"] == "planned"]
    if len(planned) > 3:
        risks.append({"risk": "Roadmap dependency", "impact": "medium",
                      "description": f"{len(planned)} requirements rely on unreleased features: " + ", ".join(planned),
                      "mitigation": "Get dated commitments from product; put them in the contract language."})
    return risks


def analyze_rfp(data: dict[str, Any]) -> dict[str, Any]:
    strategic = str(data.get("strategic_value", "")).strip().lower()
    strategic_given = strategic in ("high", "medium", "low")
    strategic_raw = data.get("strategic_value")
    strategic_bad = strategic_raw not in (None, "") and not strategic_given
    info = {"rfp_name": data.get("rfp_name") or "Not specified",
            "customer": data.get("customer") or "Not specified",
            "due_date": data.get("due_date") or "Not specified",
            "deal_value": data.get("deal_value") or "Not specified",
            "strategic_value": strategic if strategic_given else (
                f"invalid {strategic_raw!r} (treated as medium)" if strategic_bad
                else "not specified (treated as medium)")}
    parsed_all = [analyze_requirement(r, i + 1) for i, r in enumerate(data["requirements"])]
    unparsed = [r for r in parsed_all if "unparsed" in r]
    reqs = [r for r in parsed_all if "unparsed" not in r]
    if not reqs:
        block("no requirement has a readable coverage_status and priority "
              f"({len(unparsed)} unreadable); nothing to score")
    total_w = sum(r["weighted_score"] for r in reqs)
    total_m = sum(r["max_weighted"] for r in reqs)
    coverage = safe_divide(total_w, total_m) * 100
    cnt = {s: sum(1 for r in reqs if r["coverage_status"] == s) for s in COVERAGE_SCORES}
    must_gaps = sum(1 for r in reqs if r["priority"] == "must-have" and r["coverage_status"] == "gap")
    gaps = generate_gap_analysis(reqs)
    bid = determine_bid_recommendation(coverage, must_gaps, strategic if strategic_given else "medium")
    no_effort = [r["id"] for r in reqs if r["coverage_status"] != "full" and r["effort_hours"] is None]
    effort_total = sum(r["effort_hours"] or 0 for r in reqs)
    effort_open = sum(r["effort_hours"] or 0 for r in reqs if r["coverage_status"] != "full")

    findings: list[dict[str, Any]] = []
    for u in unparsed:
        findings.append({"rule": "unreadable requirement", "quote": f"{u['id']}: {u['requirement']}",
                         "detail": u["unparsed"], "severity": "critical",
                         "fix": f"Correct the fields on {u['id']} in the input; it is excluded from the score until then."})
    for g in gaps:
        if g["severity"] == "critical" and g["coverage_status"] in ("gap", "planned"):
            findings.append({"rule": g["rule"], "quote": f"{g['id']}: {g['requirement']}",
                             "detail": f"status {g['coverage_status']}", "severity": "critical", "fix": g["fix"]})
    if bid["decision"] != "BID":
        findings.append({"rule": f"bid threshold ({BID_THRESHOLD:.0%} coverage, max {MAX_MUST_HAVE_GAPS_FOR_BID} must-have gaps)",
                         "quote": f"overall coverage {coverage:.1f}%, {must_gaps} must-have gap(s)",
                         "detail": bid["decision"], "severity": "high",
                         "fix": "; ".join(bid["reasons"])})
    if strategic_bad:
        findings.append({"rule": "strategic_value must be high, medium or low",
                         "quote": f"strategic_value: {strategic_raw!r}",
                         "detail": "treated as medium for the bid decision", "severity": "high",
                         "fix": "Set strategic_value to 'high', 'medium' or 'low' (low turns a conditional bid into no-bid)."})
    for r in reqs:
        if r["effort_invalid"]:
            findings.append({"rule": "effort_hours must be a finite number of hours, 0 or more",
                             "quote": f"{r['id']}: effort_hours {r['effort_invalid']}",
                             "detail": "excluded from effort totals, not counted as 0h", "severity": "low",
                             "fix": f"Replace effort_hours on {r['id']} with a number such as 16 (hours to close)."})
    if no_effort:
        findings.append({"rule": "effort_hours missing on non-full requirements",
                         "quote": ", ".join(no_effort), "detail": "effort is excluded from totals, not counted as 0h",
                         "severity": "low", "fix": "Add effort_hours (hours to close) to each listed requirement."})

    actions: list[str] = []
    if must_gaps or any(g["severity"] == "critical" for g in gaps):
        ids = [g["id"] for g in gaps if g["severity"] == "critical"]
        actions.append("Resolve the must-have items first: " + ", ".join(ids))
    if unparsed:
        actions.append("Fix the unreadable requirements: " + ", ".join(u["id"] for u in unparsed))
    if bid["decision"] != "BID":
        actions.append(f"Take the {bid['decision']} decision to the deal owner with this coverage table.")
    if no_effort:
        actions.append("Add effort_hours to: " + ", ".join(no_effort))
    if strategic_bad:
        actions.append("Fix strategic_value (high, medium or low); it can change the bid decision.")

    matrix = ["| ID | Requirement | Priority | Response | Notes |", "|---|---|---|---|---|"]
    for r in reqs:
        note = (r["notes"] or r["mitigation"]).replace("|", "/")
        matrix.append(f"| {r['id']} | {r['requirement'].replace('|', '/')} | {r['priority']} | "
                      f"{RESPONSE_LABEL[r['coverage_status']]} | {note} |")

    return {
        "verdict": "PASS" if not findings and bid["decision"] == "BID" else f"FIX {len(findings)} issue(s)",
        "rfp_info": info,
        "read": {"requirements_in_file": len(parsed_all), "scored": len(reqs), "unreadable": len(unparsed)},
        "coverage_summary": {"overall_coverage_percentage": round(coverage, 1),
                             "total_requirements": len(reqs), **cnt, "must_have_gaps": must_gaps},
        "category_scores": compute_category_scores(reqs),
        "bid_recommendation": bid,
        "findings": findings,
        "gap_analysis": gaps,
        "risk_assessment": generate_risk_assessment(reqs, gaps),
        "effort_estimate": {"total_hours": effort_total, "gap_closure_hours": effort_open,
                            "full_coverage_hours": effort_total - effort_open},
        "next_actions": top3(actions),
        "compliance_matrix_markdown": "\n".join(matrix),
        "requirements_detail": reqs,
    }


def format_text(res: dict[str, Any]) -> str:
    L: list[str] = []
    info, cs, bid = res["rfp_info"], res["coverage_summary"], res["bid_recommendation"]
    L.append(f"{res['verdict']}: {bid['decision']} at {cs['overall_coverage_percentage']}% coverage, "
             f"{cs['must_have_gaps']} must-have gap(s)")
    L.append("")
    L.append("# RFP response analysis")
    for k in ("rfp_name", "customer", "due_date", "deal_value", "strategic_value"):
        L.append(f"- {k.replace('_', ' ').title()}: {info[k]}")
    rd = res["read"]
    L.append(f"- Read: {rd['scored']} of {rd['requirements_in_file']} requirements scored, {rd['unreadable']} unreadable")
    L.append("")
    L.append("## Coverage")
    L.append(f"Full {cs['full']} | Partial {cs['partial']} | Planned {cs['planned']} | Gap {cs['gap']}")
    L.append("")
    L.append(f"{'Category':<26}{'Cover':>8}{'Full':>5}{'Part':>5}{'Plan':>5}{'Gap':>5}{'Effort':>8}")
    for c, s in res["category_scores"].items():
        L.append(f"{c[:25]:<26}{s['coverage_percentage']:>7.1f}%{s['full']:>5}{s['partial']:>5}"
                 f"{s['planned']:>5}{s['gap']:>5}{s['effort_hours']:>7}h")
    L.append("")
    L.append(f"## Bid recommendation: {bid['decision']}")
    for r in bid["reasons"]:
        L.append(f"- {r}")
    L.append(f"- Basis: {bid['basis']}")
    if res["findings"]:
        L.append("")
        L.append("## Findings")
        for i, f in enumerate(res["findings"], 1):
            L.append(f"{i}. [{f['severity']}] {f['quote']}")
            L.append(f"   Rule: {f['rule']} ({f['detail']})")
            L.append(f"   Fix: {f['fix']}")
    if res["risk_assessment"]:
        L.append("")
        L.append("## Risks")
        for r in res["risk_assessment"]:
            L.append(f"- [{r['impact']}] {r['risk']}: {r['description']}")
    e = res["effort_estimate"]
    L.append("")
    L.append(f"## Effort: {e['total_hours']}h listed, {e['gap_closure_hours']}h on non-full requirements")
    if res["next_actions"]:
        L.append("")
        L.append("## Next actions")
        for i, a in enumerate(res["next_actions"], 1):
            L.append(f"{i}. {a}")
    L.append("")
    L.append("## Compliance matrix (paste into the response)")
    L.append(res["compliance_matrix_markdown"])
    return "\n".join(L)


def main() -> None:
    p = argparse.ArgumentParser(
        description="Score RFP/RFI requirement coverage and recommend bid / conditional bid / no-bid.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=("Coverage credit: full 100%, partial 50%, planned 25%, gap 0%.\n"
                "Weights: must-have 3x, should-have 2x, nice-to-have 1x.\n"
                "Thresholds are internal heuristics.\n"
                "Exit codes: 0 BID and no must-have gaps, 1 findings, 2 unusable input.\n"
                "Example: python3 rfp_response_analyzer.py assets/sample_rfp_data.json"))
    p.add_argument("input", nargs="?", help="JSON file with a 'requirements' array")
    p.add_argument("--input", dest="input_opt", help="same as the positional argument")
    p.add_argument("--format", choices=["text", "json"], default="text", dest="fmt")
    p.add_argument("--json", action="store_const", const="json", dest="fmt", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        block("no input file given (see --help)")
    res = analyze_rfp(load_rfp_data(path))
    print(json.dumps(res, indent=2) if a.fmt == "json" else format_text(res))
    sys.exit(0 if res["verdict"] == "PASS" else 1)


if __name__ == "__main__":
    main()
