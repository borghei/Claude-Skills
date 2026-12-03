#!/usr/bin/env python3
"""Tool Idea Scorer.

Score free-tool ideas on six 1-5 factors (search volume, competition, build
effort, lead capture, SEO value, viral potential) and rank them. Scores are
YOUR ratings; the tool checks them, totals them and says what to change.
Thresholds (25/20/15 out of 30) are an internal heuristic, not a benchmark.

Input JSON: {"ideas": [{"name": "...", "type": "calculator",
  "monthly_searches": 1800,              (optional, cross-checked)
  "scores": {"search_volume": 4, ...}}]}

Exit codes: 0 every idea scores 20+ and is complete; 1 findings (weak,
incomplete or invalid ideas); 2 unusable input.
"""
import argparse
import json
import sys

FACTORS = [
    ("search_volume", "Search Volume",
     "Check the exact keyword in a search-volume tool; if it stays under 500/month pick a broader phrase or another tool type."),
    ("competition", "Competition (lack of)",
     "List the top 3 free tools for the keyword and name the one thing yours does that they do not; if you cannot, drop or re-angle the idea."),
    ("build_effort", "Build Effort (ease)",
     "Cut scope to one input form and one result screen so it ships in 1-2 weeks; move everything else to v2."),
    ("lead_capture", "Lead Capture Potential",
     "Design a natural gate: show the result first, then offer to email the full report or save the result."),
    ("seo_value", "SEO Value",
     "Plan 1,000+ words of supporting page content (how it works, use cases, FAQ) and a list of 10 pages that could link to it."),
    ("viral_potential", "Viral Potential",
     "Add a shareable result: permalink, downloadable score card or embeddable badge."),
]
# internal heuristic cut-offs, out of 30
BUILD, STRONG, COND = 25, 20, 15
MIN_SEARCHES = 200  # SKILL.md rule of thumb: below this, do not build


class Bad(Exception):
    pass


def load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Bad(f"cannot read {path}: {e}")
    if not raw.strip():
        raise Bad(f"{path} is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise Bad(f"{path} is not valid JSON: {e}")
    if isinstance(data, list):
        data = {"ideas": data}
    if not isinstance(data, dict) or not isinstance(data.get("ideas"), list) or not data["ideas"]:
        raise Bad('expected {"ideas": [{"name": ..., "scores": {...}}]} with at least one idea')
    if not all(isinstance(i, dict) for i in data["ideas"]):
        raise Bad("every entry in 'ideas' must be an object")
    return data["ideas"]


def score_idea(idea, pos):
    name = str(idea.get("name") or "").strip() or f"(unnamed idea #{pos})"
    out = {"name": name, "type": idea.get("type"), "problems": [], "factor_scores": []}
    scores = idea.get("scores")
    if not isinstance(scores, dict):
        out["problems"].append({"quote": f"scores = {scores!r}",
                                "rule": "'scores' must be an object with the six factor keys",
                                "fix": "Add \"scores\": {" + ", ".join(f'"{k}": 1-5' for k, _, _ in FACTORS) + "}"})
        scores = {}
    total, complete = 0, True
    for key, label, fix in FACTORS:
        v = scores.get(key)
        if v is None:
            complete = False
            out["problems"].append({"quote": f"{key}: missing", "rule": f"{label} needs a 1-5 rating",
                                    "fix": f'Add "{key}": <1-5>. Missing is not scored as 0.'})
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 5:
            complete = False
            out["problems"].append({"quote": f"{key}: {v!r}", "rule": f"{label} must be a number from 1 to 5",
                                    "fix": f'Replace with a 1-5 rating for "{key}".'})
            continue
        total += v
        out["factor_scores"].append({"key": key, "factor": label, "score": v, "fix": fix})
    ms = idea.get("monthly_searches")
    if ms is not None:
        if isinstance(ms, bool) or not isinstance(ms, (int, float)) or ms < 0:
            out["problems"].append({"quote": f"monthly_searches: {ms!r}", "rule": "must be a non-negative number",
                                    "fix": "Use the monthly search count for the target keyword, or remove the field."})
        elif ms < MIN_SEARCHES:
            out["problems"].append({"quote": f"monthly_searches: {ms}",
                                    "rule": f"below {MIN_SEARCHES}/month (skill rule of thumb: do not build)",
                                    "fix": "Target a broader keyword or a different tool type; re-score search_volume to match."})
    if complete:
        out["total_score"] = total
        out["percentage"] = round(total / 30 * 100, 1)
        if total >= BUILD:
            out["decision"] = "BUILD IMMEDIATELY"
        elif total >= STRONG:
            out["decision"] = "STRONG CANDIDATE"
        elif total >= COND:
            out["decision"] = "CONDITIONAL"
        else:
            out["decision"] = "DO NOT BUILD"
        for f in out["factor_scores"]:
            if f["score"] <= 2:
                out["problems"].append({"quote": f"{f['key']}: {f['score']}", "rule": f"{f['factor']} rated 2 or lower",
                                        "fix": f["fix"]})
        if total < STRONG:
            out["problems"].insert(0, {"quote": f"total: {total}/30", "rule": f"below {STRONG}/30 (internal heuristic)",
                                       "fix": "Fix the weak factors below and re-score, or drop the idea."})
    else:
        out["decision"] = "UNSCORED"
    return out


def analyse(ideas):
    scored = [score_idea(i, n) for n, i in enumerate(ideas, 1)]
    ranked = sorted([s for s in scored if "total_score" in s], key=lambda s: -s["total_score"])
    unscored = [s for s in scored if "total_score" not in s]
    findings = sum(len(s["problems"]) for s in scored)
    actions = []
    if ranked and ranked[0]["decision"] in ("BUILD IMMEDIATELY", "STRONG CANDIDATE"):
        actions.append(f"Take '{ranked[0]['name']}' ({ranked[0]['total_score']}/30) to keyword validation, then build.")
    elif ranked:
        actions.append(f"No idea reaches {STRONG}/30. Rework '{ranked[0]['name']}' ({ranked[0]['total_score']}/30) starting with its weakest factor.")
    if unscored:
        actions.append("Complete the ratings for: " + ", ".join(s["name"] for s in unscored) + ".")
    weak = [p for s in ranked for p in s["problems"] if p["rule"].endswith("rated 2 or lower")]
    if weak:
        actions.append("Fix the weak factors listed per idea before committing build time.")
    clean = findings == 0
    return {
        "verdict": "PASS" if clean else f"FIX {findings} issue{'s' if findings != 1 else ''}",
        "read": {"ideas": len(scored), "scored": len(ranked), "unscored": len(unscored)},
        "ranked_ideas": ranked, "unscored_ideas": unscored,
        "next_actions": actions[:3], "exit": 0 if clean else 1,
    }


def text(r):
    L = [f"Read {r['read']['ideas']} ideas: {r['read']['scored']} scored, {r['read']['unscored']} incomplete."]
    for i in r["ranked_ideas"] + r["unscored_ideas"]:
        head = f"\n{i['name']} ({i['type'] or 'type not given'})"
        if "total_score" in i:
            head += f": {i['total_score']}/30 {i['decision']}"
        else:
            head += ": UNSCORED"
        L.append(head)
        for f in i["factor_scores"]:
            L.append(f"  {f['factor']:<24}[{'#' * int(f['score'])}{'.' * (5 - int(f['score']))}] {f['score']}")
        for p in i["problems"]:
            L.append(f"  - {p['quote']} | {p['rule']}\n    fix: {p['fix']}")
    if r["next_actions"]:
        L.append("\nNext actions:")
        L += [f"  {n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    L.append("Thresholds are an internal heuristic: 25+ build, 20-24 strong, 15-19 conditional.")
    L.append(r["verdict"])
    return "\n".join(L)


def main(argv=None):
    p = argparse.ArgumentParser(description="Score and rank free-tool ideas on six factors. Exit 0 clean, 1 findings, 2 bad input.")
    p.add_argument("input_file", nargs="?", help="JSON file of ideas")
    p.add_argument("--input", dest="input_opt", help="same as the positional file")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args(argv)
    path = a.input_file or a.input_opt
    try:
        if not path:
            raise Bad("no input file given")
        r = analyse(load(path))
    except Bad as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(r, indent=2) if (a.json or a.format == "json") else text(r))
    return r["exit"]


if __name__ == "__main__":
    sys.exit(main())
