#!/usr/bin/env python3
"""Board Optimizer - audit a Jira board configuration export.

Checks column count, WIP limits, board filter, swimlanes, Done-column
auto-resolution and card fields. Every finding quotes the value found and
gives the fix. The 0-100 score is an internal heuristic (start at 100, deduct
per finding); it is shown only next to the findings that explain it.

Usage:
    python3 board_optimizer.py board.json
    python3 board_optimizer.py --board board.json --format json
    python3 board_optimizer.py --example

Exit codes: 0 no findings, 1 findings, 2 unusable input.
"""

import argparse
import json
import sys

MIN_COLS, MAX_COLS = 3, 8  # heuristic
SKIP_WIP = ("to do", "backlog", "done")  # start/end columns need no WIP limit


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
    cols = data.get("columns")
    if not isinstance(cols, list) or not cols or not all(isinstance(c, dict) for c in cols):
        fail(f"{path}: 'columns' must be a non-empty list of objects (run --example for the format)")
    def bad_num(v):
        return isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0
    if "team_size" in data and data["team_size"] is not None and (bad_num(data["team_size"]) or data["team_size"] == 0):
        fail(f"{path}: team_size {data['team_size']!r} must be a positive number")
    for c in cols:
        if c.get("wip_limit") is not None and bad_num(c["wip_limit"]):
            fail(f"{path}: column {c.get('name')!r} has wip_limit {c['wip_limit']!r}; it must be a non-negative number")
    return data


def analyze_board(data):
    columns = data["columns"]
    board_name = data.get("name") or "(unnamed board)"
    board_type = str(data.get("type") or "").lower()
    team_size = data.get("team_size")
    if isinstance(team_size, bool) or not isinstance(team_size, (int, float)) or team_size <= 0:
        team_size = None
    swimlanes = data.get("swimlanes") or []
    filter_jql = str(data.get("filter_jql") or "")
    notes = []
    if team_size is None:
        notes.append("team_size missing: WIP suggestions and the too-high-WIP check were skipped")
    if board_type not in ("scrum", "kanban"):
        notes.append(f"type {data.get('type')!r} is not scrum or kanban: type-specific checks were skipped")

    findings = []
    score = 100

    def add(rule, found, threshold, fix, penalty):
        nonlocal score
        findings.append({"rule": rule, "found": found, "threshold": threshold, "fix": fix})
        score -= penalty

    n = len(columns)
    if n < MIN_COLS:
        add("column-count", f"{n} columns", f"at least {MIN_COLS} (heuristic)",
            "Add a column for each distinct workflow state, e.g. 'In Review' between 'In Progress' and 'Done'.", 15)
    elif n > MAX_COLS:
        add("column-count", f"{n} columns", f"at most {MAX_COLS} (heuristic)",
            "Merge rarely used columns by mapping several statuses to one column.", 10)

    no_wip, high_wip = [], []
    for c in columns:
        name = str(c.get("name") or "(unnamed)")
        if name.lower() in SKIP_WIP:
            continue
        wip = c.get("wip_limit")
        if not wip:
            no_wip.append(name)
        elif team_size and isinstance(wip, (int, float)) and wip > team_size * 2:
            high_wip.append((name, wip))
    sug = f"{int(team_size * 1.5)}" if team_size else "a number you choose from team size"
    if no_wip:
        add("wip-limit-missing", "no WIP limit on: " + ", ".join(no_wip),
            "every active column has a limit",
            f"Set the column's maximum to {sug} (about 1.5x team size, heuristic) in Board settings > Columns, then adjust from flow data.", 20)
    for name, wip in high_wip:
        add("wip-limit-high", f"'{name}' WIP limit {wip}", f"at most 2x team size ({int(team_size * 2)})",
            f"Lower '{name}' to about {int(team_size * 1.5)}.", 10)

    if board_type == "kanban" and not any(c.get("wip_limit") for c in columns):
        add("kanban-no-wip", "kanban board with no WIP limit on any column", "at least one limit",
            "Set WIP limits; a Kanban board without them does not limit flow.", 25)

    if not filter_jql.strip():
        add("filter-missing", "filter_jql is empty", "a project-scoped filter",
            "Set the board filter, e.g. `project = KEY AND issuetype in (Story, Bug, Task)`.", 10)
    elif "project" not in filter_jql.lower():
        add("filter-no-project", f"filter_jql: {filter_jql!r}", "contains a project clause",
            f"Rewrite as `project = KEY AND ({filter_jql})`.", 5)

    if board_type == "kanban":
        if not swimlanes:
            add("swimlanes-missing", "no swimlanes", "an Expedite lane on Kanban (heuristic)",
                "Add an 'Expedite' swimlane with JQL `priority = Highest` and a WIP limit of 1.", 5)
    if swimlanes and not any(str(s.get("name", "")).lower() in ("expedite", "urgent", "blocker")
                             for s in swimlanes if isinstance(s, dict)):
        add("swimlane-expedite", "swimlanes: " + ", ".join(str(s.get("name")) for s in swimlanes if isinstance(s, dict)),
            "an Expedite lane", "Add an 'Expedite' swimlane with a WIP limit of 1.", 0)

    done = [c for c in columns if str(c.get("name", "")).lower() == "done"]
    if done and not done[0].get("auto_close"):
        add("done-no-resolution", "'Done' column has auto_close false/missing", "auto_close true",
            "Set a post-function or automation rule that sets Resolution when an issue enters 'Done'.", 0)

    if board_type == "scrum" and data.get("estimation_enabled") is False:
        add("estimation-off", "estimation_enabled is false", "true on Scrum boards",
            "Board settings > Estimation: choose Story points.", 5)

    card_fields = data.get("card_fields")
    if isinstance(card_fields, list) and card_fields:
        missing = [f for f in ("assignee", "priority", "story_points") if f not in card_fields]
        if missing:
            add("card-fields", f"card fields: {', '.join(map(str, card_fields))}", "assignee, priority, story_points",
                f"Board settings > Card layout: add {', '.join(missing)}.", 0)
    else:
        notes.append("card_fields missing: card layout was not checked")

    score = max(0, score)
    ranked = sorted(findings, key=lambda f: -_impact(f["rule"]))
    return {
        "verdict": "PASS" if not findings else f"FIX {len(findings)} issue{'s' if len(findings) != 1 else ''}",
        "board_name": board_name,
        "board_type": board_type or None,
        "team_size": team_size,
        "columns_read": n,
        "score": score,
        "score_note": "internal heuristic: 100 minus a fixed deduction per finding; not an external benchmark",
        "columns": [{"name": c.get("name"), "wip_limit": c.get("wip_limit")} for c in columns],
        "findings": findings,
        "notes": notes,
        "next_actions": [f["fix"] for f in ranked[:3]],
    }


def _impact(rule):
    order = ["kanban-no-wip", "wip-limit-missing", "wip-limit-high", "column-count", "filter-missing"]
    return 10 - order.index(rule) if rule in order else 0


def print_report(r):
    print(f"Board: {r['board_name']}  |  type: {r['board_type'] or 'unknown'}  |  team size: {r['team_size'] or 'not given'}")
    print(f"Read {r['columns_read']} columns.  Score {r['score']}/100 ({r['score_note']})")
    for col in r["columns"]:
        wip = f"WIP {col['wip_limit']}" if col.get("wip_limit") else "no WIP limit"
        print(f"  [{str(col['name']):<20}] {wip}")
    for i, f in enumerate(r["findings"], 1):
        print(f"\n{i}. {f['rule']}: found {f['found']} (want {f['threshold']})\n   Fix: {f['fix']}")
    for n in r["notes"]:
        print(f"Note: {n}")
    if r["next_actions"]:
        print("\nNext actions:")
        for i, a in enumerate(r["next_actions"], 1):
            print(f"  {i}. {a}")
    print(f"\n{r['verdict']}")


def print_example():
    print(json.dumps({
        "name": "Team Alpha Board", "type": "kanban", "team_size": 6,
        "filter_jql": "project = ALPHA AND type in (Story, Bug, Task)",
        "columns": [
            {"name": "Backlog", "statuses": ["Backlog"]},
            {"name": "In Progress", "wip_limit": 4, "statuses": ["In Progress"]},
            {"name": "In Review", "statuses": ["In Review"]},
            {"name": "Done", "auto_close": True, "statuses": ["Done"]}],
        "swimlanes": [{"name": "Expedite", "jql": "priority = Highest"}],
        "card_fields": ["assignee", "priority"]}, indent=2))


def main():
    p = argparse.ArgumentParser(description="Audit a Jira board configuration export.")
    p.add_argument("board_pos", nargs="?", metavar="BOARD", help="board config JSON file")
    p.add_argument("--board", "--input", dest="board", help="board config JSON file")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--example", action="store_true", help="print a valid input and exit")
    a = p.parse_args()
    if a.example:
        print_example()
        return 0
    path = a.board or a.board_pos
    if not path:
        fail("no input file (pass a board JSON file or run --example)")
    try:
        r = analyze_board(load_data(path))
    except (AttributeError, TypeError, ValueError) as e:
        fail(f"unexpected input shape ({type(e).__name__}: {e}); run --example for the format")
    if a.json or a.format == "json":
        print(json.dumps(r, indent=2))
    else:
        print_report(r)
    return 1 if r["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
