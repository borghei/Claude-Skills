#!/usr/bin/env python3
"""Strategy Map Generator - balanced scorecard map (Kaplan & Norton) from YOUR objectives.

You supply one strategic objective and the objectives for the four perspectives (comma-separated
within a perspective). The tool lays them out, writes the cause-and-effect hypotheses
(learning -> process -> customer -> financial) and checks the input:

  - every perspective needs at least one objective;
  - an objective with no number or target (digit, %, <, >) is flagged as unmeasurable
    and given a rewrite template (internal heuristic);
  - more than 4 objectives in one perspective, or duplicates, are flagged (internal heuristic);
  - the strategic objective over 25 words is flagged as not one sentence (internal heuristic).

Usage:
    python strategy_map_generator.py --objective "Win mid-market healthcare in DACH" \
      --financial "5M ARR by Q4" --customer "NPS > 40" --process "Ship workflow automation" \
      --learning "Hire 3 healthcare domain experts"

Exit codes: 0 map generated and every objective measurable, 1 findings, 2 unusable input
(empty objective or empty perspective).
"""

import argparse
import json
import re
import sys
from datetime import datetime

PERSPECTIVES = {
    "financial": ("Financial Perspective", "To succeed financially, how should we appear to our shareholders?",
                  ["ARR/MRR", "Gross margin", "Burn multiple", "LTV/CAC ratio"]),
    "customer": ("Customer Perspective", "To achieve our vision, how should we appear to our customers?",
                 ["NPS", "NRR", "Churn rate", "Time to value"]),
    "process": ("Internal Process Perspective", "To satisfy shareholders and customers, what processes must we excel at?",
                ["Deploy frequency", "Cycle time", "Feature adoption", "MTTR"]),
    "learning": ("Learning & Growth Perspective", "How will we sustain our ability to change and improve?",
                 ["eNPS", "Internal promotion rate", "Time to fill", "Training hours"]),
}
CHAIN = [("learning", "process", "enables"), ("process", "customer", "drives"), ("customer", "financial", "leads to")]
MEASURABLE = re.compile(r"\d|%|[<>]")


def split(s):
    return [i.strip() for i in (s or "").split(",") if i.strip()]


def generate_map(objective, inputs):
    objs = {k: split(v) for k, v in inputs.items()}
    findings = []
    if len(objective.split()) > 25:
        findings.append({"where": "objective", "quote": objective,
                         "issue": f"{len(objective.split())} words; not one sentence (limit 25, heuristic)",
                         "fix": "Cut to one falsifiable sentence: who you win, where, by when"})
    for k, items in objs.items():
        name = PERSPECTIVES[k][0]
        seen = set()
        for o in items:
            if o.lower() in seen:
                findings.append({"where": k, "quote": o, "issue": "duplicate objective", "fix": "Remove the duplicate"})
            seen.add(o.lower())
            if not MEASURABLE.search(o):
                m = PERSPECTIVES[k][2][0]
                findings.append({"where": k, "quote": o, "issue": "no number or target, so it cannot be tracked",
                                 "fix": f"Rewrite with a target, e.g. '{o} (measure: {m} from __ to __ by <date>)'"})
        if len(items) > 4:
            findings.append({"where": k, "quote": ", ".join(items), "issue": f"{len(items)} objectives in {name} (limit 4, heuristic)",
                             "fix": f"Keep the 4 that matter most; move '{items[-1]}' to a backlog"})
    perspectives = [{"perspective": PERSPECTIVES[k][0], "key": k, "question": PERSPECTIVES[k][1],
                     "objectives": objs[k], "reference_metrics": PERSPECTIVES[k][2]} for k in PERSPECTIVES]
    linkages = []
    for a, b, verb in CHAIN:
        for x in objs[a]:
            for y in objs[b]:
                linkages.append({"from": PERSPECTIVES[a][0], "from_objective": x, "to": PERSPECTIVES[b][0],
                                 "to_objective": y, "hypothesis": f"'{x}' {verb} '{y}' (candidate: keep only the links you believe)"})
    actions = [f"{f['where']}: {f['fix']}" for f in findings[:3]]
    if not findings:
        actions = ["Delete the candidate linkages you do not believe, then assign an owner per objective",
                   "Turn each objective into 1-2 key results for the OKR cascade (okr_cascade_validator.py)"][:3]
    return {
        "verdict": "PASS: map generated, all objectives measurable" if not findings else f"FIX {len(findings)} issue(s)",
        "generated_date": datetime.now().strftime("%Y-%m-%d"),
        "strategic_objective": objective,
        "read": {k: len(v) for k, v in objs.items()},
        "perspectives": perspectives, "linkages": linkages,
        "total_objectives": sum(len(v) for v in objs.values()),
        "findings": findings, "next_actions": actions,
    }


def print_human(r):
    print(f"STRATEGY MAP  ({r['generated_date']})\nObjective: {r['strategic_objective']}")
    print("Read: " + ", ".join(f"{k}={v}" for k, v in r["read"].items()) + " objective(s)\n")
    for p in r["perspectives"]:
        print(f"{p['perspective'].upper()}")
        for o in p["objectives"]:
            print(f"  | {o}")
        print(f"  (reference metrics: {', '.join(p['reference_metrics'])})\n      v")
    print(f"\nCANDIDATE LINKAGES ({len(r['linkages'])}):")
    for l in r["linkages"]:
        print(f"  {l['hypothesis']}")
    if r["findings"]:
        print("\nFINDINGS:")
        for f in r["findings"]:
            print(f"  [{f['where']}] \"{f['quote']}\" -- {f['issue']}\n      fix: {f['fix']}")
    print("\nNEXT ACTIONS (ranked):")
    for i, a in enumerate(r["next_actions"], 1):
        print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def main():
    ap = argparse.ArgumentParser(description="Generate a balanced scorecard strategy map (exit 0 clean, 1 findings, 2 bad input)")
    ap.add_argument("--objective", required=True, help="strategic objective (one sentence)")
    for k in PERSPECTIVES:
        ap.add_argument(f"--{k}", required=True, help=f"{PERSPECTIVES[k][0]} objectives (comma-separated)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.error = lambda msg: (print(f"BLOCKED: {msg}", file=sys.stderr), sys.exit(2))
    try:
        args = ap.parse_args()
    except SystemExit as e:
        sys.exit(0 if e.code == 0 else 2)
    inputs = {k: getattr(args, k) for k in PERSPECTIVES}
    empty = [k for k, v in inputs.items() if not split(v)]
    if not args.objective.strip() or empty:
        print("BLOCKED: empty input: " + ", ".join((["--objective"] if not args.objective.strip() else []) + [f"--{k}" for k in empty]),
              file=sys.stderr)
        sys.exit(2)
    r = generate_map(args.objective.strip(), inputs)
    if args.json or args.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)
    sys.exit(1 if r["findings"] else 0)


if __name__ == "__main__":
    main()
