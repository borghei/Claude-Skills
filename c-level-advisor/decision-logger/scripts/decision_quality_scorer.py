#!/usr/bin/env python3
"""Decision Quality Scorer - review self-assessed decision quality.

Input: assessments with 1-10 scores for six dimensions. Missing dimensions are
reported as missing, never defaulted. Weighted average uses internal heuristic
weights (not an external benchmark).

Usage:
    python3 decision_quality_scorer.py assessments.json
    python3 decision_quality_scorer.py --input assessments.json --format json

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

LOW = 5  # a dimension scoring below this is a finding (internal heuristic)

DIMS = {
    "framing": (0.20, "Problem definition clarity and scope",
                "write the problem in one sentence and have a stakeholder confirm it before re-scoring"),
    "alternatives": (0.20, "Number and quality of options considered",
                     "list at least 3 options, including 'do nothing', and record why each rejected one lost"),
    "information": (0.15, "Quality and completeness of evidence",
                    "write down the one datapoint that would change the decision and go get it"),
    "reasoning": (0.15, "Soundness of logic",
                  "name the bias most likely at play (anchoring, sunk cost, confirmation) and have someone argue the other side"),
    "commitment": (0.15, "Action clarity, ownership, deadlines",
                   "add actions each with one owner and a YYYY-MM-DD deadline"),
    "metacognition": (0.15, "Awareness of uncertainty and reversibility",
                      "state what would make you reverse this decision and set a review date"),
}


class InputError(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as e:
        raise InputError(f"cannot read {path} as JSON: {e}")
    if not isinstance(data, dict) or not isinstance(data.get("assessments"), list):
        raise InputError('expected a JSON object with an "assessments" list')
    if not data["assessments"]:
        raise InputError('"assessments" is empty: nothing to score')
    for i, a in enumerate(data["assessments"], 1):
        if not isinstance(a, dict) or not isinstance(a.get("scores"), dict):
            raise InputError(f'assessment #{i} needs a "scores" object')
        for k, v in a["scores"].items():
            if k not in DIMS:
                raise InputError(f'assessment #{i}: unknown dimension {k!r} (use {", ".join(DIMS)})')
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 10:
                raise InputError(f'assessment #{i}: {k} = {v!r} is not a number from 1 to 10')
    return data


def analyze(data):
    findings, results = [], []
    dim_vals = {k: [] for k in DIMS}
    for a in data["assessments"]:
        title = a.get("title") or "(untitled)"
        s = a["scores"]
        present = {k: s[k] for k in DIMS if k in s}
        missing = [k for k in DIMS if k not in s]
        wsum = sum(DIMS[k][0] for k in present)
        overall = round(sum(v * DIMS[k][0] for k, v in present.items()) / wsum, 1) if present else None
        for k, v in present.items():
            dim_vals[k].append(v)
            if v < LOW:
                findings.append({"rule": "low-dimension", "decision": title,
                                 "quote": f"{k} = {v}/10", "threshold": f"< {LOW}/10 (heuristic)",
                                 "fix": f'{DIMS[k][2]} ("{title}")'})
        for k in missing:
            findings.append({"rule": "missing-dimension", "decision": title,
                             "quote": f"{k} not scored", "threshold": "all 6 dimensions scored",
                             "fix": f'score {k} ({DIMS[k][1].lower()}) for "{title}"; it is excluded from the average until then'})
        results.append({"title": title, "date": a.get("date"), "overall": overall,
                        "scored_dimensions": len(present), "scores": present,
                        "weakest": min(present, key=present.get) if present else None,
                        "outcome": a.get("outcome")})
    avgs = {k: round(sum(v) / len(v), 1) for k, v in dim_vals.items() if v}
    wins = [r for r in results if isinstance(r["outcome"], dict) and isinstance(r["outcome"].get("success"), bool)]
    corr = None
    if wins:
        hi = [r for r in wins if r["overall"] is not None and r["overall"] >= 7]
        lo = [r for r in wins if r["overall"] is not None and r["overall"] < 7]
        corr = {"with_outcome": len(wins),
                "high_quality_success": f'{sum(r["outcome"]["success"] for r in hi)}/{len(hi)}',
                "lower_quality_success": f'{sum(r["outcome"]["success"] for r in lo)}/{len(lo)}',
                "note": "counts only; too few decisions to infer a relationship" if len(wins) < 10 else "counts only"}
    actions = []
    if findings:
        worst = sorted(avgs, key=avgs.get)[:1]
        if worst:
            actions.append(f"Fix {worst[0]} first (average {avgs[worst[0]]}/10): {DIMS[worst[0]][2]}.")
        if any(f["rule"] == "missing-dimension" for f in findings):
            actions.append("Score the missing dimensions so the average is comparable.")
    return {"verdict": "PASS" if not findings else f"FIX {len(findings)} issue(s)",
            "read": {"assessments": len(results), "organization": data.get("organization")},
            "weights_note": "weights are an internal heuristic, scores are self-assessed",
            "decisions": results, "dimension_averages": avgs, "outcome_counts": corr,
            "findings": findings, "next_actions": actions[:3]}


def render(r):
    out = [f"Read {r['read']['assessments']} assessment(s); {r['weights_note']}"]
    for d in r["decisions"]:
        out.append(f"\n{d['title']} ({d['date'] or 'no date'}): "
                   + (f"{d['overall']}/10 over {d['scored_dimensions']}/6 dimensions" if d["overall"] is not None else "no scores"))
        out.append("  " + ", ".join(f"{k}={v}" for k, v in d["scores"].items()))
    if r["dimension_averages"]:
        out.append("\nDimension averages: " + ", ".join(f"{k}={v}" for k, v in sorted(r["dimension_averages"].items(), key=lambda x: x[1])))
    if r["outcome_counts"]:
        c = r["outcome_counts"]
        out.append(f"Outcomes ({c['with_outcome']}): success at score>=7 {c['high_quality_success']}, below 7 {c['lower_quality_success']} ({c['note']})")
    for f in r["findings"]:
        out += ["", f"[{f['rule']}] {f['decision']}", f"  Found: {f['quote']}",
                f"  Rule: {f['threshold']}", f"  Fix: {f['fix']}"]
    if r["next_actions"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", r["verdict"]]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Review self-assessed decision quality (JSON)")
    p.add_argument("input_pos", nargs="?", metavar="INPUT", help="assessments JSON file")
    p.add_argument("--input", help="assessments JSON file (same as positional)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_pos
    try:
        if not path:
            raise InputError("no input file given")
        r = analyze(load(path))
    except InputError as e:
        print(f"BLOCKED: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else render(r))
    return 0 if not r["findings"] else 1


if __name__ == "__main__":
    sys.exit(main())
