#!/usr/bin/env python3
"""Leadership Assessment Tool - Score leadership competencies across 8 dimensions using GROW model framework.

Reads eight self- or 360-ratings (1-10) from flags or a JSON file and reports which are below
the green line (7), each with a concrete fix. Nothing is defaulted: a missing rating is an error.

Exit codes: 0 all eight ratings are 7 or above, 1 at least one below 7, 2 unusable input.

Usage:
    python3 leadership_assessment.py --name "Jane Doe" --role CEO --strategic 8 --communication 6 \
        --delegation 4 --decision 7 --people 5 --eq 7 --execution 8 --self-awareness 6
    python3 leadership_assessment.py --input assets/sample_ratings.json --format json
"""

import argparse
import json
import sys

DIMENSIONS = {
    "strategic": {
        "name": "Strategic Thinking",
        "description": "Ability to set direction, prioritize, and think long-term",
        "grow_goal": "Articulate a clear, falsifiable strategy that the team can execute",
        "grow_reality_questions": [
            "Can 5 people from different teams state your strategy consistently?",
            "Do your resource allocations match your stated priorities?",
            "When did you last change strategy based on new data?"
        ],
        "grow_options": [
            "Schedule weekly protected strategy time (4 hours minimum)",
            "Run quarterly strategy articulation test with team",
            "Create decision journal to track strategic choices and outcomes"
        ]
    },
    "communication": {
        "name": "Communication",
        "description": "Clarity, frequency, and effectiveness of communication across audiences",
        "grow_goal": "Every stakeholder group receives consistent, clear, audience-appropriate messaging",
        "grow_reality_questions": [
            "Do employees learn company news from you or from social media?",
            "Can your direct reports explain your top 3 priorities?",
            "When did you last receive feedback that your message was unclear?"
        ],
        "grow_options": [
            "Implement narrative consistency protocol across audiences",
            "Practice the 7x rule: communicate key messages through 7 channels",
            "Run monthly all-hands with unscreened Q&A"
        ]
    },
    "delegation": {
        "name": "Delegation",
        "description": "Ability to trust, empower, and hold others accountable",
        "grow_goal": "Operate at delegation Level 4-5 for all operational tasks",
        "grow_reality_questions": [
            "What percentage of decisions still require your approval?",
            "Have you delegated the same task 3+ times successfully?",
            "Does your team wait for your input on routine decisions?"
        ],
        "grow_options": [
            "Identify 3 tasks to move up one delegation level this month",
            "Create written decision parameters for each direct report",
            "Track delegation level for top 20 recurring tasks"
        ]
    },
    "decision": {
        "name": "Decision Quality",
        "description": "Speed, accuracy, and framework discipline in decision-making",
        "grow_goal": "Make reversible decisions within 48 hours; irreversible within 2 weeks with full framework",
        "grow_reality_questions": [
            "How many decisions are waiting for you right now?",
            "Do you apply the reversibility test before deciding?",
            "What was your last decision you would undo if you could?"
        ],
        "grow_options": [
            "Implement the Hard Call Decision Framework for all major decisions",
            "Run pre-mortem on every irreversible decision",
            "Create decision log with outcomes tracked at 90 days"
        ]
    },
    "people": {
        "name": "People Development",
        "description": "Investment in growing team capability and building bench strength",
        "grow_goal": "Every direct report has a development plan and receives monthly coaching",
        "grow_reality_questions": [
            "Can you name each direct report's career aspiration?",
            "How many internal promotions happened in the last 12 months?",
            "Who is your successor if you left tomorrow?"
        ],
        "grow_options": [
            "Schedule monthly development conversations with each direct report",
            "Create succession plan for your role and all key positions",
            "Invest in leadership development for your top 3 high-potential people"
        ]
    },
    "eq": {
        "name": "Emotional Intelligence",
        "description": "Self-regulation, empathy, and ability to read and respond to others",
        "grow_goal": "Navigate difficult conversations without defensiveness; read team energy accurately",
        "grow_reality_questions": [
            "When did you last lose your composure in a professional setting?",
            "Can you identify when a team member is struggling before they tell you?",
            "Do people feel safe giving you honest feedback?"
        ],
        "grow_options": [
            "Start a daily reflection practice (5 minutes end of day)",
            "Request honest feedback from 3 trusted peers quarterly",
            "Work with an executive coach on self-regulation"
        ]
    },
    "execution": {
        "name": "Execution Discipline",
        "description": "Ability to turn strategy into operational reality with accountability",
        "grow_goal": "OKR completion rate above 70% with clear accountability at every level",
        "grow_reality_questions": [
            "What percentage of last quarter's goals were completed?",
            "Do you have a weekly review cadence with your team?",
            "When did you last hold someone accountable for a missed commitment?"
        ],
        "grow_options": [
            "Implement weekly leadership review with scorecard metrics",
            "Create clear accountability structure for every major initiative",
            "Track commitments made and kept across the team"
        ]
    },
    "self_awareness": {
        "name": "Self-Awareness",
        "description": "Honest understanding of strengths, blind spots, and impact on others",
        "grow_goal": "Name your top 3 blind spots and have active mitigation strategies",
        "grow_reality_questions": [
            "What do people say about you when you're not in the room?",
            "What feedback have you received more than once?",
            "When did you last run a 360 review?"
        ],
        "grow_options": [
            "Run annual 360 feedback with hard questions",
            "Join a founder/executive peer group for honest feedback",
            "Keep an evidence file: wins, mistakes, and patterns"
        ]
    }
}


GREEN_LINE = 7.0   # heuristic used by this tool, not an external benchmark
RED_LINE = 5.0     # heuristic
ORDER = ["strategic", "communication", "delegation", "decision", "people", "eq", "execution", "self_awareness"]


class InputError(Exception):
    pass


def traffic_light(score):
    if score >= GREEN_LINE:
        return "GREEN"
    return "YELLOW" if score >= RED_LINE else "RED"


def load_input(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON: {exc}")
    if not isinstance(data, dict) or not isinstance(data.get("scores"), dict):
        raise InputError(f"{path} needs an object with a 'scores' object")
    return data


def validate_scores(raw):
    missing = [k for k in ORDER if raw.get(k) is None]
    if missing:
        raise InputError("missing rating(s): " + ", ".join(missing).replace("_", "-")
                         + " (all eight are required; nothing is defaulted)")
    scores = {}
    for k in ORDER:
        v = raw[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not 1 <= v <= 10:
            raise InputError(f"{k.replace('_', '-')} must be a number from 1 to 10, got {v!r}")
        scores[k] = float(v)
    return scores


def assess(name, role, scores):
    dims = []
    for key in ORDER:
        info = DIMENSIONS[key]
        sc = scores[key]
        dims.append({"key": key, "dimension": info["name"], "score": sc, "traffic_light": traffic_light(sc)})
    findings = []
    for d in sorted(dims, key=lambda x: x["score"]):
        if d["score"] >= GREEN_LINE:
            continue
        info = DIMENSIONS[d["key"]]
        findings.append({
            "dimension": d["dimension"],
            "rule": f"rating below {GREEN_LINE:g} (heuristic green line)",
            "quote": f"{d['dimension']} rated {d['score']:g}/10",
            "goal": info["grow_goal"],
            "check_first": info["grow_reality_questions"][0],
            "fix": info["grow_options"][0],
        })
    mean = round(sum(scores.values()) / len(scores), 1)
    actions = [f"{f['dimension']}: {f['fix']} (decide the first step within 30 days)" for f in findings[:3]]
    lines = []
    if findings:
        f = findings[0]
        lines = [f"# GROW session: {f['dimension']}", "",
                 f"- Goal: {f['goal']}",
                 f"- Reality: {f['check_first']}",
                 "- Options: " + "; ".join(DIMENSIONS[next(d['key'] for d in dims if d['dimension'] == f['dimension'])]["grow_options"]),
                 "- Will: pick one option, name the date (within 30 days) and who will hold you to it"]
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} dimension(s) below {GREEN_LINE:g}",
        "executive": name, "role": role,
        "read": {"ratings": len(scores), "missing": 0, "source": "self/360 ratings supplied by the user"},
        "mean_rating": mean,
        "dimensions": dims,
        "findings": findings,
        "next_actions": actions,
        "artifact": "\n".join(lines),
    }


def print_human(r):
    print(f"LEADERSHIP ASSESSMENT: {r['executive'] or '(name not given)'} ({r['role'] or 'role not given'})")
    print(f"Read: {r['read']['ratings']} of 8 ratings. Mean of supplied ratings: {r['mean_rating']}/10")
    print("(ratings are as supplied; the tool does not verify them. Green line 7 and red line 5 are heuristics.)\n")
    for d in sorted(r["dimensions"], key=lambda x: -x["score"]):
        bar = "#" * int(d["score"]) + "." * (10 - int(d["score"]))
        print(f"  [{d['traffic_light']:6s}] {d['dimension']:<24s} {d['score']:>4.1f}  {bar}")
    if r["findings"]:
        print("\nFINDINGS")
        for f in r["findings"]:
            print(f"  - {f['quote']} (rule: {f['rule']})")
            print(f"    Check first: {f['check_first']}")
            print(f"    Fix: {f['fix']}")
        print("\nNEXT ACTIONS")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
        print("\n" + r["artifact"])
    print(f"\n{r['verdict']}")


def main():
    parser = argparse.ArgumentParser(
        description="Score eight leadership dimensions from supplied ratings and list fixes for those below 7. "
                    "Exit 0 clean, 1 gaps found, 2 unusable input.")
    parser.add_argument("--input", help="JSON file: {\"name\": ..., \"role\": ..., \"scores\": {strategic: 1-10, ...}}")
    parser.add_argument("--name", help="Executive name (label only)")
    parser.add_argument("--role", help="Role (label only; it does not change the scores)")
    for k in ORDER:
        flag = "--" + k.replace("_", "-")
        parser.add_argument(flag, type=float, default=None, dest=k, help=f"{DIMENSIONS[k]['name']} rating (1-10)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format")
    parser.add_argument("--json", action="store_true", help="Alias for --format json")
    args = parser.parse_args()
    try:
        if args.input:
            data = load_input(args.input)
            raw, name, role = data["scores"], data.get("name") or args.name, data.get("role") or args.role
        else:
            raw, name, role = {k: getattr(args, k) for k in ORDER}, args.name, args.role
        scores = validate_scores(raw)
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(2)
    r = assess(name, role, scores)
    if args.json or args.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_human(r)
    sys.exit(1 if r["findings"] else 0)


if __name__ == "__main__":
    main()
