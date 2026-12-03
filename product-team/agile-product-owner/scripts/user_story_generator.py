#!/usr/bin/env python3
"""User story drafter and checker.

Reads an epic (JSON file or stdin), drafts one story per persona x scope item,
checks each against INVEST-style rules, and optionally loads a sprint.
Nothing is invented: points, benefits and acceptance criteria come from the
input; missing ones are reported as findings.

Exit codes: 0 clean, 1 findings, 2 unusable input.
"""
import argparse
import json
import re
import sys

FIB = (1, 2, 3, 5, 8, 13, 21)
PRIORITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}
VAGUE = ["maybe", "possibly", "somehow", "etc", "tbd", "and/or", "as needed", "appropriate",
         "user-friendly", "fast", "easy", "intuitive", "robust", "seamless"]
DEP_WORDS = ["after", "depends", "requires", "blocked by", "once "]
SPLIT_MAX = 8          # INVEST "Small": heuristic, one sprint-sized story
COMMIT_RATIO = 0.85    # heuristic: commit 85% of capacity, rest is stretch
STRETCH_RATIO = 1.0


class InputError(Exception):
    pass


def load(path):
    try:
        raw = sys.stdin.read() if path in (None, "-") else open(path, encoding="utf-8").read()
    except (OSError, UnicodeDecodeError) as e:
        raise InputError(f"cannot read {path}: {e}")
    if not raw.strip():
        raise InputError("input is empty")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise InputError(f"not valid JSON ({e.msg} at line {e.lineno})")
    if not isinstance(data, dict):
        raise InputError("top level must be a JSON object with 'name' and 'scope'")
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise InputError("'name' must be a non-empty string (epic name)")
    scope = data.get("scope")
    if not isinstance(scope, list) or not scope:
        raise InputError("missing or empty 'scope' list")
    tech = data.get("technical_requirements")
    if tech is not None and not isinstance(tech, list):
        raise InputError("'technical_requirements' must be a list")
    for label, items in (("scope", scope), ("technical_requirements", tech or [])):
        for s in items:
            validate_item(label, s)
    personas = data.get("personas")
    if personas is not None and (not isinstance(personas, list) or not all(isinstance(p, str) and p.strip() for p in personas)):
        raise InputError("'personas' must be a list of non-empty strings")
    if not personas:
        raise InputError("missing 'personas' (who benefits); the tool will not guess one")
    return data


def validate_item(label, s):
    if isinstance(s, str):
        if not s.strip():
            raise InputError(f"each {label} item must be non-empty")
        return
    if not isinstance(s, dict):
        raise InputError(f"each {label} item must be a string or an object with 'action'")
    act = s.get("action", s.get("title"))
    if not isinstance(act, str) or not act.strip():
        raise InputError(f"each {label} item must be a string or an object with a text 'action'")
    if "benefit" in s and not isinstance(s["benefit"], str):
        raise InputError(f"{label} item '{act[:30]}': 'benefit' must be a string")
    for key in ("acceptance_criteria", "depends_on"):
        v = s.get(key)
        if v is not None and (not isinstance(v, list) or not all(isinstance(x, (str, int)) and not isinstance(x, bool) for x in v)):
            raise InputError(f"{label} item '{act[:30]}': '{key}' must be a list of strings")
    pr = s.get("priority")
    if pr is not None and not isinstance(pr, str):
        raise InputError(f"{label} item '{act[:30]}': 'priority' must be a string (critical, high, medium or low)")


def split_benefit(text):
    m = re.split(r"\s+so that\s+", text, maxsplit=1, flags=re.I)
    return (m[0].strip(), m[1].strip()) if len(m) == 2 else (text.strip(), "")


def parse_item(item):
    if isinstance(item, str):
        action, benefit = split_benefit(item)
        return {"action": action, "benefit": benefit, "points": None, "priority": None,
                "criteria": [], "depends_on": []}
    action = str(item.get("action", item.get("title", ""))).strip()
    a2, b2 = split_benefit(action)
    return {"action": a2, "benefit": str(item.get("benefit", b2)).strip(),
            "points": item.get("points"), "priority": item.get("priority"),
            "criteria": [str(c) for c in (item.get("acceptance_criteria") or []) if str(c).strip()],
            "depends_on": [str(d) for d in (item.get("depends_on") or [])]}


def prefix(epic):
    letters = re.sub(r"[^A-Za-z0-9]", "", epic)[:3].upper()
    return letters or "EPC"


def check_story(s):
    f = []
    q = lambda: '"%s"' % s["action"]
    if not s["benefit"]:
        f.append((q(), "Valuable: no 'so that' benefit",
                  f"add the benefit: \"{s['action']} so that <what {s['persona']} gains>\""))
    pts = s["points"]
    if pts is None:
        f.append((q(), "Estimable: no points given", "estimate with the team on the 1/2/3/5/8/13 scale and add \"points\""))
    elif not isinstance(pts, int) or isinstance(pts, bool) or pts not in FIB:
        f.append((q(), f"points {pts!r} is not on the Fibonacci scale {list(FIB)}", "use the nearest value from the scale"))
    elif pts > SPLIT_MAX:
        f.append((q(), f"Small: {pts} points > {SPLIT_MAX} (heuristic: one sprint-sized story)",
                  "split by workflow step, persona, data type or CRUD operation until each part is <= 8"))
    low = s["action"].lower()
    for w in VAGUE:
        if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", low):
            f.append((q(), f"Testable: vague term '{w}'", f"replace '{w}' with a measurable condition (a number, a state, a visible result)"))
            break
    if s["depends_on"] or any(w in low for w in DEP_WORDS):
        f.append((q(), "Independent: depends on other work", "slice so it ships alone, or list the blocker in \"depends_on\" and sequence it first"))
    if len(s["action"].split()) > 20:
        f.append((q(), "Estimable: action is over 20 words", "shorten to one capability; move detail into acceptance criteria"))
    if not s["criteria"]:
        f.append((q(), "Testable: no acceptance criteria", "add Given/When/Then criteria; a draft is in this story's 'draft_criteria'"))
    if s["priority"] is not None and s["priority"] not in PRIORITY_ORDER:
        f.append((q(), f"priority {s['priority']!r} unknown", "use critical, high, medium or low"))
    return f


def build(epic):
    pre = prefix(epic["name"])
    stories, n = [], 0
    for persona in epic["personas"]:
        for item in epic["scope"]:
            n += 1
            p = parse_item(item)
            s = dict(p, id=f"{pre}-{n:03d}", type="story", persona=persona, epic=epic["name"])
            art = "an" if persona[:1].lower() in "aeiou" else "a"
            narr = f"As {art} {persona}, I want to {p['action'][0].lower() + p['action'][1:]}"
            narr += f" so that {p['benefit']}." if p["benefit"] else " so that <benefit missing>."
            s["narrative"] = narr
            s["draft_criteria"] = [] if p["criteria"] else [
                f"Given {persona} is signed in with access, When they {p['action'][0].lower() + p['action'][1:]}, Then <observable result: confirm with the team>"]
            s["findings"] = check_story(s)
            stories.append(s)
    for req in epic.get("technical_requirements", []) or []:
        n += 1
        text = req if isinstance(req, str) else str(req.get("action", req.get("title", "")))
        p = parse_item(req if isinstance(req, dict) else text)
        s = dict(p, id=f"{pre}-E{n:03d}", type="enabler", persona="developer", epic=epic["name"])
        cap = s["benefit"]
        s["narrative"] = f"As a developer, I need to {text[0].lower() + text[1:]} to enable {cap}." if cap else \
            f"As a developer, I need to {text[0].lower() + text[1:]} to enable <capability missing>."
        s["draft_criteria"] = [] if p["criteria"] else [f"Given the change is deployed, When <measure>, Then <threshold agreed with the team>"]
        fs = check_story(s)
        fs = [x for x in fs if "so that" not in x[1]]
        if not cap:
            fs.insert(0, ('"%s"' % s["action"], "Valuable: enabler names no capability it unlocks",
                          "add \"benefit\": the story or capability this enables, e.g. \"the PDF export renders in under 2 seconds\""))
        s["findings"] = fs
        stories.append(s)
    return stories


def plan_sprint(stories, capacity):
    ok = [s for s in stories if isinstance(s["points"], int) and s["points"] in FIB and s["points"] <= SPLIT_MAX]
    skipped = [s for s in stories if s not in ok]
    ok_ids = {s["id"] for s in ok}
    ok.sort(key=lambda s: PRIORITY_ORDER.get(s["priority"], 4))
    commit_cap = capacity * COMMIT_RATIO
    committed, stretch, tot, rest = [], [], 0, []
    for s in ok:
        if tot + s["points"] <= commit_cap:
            committed.append(s); tot += s["points"]
        else:
            rest.append(s)
    st = 0
    for s in rest:
        if tot + st + s["points"] <= capacity * STRETCH_RATIO:
            stretch.append(s); st += s["points"]
    placed = {s["id"] for s in committed + stretch}
    left = [{"id": s["id"], "reason": "%d points do not fit the remaining capacity" % s["points"]}
            for s in ok if s["id"] not in placed]
    return {"capacity": capacity, "commit_ratio": COMMIT_RATIO, "committed_points": tot,
            "stretch_points": st, "committed": [s["id"] for s in committed],
            "stretch": [s["id"] for s in stretch],
            "not_planned": [{"id": s["id"], "reason": "no valid points or over %d" % SPLIT_MAX} for s in skipped] + left}


def render_text(epic, stories, sprint, findings_n):
    out = [f"Epic: {epic['name']}", f"Read: {len(stories)} stories drafted from {len(epic['scope'])} scope items x {len(epic['personas'])} personas", ""]
    for s in stories:
        out.append(f"{s['id']} [{s['type']}] {s['narrative']}")
        out.append(f"  points: {s['points'] if s['points'] is not None else 'unestimated'} | priority: {s['priority'] or 'unset'}")
        for c in s["criteria"] + s["draft_criteria"]:
            out.append(f"  AC{' (draft)' if c in s['draft_criteria'] else ''}: {c}")
        for quote, rule, fix in s["findings"]:
            out.append(f"  FINDING {quote}: {rule}. Fix: {fix}")
        out.append("")
    if sprint:
        out.append(f"Sprint: capacity {sprint['capacity']} pts, commit {int(sprint['commit_ratio']*100)}% (heuristic)")
        out.append(f"  committed {sprint['committed_points']} pts: {', '.join(sprint['committed']) or 'none'}")
        out.append(f"  stretch {sprint['stretch_points']} pts: {', '.join(sprint['stretch']) or 'none'}")
        for n in sprint["not_planned"]:
            out.append(f"  not planned: {n['id']} ({n['reason']})")
        out.append("")
    out.append("PASS: all stories meet the checks" if not findings_n else f"FIX {findings_n} issues")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Draft and check user stories from an epic JSON file; optional sprint loading.",
                                 epilog="Epic JSON: {name, personas[], scope[str|{action,benefit,points,priority,acceptance_criteria[],depends_on[]}], technical_requirements[]}. Exit 0 clean, 1 findings, 2 unusable input.")
    ap.add_argument("input", nargs="?", help="epic JSON file, or - / omitted for stdin")
    ap.add_argument("--input", dest="input_opt", help="same as the positional argument")
    ap.add_argument("--capacity", type=int, help="sprint capacity in points; adds a sprint plan")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    a = ap.parse_args(argv)
    fmt = "json" if a.json else a.format
    try:
        if a.capacity is not None and a.capacity <= 0:
            raise InputError("--capacity must be a positive number of points")
        epic = load(a.input_opt or a.input)
    except InputError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    stories = build(epic)
    n = sum(len(s["findings"]) for s in stories)
    sprint = plan_sprint(stories, a.capacity) if a.capacity else None
    if fmt == "json":
        for s in stories:
            s["findings"] = [{"quote": q, "rule": r, "fix": f} for q, r, f in s["findings"]]
        print(json.dumps({"epic": epic["name"], "verdict": "PASS" if not n else f"FIX {n} issues",
                          "findings_count": n, "stories": stories, "sprint": sprint}, indent=2))
    else:
        print(render_text(epic, stories, sprint, n))
    return 1 if n else 0


if __name__ == "__main__":
    sys.exit(main())
