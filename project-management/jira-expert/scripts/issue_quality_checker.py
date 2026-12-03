#!/usr/bin/env python3
"""Issue Quality Checker - audit exported Jira issues for completeness.

Each failed check quotes the issue and gives a concrete fix. Per-issue percent
is an internal weighted heuristic (weights below); it is shown beside the
failures that explain it.

Usage:
    python3 issue_quality_checker.py issues.json
    python3 issue_quality_checker.py --issues issues.json --format json
    python3 issue_quality_checker.py --example

Exit codes: 0 every issue passes every check, 1 findings, 2 unusable input.
"""

import argparse
import json
import re
import sys

CHECKS = {
    "has_summary": (10, "Issue has a non-empty summary", "Write a summary that names the change, e.g. 'Add <feature> for <user>'."),
    "summary_length": (5, "Summary is 10-80 characters", "Rewrite the summary to 10-80 characters."),
    "has_description": (15, "Issue has a description", "Add a description: context, what changes, why."),
    "description_length": (5, "Description is at least 50 characters", "Expand the description to at least 50 characters."),
    "has_acceptance_criteria": (15, "Description contains acceptance criteria", "Add an '## Acceptance Criteria' section with '- [ ]' items."),
    "has_assignee": (10, "Issue has an assignee", "Assign an owner."),
    "has_priority": (5, "Priority is set", "Set Priority (Highest/High/Medium/Low)."),
    "has_story_points": (10, "Story or task has a story-point estimate", "Estimate the issue in story points (> 0)."),
    "has_labels": (5, "At least one label", "Add a label for the area, e.g. 'onboarding'."),
    "has_epic_link": (10, "Linked to an epic (not applied to epics)", "Set the parent epic."),
    "has_sprint": (5, "Assigned to a sprint", "Add to a sprint, or leave in backlog on purpose and ignore this."),
    "no_vague_summary": (5, "Summary is not a vague placeholder", "Rename the summary to say what changes and where."),
}
VAGUE = [r"\bfix stuff\b", r"\bupdate things\b", r"\bmisc\b", r"\bvarious\b", r"\btodo\b", r"\bwip\b",
         r"\btest$", r"^bug$", r"^task$", r"^story$"]
FIELDS = ("summary", "description", "assignee", "priority", "story_points", "labels", "epic_link", "sprint")
AC = [r"acceptance criteria", r"\bac\b.*:", r"given.*when.*then", r"\[ \]", r"\[x\]"]


def fail(msg):
    print(f"Error: {msg}", file=sys.stderr)
    sys.exit(2)


def load_data(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        fail(f"cannot read {path}: {e}")
    if not isinstance(data, dict):
        fail(f"{path}: top level must be a JSON object (run --example for the format)")
    issues = data.get("issues")
    if not isinstance(issues, list) or not issues or not all(isinstance(i, dict) for i in issues):
        fail(f"{path}: 'issues' must be a non-empty list of objects (run --example for the format)")
    for n, i in enumerate(issues, 1):
        if not any(k in i for k in FIELDS):
            fail(f"{path}: issue #{n} has none of the issue fields ({', '.join(FIELDS)}); this is not an issue export (run --example for the format)")
    return data


def s(v):
    return v.strip() if isinstance(v, str) else ""


def check_issue(issue):
    key = s(issue.get("key")) or "(no key)"
    itype = s(issue.get("type")).lower()  # "" = not given; type-specific checks are skipped
    summary, desc = s(issue.get("summary")), s(issue.get("description"))
    sp = issue.get("story_points")
    labels = issue.get("labels")
    r = {
        "has_summary": bool(summary),
        "summary_length": 10 <= len(summary) <= 80,
        "has_description": bool(desc),
        "description_length": len(desc) >= 50,
        "has_acceptance_criteria": any(re.search(p, desc, re.I | re.S) for p in AC),
        "has_assignee": bool(s(issue.get("assignee"))),
        "has_priority": s(issue.get("priority")).lower() not in ("", "none"),
        "has_labels": isinstance(labels, list) and len(labels) > 0,
        "has_sprint": bool(s(issue.get("sprint"))),
        "no_vague_summary": bool(summary) and not any(re.search(p, summary, re.I) for p in VAGUE),
    }
    if itype in ("story", "task"):  # needs a stated type
        r["has_story_points"] = isinstance(sp, (int, float)) and not isinstance(sp, bool) and sp > 0
    if itype and itype != "epic":
        r["has_epic_link"] = bool(s(issue.get("epic_link")))
    possible = sum(CHECKS[k][0] for k in r)
    earned = sum(CHECKS[k][0] for k, v in r.items() if v)
    failures = []
    for k, ok in r.items():
        if ok:
            continue
        found = {"has_summary": "summary empty", "summary_length": f"summary {summary!r} ({len(summary)} chars)",
                 "description_length": f"description {len(desc)} chars", "no_vague_summary": f"summary {summary!r}"}.get(k, "missing")
        failures.append({"check": k, "rule": CHECKS[k][1], "found": found, "fix": CHECKS[k][2]})
    return {"key": key, "type": issue.get("type") or "(type not given)", "summary": summary[:60],
            "score_pct": round(earned / possible * 100, 1) if possible else 0.0, "failures": failures}


def analyze(data):
    res = [check_issue(i) for i in data["issues"]]
    counts = {}
    for r in res:
        for f in r["failures"]:
            counts[f["check"]] = counts.get(f["check"], 0) + 1
    top = sorted(counts.items(), key=lambda x: (-x[1], x[0]))
    total = sum(len(r["failures"]) for r in res)
    return {
        "verdict": "PASS" if not total else f"FIX {total} gap{'s' if total != 1 else ''} in {sum(1 for r in res if r['failures'])} of {len(res)} issues",
        "project": data.get("project") or "(not given)",
        "issues_read": len(res),
        "average_score_pct": round(sum(r["score_pct"] for r in res) / len(res), 1),
        "score_note": "internal weighted heuristic (weights in CHECKS); a percent per issue, not a benchmark",
        "top_gaps": [{"check": k, "issues": n, "fix": CHECKS[k][2]} for k, n in top],
        "findings": res,
        "next_actions": [f"{CHECKS[k][2]} ({n} issue{'s' if n != 1 else ''})" for k, n in top[:3]],
    }


def print_report(r):
    print(f"Project {r['project']}: read {r['issues_read']} issues; average {r['average_score_pct']}% ({r['score_note']})")
    for x in sorted(r["findings"], key=lambda x: x["score_pct"]):
        print(f"\n{x['key']} [{x['type']}] {x['score_pct']:.0f}%  {x['summary']!r}")
        for f in x["failures"]:
            print(f"  - {f['check']}: {f['found']}. Fix: {f['fix']}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def print_example():
    print(json.dumps({"project": "PROJ", "issues": [{
        "key": "PROJ-101", "type": "Story", "summary": "Add user onboarding wizard for new signups",
        "description": "## Acceptance Criteria\n- [ ] Wizard appears on first login\n- [ ] User can skip at any step\n- [ ] Progress is saved if user leaves",
        "assignee": "alice", "priority": "High", "story_points": 5, "labels": ["onboarding"],
        "epic_link": "PROJ-50", "sprint": "Sprint 24"}]}, indent=2))


def main():
    p = argparse.ArgumentParser(description="Audit exported Jira issues for completeness.")
    p.add_argument("issues_pos", nargs="?", metavar="ISSUES", help="issues JSON file")
    p.add_argument("--issues", "--input", dest="issues", help="issues JSON file")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--example", action="store_true", help="print a valid input and exit")
    a = p.parse_args()
    if a.example:
        print_example()
        return 0
    path = a.issues or a.issues_pos
    if not path:
        fail("no input file (pass an issues JSON file or run --example)")
    r = analyze(load_data(path))
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if any(x["failures"] for x in r["findings"]) else 0


if __name__ == "__main__":
    sys.exit(main())
