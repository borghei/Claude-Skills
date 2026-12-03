#!/usr/bin/env python3
"""Agile Maturity Scorer - Score organizational agile maturity across 6 dimensions.

Reads an assessment file (a 1-5 score per dimension, ideally with an evidence statement)
and reports findings with fixes. The scores are the assessor's own; the tool does not
measure anything, it checks the assessment for missing evidence, uneven dimensions and
weak dimensions, and maps each to an action. Levels follow a generic 5-level maturity
ladder (internal model, not a certified framework).

Usage:
    python3 agile_maturity_scorer.py assessment.json [--format text|json]
    python3 agile_maturity_scorer.py --assessment assessment.json    (legacy flag)
    python3 agile_maturity_scorer.py --example                       (prints the input shape)

Exit: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys


DIMENSIONS = [
    "values_and_mindset",
    "team_practices",
    "technical_excellence",
    "product_ownership",
    "leadership_support",
    "continuous_improvement",
]

DIMENSION_LABELS = {
    "values_and_mindset": "Values & Mindset",
    "team_practices": "Team Practices",
    "technical_excellence": "Technical Excellence",
    "product_ownership": "Product Ownership",
    "leadership_support": "Leadership Support",
    "continuous_improvement": "Continuous Improvement",
}

LEVEL_NAMES = {
    1: "Initial",
    2: "Repeatable",
    3: "Defined",
    4: "Managed",
    5: "Optimizing",
}

LEVEL_DESCRIPTIONS = {
    1: "Ad-hoc processes, hero-dependent delivery, limited visibility into work.",
    2: "Basic Scrum/Kanban in place, team-level practices established, some metrics tracked.",
    3: "Consistent practices across teams, cross-team coordination, CI/CD culture emerging.",
    4: "Quantitative management, predictable outcomes, business-aligned delivery.",
    5: "Innovation culture, market responsiveness, organizational learning embedded.",
}

IMPROVEMENT_ACTIONS = {
    "values_and_mindset": {
        1: "Start with agile values workshops; share success stories from other organizations.",
        2: "Run agile mindset training for all team members; introduce team working agreements.",
        3: "Embed agile values in performance reviews; create communities of practice for knowledge sharing.",
        4: "Develop internal agile champions program; align agile values with company mission.",
        5: "Foster innovation culture; enable teams to experiment and learn from failure safely.",
    },
    "team_practices": {
        1: "Establish basic Scrum ceremonies (standup, planning, review, retro) with coaching support.",
        2: "Standardize ceremony formats; introduce Definition of Done; start tracking velocity.",
        3: "Cross-team ceremony alignment; introduce Scrum-of-Scrums; standardize estimation practices.",
        4: "Optimize ceremonies based on metrics; reduce ceremony overhead; self-facilitating teams.",
        5: "Teams autonomously adapt practices; ceremonies evolved to fit context; practices shared across org.",
    },
    "technical_excellence": {
        1: "Set up basic CI pipeline; introduce code reviews; establish coding standards.",
        2: "Automate unit testing; introduce TDD practices; set up staging environments.",
        3: "Full CI/CD pipeline; automated integration testing; feature flags; infrastructure as code.",
        4: "Canary deployments; chaos engineering; comprehensive observability; zero-downtime deploys.",
        5: "Self-healing systems; automated security scanning; continuous architecture evolution.",
    },
    "product_ownership": {
        1: "Identify a dedicated Product Owner; create a basic product backlog.",
        2: "Regular backlog refinement; connect stories to user outcomes; stakeholder feedback loops.",
        3: "Outcome-driven roadmapping; product discovery practices; hypothesis-driven development.",
        4: "Continuous discovery; data-driven prioritization; customer-centric OKRs at every level.",
        5: "Market-responsive product strategy; real-time customer feedback integration; portfolio-level alignment.",
    },
    "leadership_support": {
        1: "Secure executive sponsor for agile transformation; educate leadership on agile principles.",
        2: "Leadership participates in PI planning or sprint reviews; resources allocated for coaching.",
        3: "Leadership models agile behaviors; impediment removal happens within 48 hours.",
        4: "Servant leadership embedded; leaders create environment for teams to self-organize.",
        5: "Decentralized decision-making; leaders focus on strategy and vision; teams fully empowered.",
    },
    "continuous_improvement": {
        1: "Run basic retrospectives; start capturing action items.",
        2: "Retro action items tracked and completed; improvement experiments initiated.",
        3: "Metrics-driven improvement; improvement items in sprint backlog; cross-team learning.",
        4: "Systematic experimentation; improvement velocity tracked; lean thinking pervasive.",
        5: "Kaizen culture; improvement is everyone's job; organization learns faster than competitors.",
    },
}


WEAK = 2          # a dimension at or below this is a finding (internal heuristic)
UNEVEN = 2        # max - min >= this means uneven practice (internal heuristic)


class InputError(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror}")
    except ValueError as e:
        raise InputError(f"{path} is not valid JSON: {e}")


def parse(data):
    """Return (org, teams, {dim: (score, evidence)}); raise InputError on bad shape."""
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object")
    dims = data.get("dimensions")
    if not isinstance(dims, dict) or not dims:
        raise InputError("'dimensions' must be an object with the 6 dimension keys")
    missing = [d for d in DIMENSIONS if d not in dims]
    if missing:
        raise InputError("missing dimension(s): " + ", ".join(missing))
    out = {}
    for d in DIMENSIONS:
        v = dims[d]
        ev = ""
        if isinstance(v, dict):
            ev = str(v.get("evidence") or "").strip()
            v = v.get("score")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 5:
            raise InputError(f"'{d}' must be a score from 1 to 5, got {v!r}")
        out[d] = (v, ev)
    org = str(data.get("organization") or "").strip() or "unnamed organization"
    return org, data.get("teams_assessed"), out


def level_of(score):
    return max(1, min(5, int(score + 0.5)))


def analyze(org, teams, dims):
    scores = {d: dims[d][0] for d in DIMENSIONS}
    overall = round(sum(scores.values()) / len(scores), 2)
    level = level_of(overall)
    findings = []

    hi = max(DIMENSIONS, key=lambda d: scores[d])
    lo = min(DIMENSIONS, key=lambda d: scores[d])
    if scores[hi] - scores[lo] >= UNEVEN:
        findings.append({
            "rule": f"dimensions differ by {UNEVEN}+ levels (heuristic): the weakest one caps the rest",
            "evidence": f"{DIMENSION_LABELS[hi]} = {scores[hi]} but {DIMENSION_LABELS[lo]} = {scores[lo]}",
            "fix": f"Hold {DIMENSION_LABELS[hi]} where it is and work on {DIMENSION_LABELS[lo]} first: "
                   f"{IMPROVEMENT_ACTIONS[lo][level_of(scores[lo])]}"})
    for d in sorted(DIMENSIONS, key=lambda d: scores[d]):
        if scores[d] <= WEAK and not (d == lo and scores[hi] - scores[lo] >= UNEVEN):
            findings.append({
                "rule": f"dimension at level {WEAK} or below (heuristic)",
                "evidence": f"{DIMENSION_LABELS[d]} = {scores[d]}",
                "fix": IMPROVEMENT_ACTIONS[d][level_of(scores[d])]})

    noev = [d for d in DIMENSIONS if not dims[d][1]]
    if noev:
        findings.append({
            "rule": "score without evidence (assessment standard of this skill)",
            "evidence": "; ".join(f"{DIMENSION_LABELS[d]} = {dims[d][0]}" for d in noev) + " have no evidence statement",
            "fix": "Replace each bare score with {\"score\": n, \"evidence\": \"<what you saw, where, how often>\"} "
                   "for: " + ", ".join(noev) + "; until then treat those scores as unverified."})

    if overall < 2:
        fw = "Kanban first (minimal process overhead); make work visible before adding ceremonies."
    elif overall < 3:
        fw = "Scrum for product teams, Kanban for operations; do not attempt a scaling framework yet."
    elif overall < 4:
        fw = "Ready for lightweight scaling (LeSS, Nexus); consider SAFe only when many teams need coordination."
    else:
        fw = "Mature enough for portfolio-level agility; choose the framework from the coordination problem, not the score."
    fw += " (internal heuristic from the average score)"

    return {
        "organization": org, "teams_assessed": teams,
        "verdict": "FIX" if findings else "PASS",
        "read": {"dimensions": len(DIMENSIONS), "with_evidence": sum(1 for d in DIMENSIONS if dims[d][1])},
        "average_score": overall, "level": level, "level_name": LEVEL_NAMES[level],
        "level_description": LEVEL_DESCRIPTIONS[level],
        "dimensions": {d: {"label": DIMENSION_LABELS[d], "score": dims[d][0], "evidence": dims[d][1] or None}
                       for d in DIMENSIONS},
        "framework_recommendation": fw,
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render(r):
    out = [f"Agile maturity: {r['organization']}"
           + (f" ({r['teams_assessed']} teams assessed)" if r["teams_assessed"] is not None else ""),
           f"Read: {r['read']['dimensions']} dimensions, {r['read']['with_evidence']} with an evidence statement", "",
           f"Average of your scores: {r['average_score']} -> level {r['level']} ({r['level_name']}): {r['level_description']}",
           "", "| Dimension | Score | Evidence |", "|---|---|---|"]
    for d in DIMENSIONS:
        x = r["dimensions"][d]
        out.append(f"| {x['label']} | {x['score']} | {x['evidence'] or 'none given'} |")
    out += ["", f"Framework: {r['framework_recommendation']}", ""]
    for i, f in enumerate(r["findings"], 1):
        out += [f"FINDING {i}: {f['rule']}", f"  Input: {f['evidence']}", f"  Fix: {f['fix']}"]
    if r["findings"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", f"FIX {len(r['findings'])} issue(s)" if r["findings"] else "PASS: no maturity findings"]
    return "\n".join(out)


EXAMPLE = {
    "organization": "Acme Corp", "teams_assessed": 5,
    "dimensions": {
        "values_and_mindset": {"score": 3, "evidence": "Teams drop work when the sprint goal changes"},
        "team_practices": {"score": 3, "evidence": "All 5 teams run planning, review and retro"},
        "technical_excellence": {"score": 3, "evidence": "CI runs on every merge, 2 of 5 teams deploy weekly"},
        "product_ownership": {"score": 3, "evidence": "Each team has a named PO with a ranked backlog"},
        "leadership_support": {"score": 3, "evidence": "Blockers escalated in standup are cleared within 2 days"},
        "continuous_improvement": {"score": 3, "evidence": "Retro actions reviewed at the next retro"}}}


def main():
    p = argparse.ArgumentParser(description="Check an agile maturity assessment for missing evidence, uneven or weak dimensions. Exit 0 clean, 1 findings, 2 bad input.")
    p.add_argument("input", nargs="?", help="assessment JSON file")
    p.add_argument("--assessment", dest="legacy", help="same as the positional file (legacy)")
    p.add_argument("--input", dest="opt_input", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--example", action="store_true", help="print the input shape and exit")
    a = p.parse_args()
    if a.example:
        print(json.dumps(EXAMPLE, indent=2))
        return 0
    path = a.input or a.opt_input or a.legacy
    try:
        if not path:
            raise InputError("no input file given (see --help, --example shows the shape)")
        org, teams, dims = parse(load(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res = analyze(org, teams, dims)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
