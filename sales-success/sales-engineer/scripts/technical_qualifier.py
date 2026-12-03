#!/usr/bin/env python3
"""Score technical fit between prospect requirements and your coverage answers.

Input: CSV or JSON, one row per requirement with a requirement text, a coverage
answer (full / partial / roadmap / partner / na / gap) and an optional priority
(must / should / nice / optional). Rows with no usable coverage answer are
reported and left out of the score; they are never scored as a gap.

Exit codes: 0 qualified (every must-have met, score at or above threshold),
1 findings to act on, 2 unusable input.

Usage:
    python3 scripts/technical_qualifier.py requirements.csv
    python3 scripts/technical_qualifier.py --requirements reqs.json --threshold 80 --format json
"""

import argparse
import json
import sys

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from se_common import InputError, coverage_key, load_records, norm, pick  # noqa: E402

# Heuristic scoring weights chosen by this skill, not an industry benchmark.
COVERAGE = {
    "full": (100, "Fully met"), "partial": (60, "Partially met"), "roadmap": (30, "On roadmap"),
    "partner": (50, "Via partner"), "na": (100, "Not applicable"), "gap": (0, "Not supported"),
}
PRIORITY = {
    "must": ("Must", 3.0), "must_have": ("Must", 3.0), "critical": ("Must", 3.0), "mandatory": ("Must", 3.0),
    "required": ("Must", 3.0), "should": ("Should", 2.0), "should_have": ("Should", 2.0),
    "important": ("Should", 2.0), "high": ("Should", 2.0), "nice": ("Nice", 1.0),
    "nice_to_have": ("Nice", 1.0), "low": ("Nice", 1.0), "optional": ("Optional", 0.5),
}
FIXES = {
    "gap": "Not supported: ask the prospect whether this is a true must-have; if it is, flag as a likely disqualifier rather than answering 'yes'.",
    "partial": "Partial: write down exactly what is missing, show the workaround in the demo, and get the prospect to accept it in writing.",
    "roadmap": "Roadmap: get a dated, product-approved commitment before quoting it; otherwise treat as a gap.",
    "partner": "Partner: name the partner, confirm the integration is live, and line up one reference customer.",
}


def score(records, threshold):
    rows, unrated, assumed_priority = [], [], []
    for i, rec in enumerate(records, 1):
        rid = str(pick(rec, "id", "req_id", "number") or f"R{i}")
        text = pick(rec, "requirement", "description", "name")
        raw = pick(rec, "coverage", "status", "response")
        if text is None:
            unrated.append({"id": rid, "requirement": "(no requirement text)", "problem": "missing requirement text",
                            "fix": "Add the requirement wording so it can be answered and quoted."})
            continue
        text = str(text)
        if raw is None:
            unrated.append({"id": rid, "requirement": text, "problem": "no coverage answer",
                            "fix": "Answer with one of: full, partial, roadmap, partner, na, gap."})
            continue
        key = coverage_key(raw)
        if key is None:
            unrated.append({"id": rid, "requirement": text, "problem": f"unrecognised coverage '{raw}'",
                            "fix": "Replace with one of: full, partial, roadmap, partner, na, gap."})
            continue
        praw = pick(rec, "priority", "importance")
        pkey = norm(praw) if praw is not None else None
        if pkey in PRIORITY:
            plabel, weight = PRIORITY[pkey]
        else:
            plabel, weight = "Should", 2.0
            assumed_priority.append({"id": rid, "requirement": text,
                                     "problem": "no priority" if praw is None else f"unrecognised priority '{praw}'",
                                     "fix": "Set priority to must, should, nice or optional; scored as 'should' meanwhile (assumption)."})
        rows.append({"id": rid, "requirement": text, "category": str(pick(rec, "category", "area") or ""),
                     "priority": plabel, "weight": weight, "coverage": COVERAGE[key][1], "coverage_key": key,
                     "score": COVERAGE[key][0], "notes": str(pick(rec, "notes", "detail") or "")})
    if not rows:
        raise InputError("no requirement has both a requirement text and a recognised coverage answer "
                         f"({len(unrated)} unusable row(s)); expected columns: requirement, coverage[, priority]")
    got = sum(r["score"] * r["weight"] for r in rows)
    mx = sum(100 * r["weight"] for r in rows)
    overall = round(got / mx * 100, 1)
    musts = [r for r in rows if r["weight"] >= 3.0]
    must_met = [r for r in musts if r["coverage_key"] in ("full", "na") or (r["coverage_key"] == "partner" and r["notes"])]
    findings = []
    for r in sorted(rows, key=lambda r: (-r["weight"], r["score"])):
        if r["coverage_key"] in FIXES and r["weight"] >= 2.0 and not (r["coverage_key"] == "partner" and r["notes"]):
            findings.append({"id": r["id"], "requirement": r["requirement"], "priority": r["priority"],
                             "coverage": r["coverage"], "rule": "must-have not met today" if r["weight"] >= 3 else "should-have not met today",
                             "fix": FIXES[r["coverage_key"]]})
    for u in unrated + assumed_priority:
        findings.append({"id": u["id"], "requirement": u["requirement"], "rule": u["problem"], "fix": u["fix"]})
    below = overall < threshold
    if below:
        findings.append({"id": "-", "requirement": f"overall score {overall}%", "rule": f"below threshold {threshold}%",
                         "fix": "Close the highest-weight gaps above, or agree a scoped-down requirement list with the prospect."})
    clean = not findings
    nxt = [f"[{f['id']}] {f['fix']}" for f in findings[:3]]
    return {
        "verdict": "PASS" if clean else f"FIX {len(findings)} issue(s)",
        "threshold_pct": threshold, "threshold_basis": "heuristic default 70, set --threshold to your own bar",
        "score_basis": "heuristic weights: full 100, partial 60, partner 50, roadmap 30, gap 0; must x3, should x2, nice x1, optional x0.5",
        "rows_read": len(records), "rows_scored": len(rows), "rows_unscored": len(unrated),
        "overall_score_pct": overall,
        "must_have_coverage": f"{len(must_met)}/{len(musts)}" if musts else "no must-haves",
        "coverage_distribution": {COVERAGE[k][1]: sum(1 for r in rows if r["coverage_key"] == k) for k in COVERAGE if any(r["coverage_key"] == k for r in rows)},
        "findings": findings, "next_actions": nxt, "scored_requirements": rows,
    }


def render(res):
    out = [f"TECHNICAL QUALIFICATION: {res['verdict']}", ""]
    out.append(f"Read {res['rows_read']} row(s); scored {res['rows_scored']}; left out {res['rows_unscored']} (no usable coverage answer).")
    out.append(f"Score {res['overall_score_pct']}% against threshold {res['threshold_pct']}% ({res['threshold_basis']}).")
    out.append(f"Must-have coverage: {res['must_have_coverage']}. Weights: {res['score_basis']}.")
    out.append("Coverage: " + ", ".join(f"{k} {v}" for k, v in res["coverage_distribution"].items()))
    if res["findings"]:
        out.append("\nFindings")
        for f in res["findings"]:
            out.append(f"- [{f['id']}] \"{f['requirement']}\" - {f['rule']}")
            out.append(f"  Fix: {f['fix']}")
        out.append("\nNext actions")
        for i, a in enumerate(res["next_actions"], 1):
            out.append(f"{i}. {a}")
    out.append(f"\n{res['verdict']}")
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Score technical fit of requirements against coverage answers.")
    p.add_argument("input", nargs="?", help="requirements .csv or .json")
    p.add_argument("--requirements", "--data", "--input", dest="opt", help="same as the positional input")
    p.add_argument("--threshold", type=float, default=70, help="minimum score %% (heuristic default 70)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.opt
    if not path:
        print("BLOCKED: no input file given (positional path or --requirements)", file=sys.stderr)
        return 2
    try:
        res = score(load_records(path, ("requirements",)), a.threshold)
    except InputError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    return 0 if res["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
