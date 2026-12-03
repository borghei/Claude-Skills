#!/usr/bin/env python3
"""Score RFP/RFI requirement responses and list what to fix before submission.

Input: CSV or JSON, one row per requirement with the requirement text, your
response (full / partial / roadmap / partner / na / gap), and optionally
section, priority (mandatory / important / optional), owner and detail.
Rows with no usable response are reported and left out of the score.

Exit codes: 0 ready to submit (no mandatory/important gaps, score at or above
the bid line, every open item owned), 1 findings, 2 unusable input.

Usage:
    python3 scripts/rfp_analyzer.py rfp.csv --deadline 2026-12-15
    python3 scripts/rfp_analyzer.py --data rfp.json --format json
"""

import argparse
import json
import sys
from datetime import date, datetime

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from se_common import InputError, coverage_key, load_records, norm, pick  # noqa: E402

# All numbers below are heuristics chosen by this skill, not industry benchmarks.
SCORE = {"full": 100, "partial": 60, "partner": 50, "roadmap": 30, "na": 100, "gap": 0}
LABEL = {"full": "Full", "partial": "Partial", "partner": "Partner", "roadmap": "Roadmap", "na": "N/A", "gap": "Gap"}
EFFORT_H = {"full": 0.5, "partial": 2.0, "roadmap": 1.5, "partner": 1.5, "na": 0.25, "gap": 3.0}
SECTION_WEIGHT = {"security": 1.5, "compliance": 1.5, "technical": 1.3, "integration": 1.3, "performance": 1.2,
                  "functionality": 1.2, "support": 1.0, "pricing": 1.0, "general": 0.8, "company": 0.7}
PRIORITY = {"mandatory": 3, "required": 3, "must": 3, "must_have": 3, "critical": 3,
            "important": 2, "should": 2, "high": 2,
            "desired": 1, "optional": 1, "nice": 1, "nice_to_have": 1, "low": 1}
PLABEL = {3: "mandatory", 2: "important", 1: "optional"}
BID_LINE = 55  # heuristic go/no-go line
FIXES = {
    "gap": "Gap: confirm with the buyer whether it is truly mandatory; if so, escalate a go/no-go decision, otherwise answer 'No' plainly and propose an alternative.",
    "partial": "Partial: state precisely what is covered and what is not, and describe the workaround in the response text.",
    "roadmap": "Roadmap: only answer 'Roadmap' with a product-approved delivery quarter written in the detail column.",
    "partner": "Partner: name the partner and the integration in the detail column.",
}


def parse_deadline(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date()
    except ValueError:
        raise InputError(f"--deadline '{text}' is not a YYYY-MM-DD date")


def analyze(records, deadline, today):
    rows, unrated = [], []
    for i, rec in enumerate(records, 1):
        rid = str(pick(rec, "id", "req_id", "number") or f"R{i}")
        text = pick(rec, "requirement", "description", "question")
        raw = pick(rec, "response", "coverage", "status")
        if text is None or raw is None or coverage_key(raw) is None:
            why = "missing requirement text" if text is None else ("no response" if raw is None else f"unrecognised response '{raw}'")
            unrated.append({"id": rid, "requirement": str(text or "(none)"), "rule": why,
                            "fix": "Answer with one of: full, partial, roadmap, partner, na, gap."})
            continue
        key = coverage_key(raw)
        praw = pick(rec, "priority", "importance")
        pr = PRIORITY.get(norm(praw)) if praw is not None else None
        assumed = pr is None
        pr = pr or 2
        section = str(pick(rec, "section", "category", "area") or "General")
        sw = next((w for k, w in SECTION_WEIGHT.items() if k in section.lower()), 1.0)
        effort = EFFORT_H[key] * (1.5 if pr >= 3 else 1)
        rows.append({"id": rid, "requirement": str(text), "section": section, "priority": PLABEL[pr], "priority_score": pr,
                     "priority_assumed": assumed, "section_weight": sw, "response": LABEL[key], "response_key": key,
                     "score": SCORE[key], "effort_hours": round(effort, 2), "detail": str(pick(rec, "detail", "response_text", "notes") or ""),
                     "owner": str(pick(rec, "owner", "sme", "assigned_to") or "")})
    if not rows:
        raise InputError("no requirement has both text and a recognised response "
                         f"({len(unrated)} unusable row(s)); expected columns: requirement, response[, priority, section, owner]")
    got = sum(r["score"] * r["priority_score"] * r["section_weight"] for r in rows)
    mx = sum(100 * r["priority_score"] * r["section_weight"] for r in rows)
    overall = round(got / mx * 100, 1)
    findings = []
    for r in sorted(rows, key=lambda r: (-r["priority_score"], r["score"])):
        if r["response_key"] in FIXES and r["priority_score"] >= 2 and not (r["response_key"] == "partner" and r["detail"]):
            findings.append({"id": r["id"], "requirement": r["requirement"], "rule": f"{r['priority']} requirement answered {r['response']}",
                             "fix": FIXES[r["response_key"]]})
            if not r["owner"]:
                findings.append({"id": r["id"], "requirement": r["requirement"], "rule": "open item has no owner",
                                 "fix": "Add an owner (SME name) in the owner column so the answer gets written."})
        if r["response_key"] in ("roadmap", "partial") and not r["detail"]:
            findings.append({"id": r["id"], "requirement": r["requirement"], "rule": f"{r['response']} answer without detail text",
                             "fix": "Fill the detail column: what works today, what does not, and the date if Roadmap."})
    for r in rows:
        if r["priority_assumed"]:
            findings.append({"id": r["id"], "requirement": r["requirement"], "rule": "no usable priority (scored as important)",
                             "fix": "Set priority to mandatory, important or optional."})
    findings += [dict(u) for u in unrated]
    if overall < BID_LINE:
        findings.append({"id": "-", "requirement": f"overall score {overall}%", "rule": f"below the {BID_LINE}% bid line (heuristic)",
                         "fix": "Hold a go/no-go review before spending more response hours."})
    effort = round(sum(r["effort_hours"] for r in rows if r["response_key"] != "full"), 1)
    days = (deadline - today).days if deadline else None
    if deadline is not None and days < 0:
        findings.append({"id": "-", "requirement": f"deadline {deadline}", "rule": f"deadline passed {-days} day(s) ago",
                         "fix": "Confirm the real submission date with the buyer or no-bid."})
    per_day = round(effort / days, 1) if days and days > 0 else None
    sections = {}
    for r in rows:
        s = sections.setdefault(r["section"], {"requirements": 0, "scores": 0, "open_items": 0})
        s["requirements"] += 1
        s["scores"] += r["score"]
        s["open_items"] += r["response_key"] in ("gap", "partial", "roadmap", "partner")
    sec = {k: {"requirements": v["requirements"], "average_score": round(v["scores"] / v["requirements"], 1), "open_items": v["open_items"]}
           for k, v in sorted(sections.items(), key=lambda kv: kv[1]["scores"] / kv[1]["requirements"])}
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
        "rows_read": len(records), "rows_scored": len(rows), "rows_unscored": len(unrated),
        "overall_score_pct": overall,
        "basis": "heuristic: full 100, partial 60, partner 50, roadmap 30, gap 0, weighted by priority and section; bid line 55%",
        "response_distribution": {LABEL[k]: sum(1 for r in rows if r["response_key"] == k) for k in LABEL if any(r["response_key"] == k for r in rows)},
        "section_analysis": sec,
        "open_item_effort_hours": effort, "effort_basis": "planning heuristic (0.25-3h per item by response type, x1.5 for mandatory), replace with your team's numbers",
        "days_to_deadline": days, "hours_per_day_needed": per_day,
        "findings": findings, "next_actions": [f"[{f['id']}] {f['fix']}" for f in findings[:3]],
        "scored_requirements": rows,
    }


def render(res):
    o = [f"RFP ANALYSIS: {res['verdict']}", ""]
    o.append(f"Read {res['rows_read']} row(s); scored {res['rows_scored']}; left out {res['rows_unscored']}.")
    o.append(f"Score {res['overall_score_pct']}% ({res['basis']}).")
    o.append("Responses: " + ", ".join(f"{k} {v}" for k, v in res["response_distribution"].items()))
    o.append(f"Open-item effort: {res['open_item_effort_hours']}h ({res['effort_basis']})")
    if res["days_to_deadline"] is not None:
        o.append(f"Days to deadline: {res['days_to_deadline']}" + (f"; about {res['hours_per_day_needed']}h/day needed" if res["hours_per_day_needed"] else ""))
    o.append("\nSections (weakest first)")
    for k, v in res["section_analysis"].items():
        o.append(f"- {k}: {v['requirements']} req, avg {v['average_score']}, {v['open_items']} open")
    if res["findings"]:
        o.append("\nFindings")
        for f in res["findings"]:
            o.append(f"- [{f['id']}] \"{f['requirement']}\" - {f['rule']}")
            o.append(f"  Fix: {f['fix']}")
        o.append("\nNext actions")
        for i, a in enumerate(res["next_actions"], 1):
            o.append(f"{i}. {a}")
    o.append(f"\n{res['verdict']}")
    return "\n".join(o)


def main():
    p = argparse.ArgumentParser(description="Score RFP requirement responses.")
    p.add_argument("input", nargs="?", help="RFP requirements .csv or .json")
    p.add_argument("--data", "--input", dest="opt", help="same as the positional input")
    p.add_argument("--deadline", help="submission deadline YYYY-MM-DD")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.opt
    if not path:
        print("BLOCKED: no input file given (positional path or --data)", file=sys.stderr)
        return 2
    try:
        dl = parse_deadline(a.deadline) if a.deadline else None
        res = analyze(load_records(path, ("requirements", "rfp")), dl, date.today())
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
