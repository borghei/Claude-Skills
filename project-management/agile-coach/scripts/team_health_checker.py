#!/usr/bin/env python3
"""Team Health Checker - survey responses -> weak dimensions, disagreement, fixes.

Reads a JSON survey (each respondent scores 10 dimensions 1-5) and reports the
dimensions that need action. The 1-5 scale and the thresholds below are internal
heuristics, not a published instrument. No overall grade is reported: averaging
ten different things into one label does not discriminate.

Usage:
    python3 team_health_checker.py survey.json [--format text|json]
    python3 team_health_checker.py --survey survey.json     (legacy flag)
    python3 team_health_checker.py --example                (prints the input shape)

Exit: 0 no findings, 1 findings, 2 unusable input (e.g. fewer than 3 respondents).
"""

import argparse
import json
import sys

DIMENSIONS = [
    "psychological_safety", "delivery_pace", "code_quality", "learning", "collaboration",
    "fun", "mission_clarity", "autonomy", "support", "sustainable_pace",
]

DIMENSION_LABELS = {
    "psychological_safety": "Psychological Safety",
    "delivery_pace": "Delivery Pace",
    "code_quality": "Code & Quality",
    "learning": "Learning & Growth",
    "collaboration": "Collaboration",
    "fun": "Fun & Engagement",
    "mission_clarity": "Mission Clarity",
    "autonomy": "Autonomy",
    "support": "Support & Tools",
    "sustainable_pace": "Sustainable Pace",
}

RECOMMENDATIONS = {
    "psychological_safety": "Run a team agreement workshop; introduce blameless post-mortems; leader models vulnerability by sharing own mistakes.",
    "delivery_pace": "Review WIP limits; identify and remove top 3 blockers; check if sprint commitments are realistic.",
    "code_quality": "Introduce pair programming sessions; increase code review coverage; invest in CI/CD pipeline improvements.",
    "learning": "Allocate a fixed learning slot each sprint (agree the size with the team); start a tech talk series; create individual development plans.",
    "collaboration": "Introduce mob programming; create cross-functional pairing rotations; improve documentation for shared context.",
    "fun": "Plan team social events; celebrate wins publicly; introduce team rituals (e.g., Friday demos).",
    "mission_clarity": "Revisit team charter; connect sprint goals to product vision; share customer impact stories regularly.",
    "autonomy": "Reduce approval gates; empower team to make technical decisions; increase ownership of end-to-end features.",
    "support": "Audit tooling satisfaction; address top infrastructure pain points; ensure management removes escalated blockers.",
    "sustainable_pace": "Review overtime trends; protect sprint capacity from ad-hoc requests; check vacation usage rates.",
}

MIN_RESPONDENTS = 3   # fewer than this and answers are individually identifiable
LOW = 3.0             # average below this is a finding (heuristic)
SPREAD = 3            # max - min at or above this = the team disagrees (heuristic)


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


def validate(data):
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with 'respondents'")
    resp = data.get("respondents")
    if not isinstance(resp, list) or not resp:
        raise InputError("'respondents' must be a non-empty list")
    if len(resp) < MIN_RESPONDENTS:
        raise InputError(f"need at least {MIN_RESPONDENTS} respondents, got {len(resp)}")
    for i, r in enumerate(resp, 1):
        if not isinstance(r, dict) or not isinstance(r.get("scores"), dict):
            raise InputError(f"respondent {i}: missing 'scores' object")
        who = r.get("name") or f"#{i}"
        for d in DIMENSIONS:
            v = r["scores"].get(d)
            if v is None:
                raise InputError(f"respondent {who}: missing score for '{d}'")
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 5:
                raise InputError(f"respondent {who}: '{d}' must be 1-5, got {v!r}")
    return data


def analyze(data):
    resp = data["respondents"]
    dims = {}
    for d in DIMENSIONS:
        vals = [r["scores"][d] for r in resp]
        dims[d] = {"label": DIMENSION_LABELS[d], "average": round(sum(vals) / len(vals), 2),
                   "min": min(vals), "max": max(vals), "spread": max(vals) - min(vals)}
    findings = []
    for d in sorted(DIMENSIONS, key=lambda d: dims[d]["average"]):
        x = dims[d]
        if x["average"] < LOW:
            findings.append({
                "rule": f"average below {LOW} (heuristic)",
                "evidence": f"{x['label']}: average {x['average']} over {len(resp)} respondents (range {x['min']}-{x['max']})",
                "fix": RECOMMENDATIONS[d]})
    for d in DIMENSIONS:
        x = dims[d]
        if x["spread"] >= SPREAD:
            findings.append({
                "rule": f"respondents differ by {SPREAD}+ points (heuristic)",
                "evidence": f"{x['label']}: scores from {x['min']} to {x['max']}; the average {x['average']} hides a split",
                "fix": f"Discuss {x['label']} in the next retro as a split, not an average: ask each side what "
                       f"they see, before choosing an action."})
    strengths = sorted(DIMENSIONS, key=lambda d: dims[d]["average"], reverse=True)[:3]
    return {
        "team": str(data.get("team") or "unnamed team"),
        "date": data.get("date") or "not given",
        "verdict": "FIX" if findings else "PASS",
        "read": {"respondents": len(resp), "dimensions": len(DIMENSIONS)},
        "dimensions": dims,
        "strengths": [{"dimension": dims[d]["label"], "average": dims[d]["average"]} for d in strengths],
        "findings": findings,
        "next_actions": [f["fix"] for f in findings[:3]],
    }


def render(r):
    out = [f"Team health: {r['team']} (date: {r['date']})",
           f"Read: {r['read']['respondents']} respondents x {r['read']['dimensions']} dimensions", "",
           "| Dimension | Average | Range |", "|---|---|---|"]
    for d in DIMENSIONS:
        x = r["dimensions"][d]
        out.append(f"| {x['label']} | {x['average']:.2f} | {x['min']}-{x['max']} |")
    out += ["", "Strongest: " + ", ".join(f"{s['dimension']} ({s['average']:.2f})" for s in r["strengths"]), ""]
    for i, f in enumerate(r["findings"], 1):
        out += [f"FINDING {i}: {f['rule']}", f"  Input: {f['evidence']}", f"  Fix: {f['fix']}"]
    if r["findings"]:
        out += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(r["next_actions"], 1)]
    out += ["", f"FIX {len(r['findings'])} issue(s)" if r["findings"] else "PASS: no health findings"]
    return "\n".join(out)


def _resp(name, base):
    return {"name": name, "scores": dict(zip(DIMENSIONS, base))}


EXAMPLE = {"team": "Team Alpha", "date": "2026-03-21", "respondents": [
    _resp("Alice", [4, 3, 4, 3, 5, 4, 4, 3, 3, 3]),
    _resp("Bob", [3, 4, 3, 3, 4, 3, 3, 3, 4, 3]),
    _resp("Carol", [5, 3, 4, 4, 4, 5, 5, 4, 3, 3])]}


def main():
    p = argparse.ArgumentParser(description="Find weak or split dimensions in a team health survey. Exit 0 clean, 1 findings, 2 bad input.")
    p.add_argument("input", nargs="?", help="survey JSON file")
    p.add_argument("--survey", dest="legacy", help="same as the positional file (legacy)")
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
        data = validate(load(path))
    except InputError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    res = analyze(data)
    print(json.dumps(res, indent=2) if (a.json or a.format == "json") else render(res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
