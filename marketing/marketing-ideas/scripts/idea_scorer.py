#!/usr/bin/env python3
"""Idea Scorer - rank marketing ideas against the team's stage, budget, goal and timeline.

Reads a JSON list of ideas (or {"ideas": [...], "filters": {...}}). Every idea needs
name, impact, effort and budget. Missing or invalid fields are reported, never defaulted,
and that idea is left out of the ranking.

The ranking score is an internal heuristic (impact*2/effort plus fit bonuses). It orders
your own ideas; it is not a forecast of results.

Exit codes: 0 clean, 1 findings (data problems or nothing fits), 2 unusable input.

Usage:
    python3 idea_scorer.py ideas.json --stage growth --budget medium --goal leads
    python3 idea_scorer.py ideas.json --format json
"""
import argparse
import json
import sys

IMPACT = {"low": 1, "medium": 2, "high": 3, "very_high": 4}
EFFORT = {"low": 1, "medium": 2, "high": 3}
BUDGET = {"free": 0, "low": 1, "medium": 2, "high": 3}
STAGES = ["pre_launch", "early", "growth", "scale"]
TIMELINES = ["quick", "medium", "long"]
GOALS = ["leads", "authority", "retention", "awareness", "revenue"]


class Unusable(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise Unusable(f"file not found: {path}")
    except (OSError, UnicodeDecodeError) as exc:
        raise Unusable(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise Unusable(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    file_filters = {}
    if isinstance(data, dict):
        file_filters = data.get("filters") or {}
        data = data.get("ideas")
    if not isinstance(data, list) or not data:
        raise Unusable("expected a non-empty JSON list of ideas (or {\"ideas\": [...]})")
    if not all(isinstance(i, dict) for i in data):
        raise Unusable("every idea must be a JSON object with name, impact, effort, budget")
    if not isinstance(file_filters, dict):
        raise Unusable("\"filters\" must be an object")
    return data, file_filters


def validate(idea, idx):
    """Return (problems). Each problem quotes the input and gives the fix."""
    label = idea.get("name") if isinstance(idea.get("name"), str) and idea.get("name").strip() else f"idea #{idx}"
    problems = []
    if label.startswith("idea #"):
        problems.append((label, "name is missing", 'add "name": "<short idea title>"'))
    for key, allowed in (("impact", IMPACT), ("effort", EFFORT), ("budget", BUDGET)):
        val = idea.get(key)
        if val is None:
            problems.append((label, f"{key} is missing", f'add "{key}": one of {sorted(allowed, key=allowed.get)}'))
        elif val not in allowed:
            problems.append((label, f'{key} is "{val}"', f'use one of {sorted(allowed, key=allowed.get)}'))
    for key, allowed in (("stages", STAGES), ("goals", GOALS)):
        val = idea.get(key)
        if val is not None:
            bad = [v for v in val if v not in allowed] if isinstance(val, list) else [val]
            if bad:
                problems.append((label, f'{key} contains "{bad[0]}"', f"{key} must be a list drawn from {allowed}"))
    t = idea.get("timeline")
    if t is not None and t not in TIMELINES:
        problems.append((label, f'timeline is "{t}"', f"use one of {TIMELINES}"))
    return label, problems


def score(idea, f):
    base = IMPACT[idea["impact"]] * 2 / EFFORT[idea["effort"]]
    notes = []
    stages = idea.get("stages") or []
    stage_bonus = 0
    if f.get("stage") and stages:
        if f["stage"] in stages:
            stage_bonus = 2
            notes.append("stage fit")
        else:
            notes.append(f"not listed for stage {f['stage']}")
    over = bool(f.get("budget")) and BUDGET[idea["budget"]] > BUDGET[f["budget"]]
    budget_bonus = -2 if over else (1 if f.get("budget") else 0)
    if over:
        notes.append(f"needs {idea['budget']} budget, you have {f['budget']}")
    goals = idea.get("goals") or []
    goal_match = bool(f.get("goal")) and f["goal"] in goals
    goal_bonus = 3 if goal_match else 0
    if goal_match:
        notes.append("goal fit")
    tl_bonus = 0
    if f.get("timeline") and idea.get("timeline"):
        if idea["timeline"] == f["timeline"]:
            tl_bonus = 2
            notes.append("timeline fit")
        else:
            notes.append(f"{idea['timeline']} timeline, you want {f['timeline']}")
    return {
        "name": idea["name"], "category": idea.get("category", ""),
        "impact": idea["impact"], "effort": idea["effort"], "budget": idea["budget"],
        "timeline": idea.get("timeline", ""),
        "score": round(base + stage_bonus + budget_bonus + goal_bonus + tl_bonus, 2),
        "over_budget": over, "goal_match": goal_match, "notes": notes,
    }


def analyse(ideas, f, top):
    findings, ranked, seen = [], [], {}
    for i, idea in enumerate(ideas, 1):
        label, problems = validate(idea, i)
        for p in problems:
            findings.append({"idea": p[0], "problem": p[1], "fix": p[2]})
        if label in seen and not label.startswith("idea #"):
            findings.append({"idea": label, "problem": "duplicate name", "fix": "rename or merge the duplicate idea"})
        seen[label] = True
        if not problems:
            ranked.append(score(idea, f))
    ranked.sort(key=lambda r: (-r["score"], r["name"]))
    fits = [r for r in ranked if not r["over_budget"]]
    if ranked and not fits:
        findings.append({"idea": "(all)", "problem": f"every valid idea needs more than the {f.get('budget')} budget",
                         "fix": "raise the budget filter or add a cheaper idea"})
    skipped = [x for x in ("stage", "budget", "goal", "timeline") if not f.get(x)]
    actions = []
    if findings:
        actions.append("Fix the listed fields and rerun so those ideas can be ranked.")
    if fits:
        actions.append(f"Start with '{fits[0]['name']}' (top fit under your constraints).")
        quick = [r for r in fits if r["effort"] == "low" and r["impact"] in ("high", "very_high")]
        if quick and quick[0]["name"] != fits[0]["name"]:
            actions.append(f"Run '{quick[0]['name']}' alongside it: high impact, low effort.")
    if skipped:
        actions.append(f"Pass {', '.join('--' + s for s in skipped)} to apply those constraints (not applied now).")
    shortlist = ["| Rank | Idea | Impact | Effort | Budget | Score | Why |", "|---|---|---|---|---|---|---|"]
    for n, r in enumerate(fits[:top], 1):
        shortlist.append(f"| {n} | {r['name']} | {r['impact']} | {r['effort']} | {r['budget']} | {r['score']} | {'; '.join(r['notes']) or '-'} |")
    return {
        "read": {"ideas": len(ideas), "ranked": len(ranked), "rejected_for_data": len({x['idea'] for x in findings if x['idea'] != '(all)'})},
        "filters": f, "filters_not_applied": skipped,
        "ranking": fits[:top], "over_budget": [r["name"] for r in ranked if r["over_budget"]],
        "findings": findings, "next_actions": actions[:3],
        "shortlist_markdown": "\n".join(shortlist),
        "verdict": "FIX" if findings else "PASS",
    }


def render(res):
    out = [f"{res['verdict']}: read {res['read']['ideas']} ideas, ranked {res['read']['ranked']}, "
           f"{len(res['findings'])} finding(s)"]
    out.append("Filters: " + (", ".join(f"{k}={v}" for k, v in res["filters"].items() if v) or "none"))
    out.append("Score is an internal ranking heuristic (impact x2 / effort + fit bonuses), not a forecast.\n")
    for fnd in res["findings"]:
        out.append(f"- {fnd['idea']}: {fnd['problem']}. Fix: {fnd['fix']}")
    if res["findings"]:
        out.append("")
    out.append("## Shortlist\n" + res["shortlist_markdown"])
    if res["over_budget"]:
        out.append("\nExcluded as over budget: " + ", ".join(res["over_budget"]))
    out.append("\nNext actions:")
    out += [f"{n}. {a}" for n, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out)


def main():
    p = argparse.ArgumentParser(description="Rank marketing ideas against stage, budget, goal and timeline")
    p.add_argument("input", nargs="?", help="JSON file with ideas")
    p.add_argument("--input", dest="input_opt")
    p.add_argument("--stage", choices=STAGES)
    p.add_argument("--budget", choices=list(BUDGET))
    p.add_argument("--goal", choices=GOALS)
    p.add_argument("--timeline", choices=TIMELINES)
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input_opt or a.input
    if not path:
        print("error: no input file given (see --help)", file=sys.stderr)
        return 2
    if a.top < 1:
        print("error: --top must be at least 1", file=sys.stderr)
        return 2
    try:
        ideas, f = load(path)
    except Unusable as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    f = {k: v for k, v in f.items() if k in ("stage", "budget", "goal", "timeline")}
    for k, v in (("stage", a.stage), ("budget", a.budget), ("goal", a.goal), ("timeline", a.timeline)):
        if v:
            f[k] = v
    for k, allowed in (("stage", STAGES), ("budget", BUDGET), ("goal", GOALS), ("timeline", TIMELINES)):
        if f.get(k) and f[k] not in allowed:
            print(f"error: filter {k}=\"{f[k]}\" is not one of {list(allowed)}", file=sys.stderr)
            return 2
    res = analyse(ideas, f, a.top)
    print(json.dumps(res, indent=2) if (a.format == "json" or a.json) else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
