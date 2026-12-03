#!/usr/bin/env python3
"""Experiment Prioritizer - rank growth experiments with ICE or RICE and audit the backlog.

Reads a JSON list (or {"experiments": [...]}) of experiments. Nothing is defaulted: an
experiment with a missing or out-of-range score is reported and left out of the ranking.

Exit codes: 0 clean, 1 findings (see output), 2 unusable input.

Usage:
    python3 experiment_prioritizer.py experiments.json
    python3 experiment_prioritizer.py experiments.json --framework rice --format json
    python3 experiment_prioritizer.py --demo
"""
import argparse
import json
import re
import sys

ICE_FIELDS = {"impact": (1, 10), "confidence": (1, 10), "ease": (1, 10)}
RICE_FIELDS = {"reach": (1, None), "impact": (0.25, 3), "confidence": (10, 100), "effort": (0.25, 12)}
# Heuristic cut-offs of this tool, not an external benchmark.
ICE_BANDS = [(8, "must_do"), (6, "should_do"), (4, "could_do")]
RICE_BANDS = [(5000, "must_do"), (1000, "should_do"), (200, "could_do")]
HYP_RE = re.compile(r"\bif\b.+\bthen\b.+\bbecause\b", re.I | re.S)

DEMO = [
    {"name": "Onboarding checklist v2", "hypothesis": "If we add a progress bar, then 7-day activation rises 15% because users want to finish checklists", "metric": "7-day activation", "impact": 8, "confidence": 7, "ease": 9},
    {"name": "Referral incentive test", "hypothesis": "If we offer a $10 credit, then referral rate doubles because the reward lowers the sharing cost", "metric": "referral rate", "impact": 6, "confidence": 8, "ease": 7},
    {"name": "Pricing page redesign", "hypothesis": "If we simplify pricing, then signup rises 20% because choice overload drops", "metric": "signup rate", "impact": 9, "confidence": 5, "ease": 4},
]


def band(score, bands):
    for floor, label in bands:
        if score >= floor:
            return label
    return "backlog"


def audit(experiments, framework):
    fields = ICE_FIELDS if framework == "ice" else RICE_FIELDS
    scored, findings = [], []
    for i, exp in enumerate(experiments, 1):
        if not isinstance(exp, dict):
            findings.append({"experiment": f"#{i}", "rule": "shape", "quote": repr(exp)[:60],
                             "fix": "Each experiment must be an object with name and score fields."})
            continue
        name = str(exp.get("name") or f"#{i}")
        bad = False
        vals = {}
        for f, (lo, hi) in fields.items():
            v = exp.get(f)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                findings.append({"experiment": name, "rule": f"{f} missing", "quote": f"{f}={v!r}",
                                 "fix": f"Set \"{f}\" to a number" + (f" between {lo} and {hi}." if hi else f" >= {lo}.")})
                bad = True
            elif v < lo or (hi is not None and v > hi):
                findings.append({"experiment": name, "rule": f"{f} out of range", "quote": f"{f}={v}",
                                 "fix": f"Rescale {f} into {lo}..{hi}; excluded from ranking until fixed."})
                bad = True
            else:
                vals[f] = v
        hyp = str(exp.get("hypothesis") or "")
        if not HYP_RE.search(hyp):
            m = str(exp.get("metric") or "<metric>")
            findings.append({"experiment": name, "rule": "hypothesis not in If/then/because form (standard growth practice)",
                             "quote": hyp or "(empty)",
                             "fix": f"Rewrite as: If we [{name}], then [{m}] will [rise/fall] by [X%] because [reason]."})
        if not exp.get("metric"):
            findings.append({"experiment": name, "rule": "no success metric", "quote": "metric=(empty)",
                             "fix": "Add \"metric\": the one number that decides ship / iterate / kill."})
        if bad:
            continue
        if framework == "ice":
            score = round((vals["impact"] + vals["confidence"] + vals["ease"]) / 3, 2)
            cat = band(score, ICE_BANDS)
        else:
            score = round(vals["reach"] * vals["impact"] * vals["confidence"] / 100 / vals["effort"], 1)
            cat = band(score, RICE_BANDS)
        scored.append({"name": name, "hypothesis": hyp, "metric": exp.get("metric", ""), **vals,
                       f"{framework}_score": score, "category": cat})
    scored.sort(key=lambda r: r[f"{framework}_score"], reverse=True)
    return scored, findings


def roadmap(scored, capacity):
    return [{"sprint": n + 1, "experiments": [e["name"] for e in scored[s:s + capacity]]}
            for n, s in enumerate(range(0, len(scored), capacity))]


def next_actions(scored, findings, framework):
    acts = []
    if findings:
        acts.append(f"Fix the {len(findings)} finding(s) above; unscored experiments cannot be ranked.")
    if scored:
        acts.append(f"Run \"{scored[0]['name']}\" first ({framework.upper()} {scored[0][framework + '_score']}).")
        acts.append("Size the test before launch: baseline rate and MDE decide the sample (see SKILL.md, sample size).")
    return acts[:3]


def render(res):
    fw = res["framework"]
    out = [f"EXPERIMENT PRIORITIZATION ({fw.upper()})" + ("  DEMO DATA" if res["demo"] else ""),
           f"Read {res['read']} experiments; ranked {len(res['ranked'])}; "
           f"{res['read'] - len(res['ranked'])} left out."]
    for n, e in enumerate(res["ranked"], 1):
        out.append(f"  {n}. {e['name']}  {fw.upper()}={e[fw + '_score']}  [{e['category']}]")
    if res["roadmap"]:
        out.append("Roadmap:")
        out += [f"  Sprint {s['sprint']}: " + ", ".join(s["experiments"]) for s in res["roadmap"]]
    if res["findings"]:
        out.append("Findings:")
        for f in res["findings"]:
            out.append(f"  - {f['experiment']}: {f['rule']} (\"{f['quote']}\")\n      fix: {f['fix']}")
    if res["next_actions"]:
        out.append("Next actions:")
        out += [f"  {i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    out.append(res["verdict"])
    return "\n".join(out)


class _OneLineParser(argparse.ArgumentParser):
    def error(self, message):
        print(f"Error: {message}", file=sys.stderr)
        sys.exit(2)


def main():
    p = _OneLineParser(description="Prioritize growth experiments with ICE/RICE")
    p.add_argument("input", nargs="?", help="JSON file: list of experiments")
    p.add_argument("--input", dest="input_opt", help="same as the positional file; - reads stdin")
    p.add_argument("--framework", choices=["ice", "rice"], default="ice")
    p.add_argument("--capacity", type=int, default=3, help="experiments per sprint (default 3)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_const", const="json", dest="format", help="alias for --format json")
    p.add_argument("--demo", action="store_true", help="run on labelled demo data")
    a = p.parse_args()
    path = a.input_opt or a.input
    if a.capacity < 1:
        print("Error: --capacity must be >= 1", file=sys.stderr)
        return 2
    if a.demo:
        data = DEMO
    elif path:
        try:
            if path == "-":
                raw = json.load(sys.stdin)
            else:
                with open(path, encoding="utf-8") as fh:
                    raw = json.load(fh)
        except (OSError, ValueError, UnicodeDecodeError) as e:
            print(f"Error: cannot read {path} as JSON: {e}", file=sys.stderr)
            return 2
        data = raw.get("experiments") if isinstance(raw, dict) else raw
    else:
        print("Error: give an experiments JSON file or --demo", file=sys.stderr)
        return 2
    if not isinstance(data, list) or not data:
        print("Error: expected a non-empty list of experiments (or {\"experiments\": [...]})", file=sys.stderr)
        return 2
    scored, findings = audit(data, a.framework)
    verdict = "PASS" if not findings else f"FIX {len(findings)} issues"
    res = {"framework": a.framework, "demo": a.demo, "read": len(data), "ranked": scored,
           "roadmap": roadmap(scored, a.capacity), "findings": findings,
           "next_actions": next_actions(scored, findings, a.framework), "verdict": verdict}
    print(json.dumps(res, indent=2) if a.format == "json" else render(res))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
