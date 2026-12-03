#!/usr/bin/env python3
"""
sprint_planner.py - Audit a sprint plan for capacity discipline, commit/stretch
split, dependency clarity and DoD coverage.

Stdlib only. Text or JSON output.

Usage:
    python3 sprint_planner.py assets/sound_sprint_plan.json
    python3 sprint_planner.py --input plan.json --format json

Input: a JSON object with goal, capacity {team_members[{name, available_hours}],
total_available_hours, commit_target_pct, stretch_pct}, velocity_history_pts and
items[{id, title, type: commit|stretch, estimated_pts, estimated_hours, assignee,
dependencies[{description, owner, needed_by, confirmed}], risks[{description,
mitigation, owner}], dod_items[], refined}]. See assets/sound_sprint_plan.json.

Thresholds are planning heuristics (internal rules of thumb, not published
benchmarks): commit 75-85% of capacity, commit + stretch <= 90%, items of
13+ points get split. Tune them to your team's actuals.

Exit codes: 0 no fail/warn findings (info only), 1 at least one fail or warn,
2 unusable input (missing, unreadable, invalid JSON, wrong shape).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STANDARD_DOD = {"code reviewed", "tests", "telemetry", "docs"}
HEUR = "heuristic"


@dataclass
class Issue:
    severity: str
    item: str
    message: str
    fix: str


class BadInput(Exception):
    pass


def num(v: Any, where: str) -> float | None:
    """Return a float, or None when the value is absent. Raise BadInput when not numeric."""
    if v is None or v == "":
        return None
    if isinstance(v, bool):
        raise BadInput(f"{where} must be a number, got {v!r}")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise BadInput(f"{where} must be a number, got {v!r}")
    if not math.isfinite(f) or f < 0:
        raise BadInput(f"{where} must be a finite number >= 0, got {v!r}")
    return f


def itype(i: dict[str, Any]) -> str:
    return str(i.get("type") or "").strip().lower()


def check_goal(plan: dict[str, Any]) -> list[Issue]:
    goal = str(plan.get("goal") or "").strip()
    if not goal:
        return [Issue("fail", "(sprint)", "no sprint goal defined",
                      "add a one-sentence outcome, e.g. \"Customers can <do X> by <end of sprint>\"")]
    if len(goal) > 200:
        return [Issue("warn", "(sprint)",
                      f"sprint goal is {len(goal)} chars (limit 200, {HEUR}): \"{goal[:60]}...\"",
                      "cut it to one sentence naming the outcome, not the item list")]
    return []


def check_capacity(plan: dict[str, Any]) -> tuple[list[Issue], float]:
    issues: list[Issue] = []
    cap = plan.get("capacity") or {}
    total = num(cap.get("total_available_hours"), "capacity.total_available_hours")
    if not total or total <= 0:
        issues.append(Issue("fail", "(capacity)", "capacity.total_available_hours missing or not positive",
                            "set total_available_hours = sum of per-person hours after PTO, on-call and meetings"))
        return issues, 0.0
    members = cap.get("team_members") or []
    if not members:
        issues.append(Issue("warn", "(capacity)",
                            "no team_members breakdown, so PTO and on-call cannot be checked",
                            f"list each person's available_hours; they should add up to {total:.0f}h"))
    else:
        if not all(isinstance(m, dict) for m in members):
            raise BadInput("capacity.team_members must be a list of objects")
        hrs = [num(m.get("available_hours"), "team_members.available_hours") for m in members]
        missing = [m.get("name", "?") for m, h in zip(members, hrs) if h is None]
        if missing:
            issues.append(Issue("warn", "(capacity)",
                                f"no available_hours for: {', '.join(map(str, missing))}",
                                "give every member an available_hours value"))
        member_sum = sum(h for h in hrs if h is not None)
        if not missing and abs(member_sum - total) > 0.05 * total:
            issues.append(Issue("warn", "(capacity)",
                                f"team_members sum to {member_sum:.0f}h but total_available_hours is {total:.0f}h (tolerance 5%)",
                                f"set total_available_hours to {member_sum:.0f} or correct the member hours"))
    commit_pct = num(cap.get("commit_target_pct"), "capacity.commit_target_pct")
    stretch_pct = num(cap.get("stretch_pct"), "capacity.stretch_pct")
    if commit_pct is None:
        issues.append(Issue("info", "(capacity)", "commit_target_pct not set; audit assumes 80%",
                            "set commit_target_pct (75-85 is the usual range, heuristic)"))
    elif commit_pct > 90:
        issues.append(Issue("warn", "(capacity)",
                            f"commit_target_pct {commit_pct:g}% is above 90% ({HEUR}; usual range 75-85%)",
                            "lower commit_target_pct to 80"))
    if commit_pct is not None and stretch_pct is not None and commit_pct + stretch_pct > 100:
        issues.append(Issue("warn", "(capacity)",
                            f"commit_target_pct {commit_pct:g} + stretch_pct {stretch_pct:g} = {commit_pct + stretch_pct:g}% leaves no reserve",
                            f"reduce stretch_pct to {max(0, 100 - commit_pct - 10):g} so about 10% stays unplanned"))
    return issues, total


def check_items(plan: dict[str, Any], total_hrs: float) -> list[Issue]:
    issues: list[Issue] = []
    items = plan["items"]
    cap = plan.get("capacity") or {}
    cp = num(cap.get("commit_target_pct"), "commit_target_pct")
    sp = num(cap.get("stretch_pct"), "stretch_pct")
    commit_target_hrs = total_hrs * ((80 if cp is None else cp) / 100.0)
    stretch_target_hrs = total_hrs * ((15 if sp is None else sp) / 100.0)

    commit_hrs = stretch_hrs = 0.0
    for it in items:
        iid = str(it.get("id") or "(no-id)")
        t = itype(it)
        h = num(it.get("estimated_hours"), f"{iid}.estimated_hours")
        if t not in ("commit", "stretch"):
            issues.append(Issue("warn", iid, f"type is {it.get('type')!r}, expected commit or stretch; its hours are not counted",
                                "set type to \"commit\" or \"stretch\""))
            continue
        if h is None:
            issues.append(Issue("warn", iid, "no estimated_hours, so the item is not counted against capacity",
                                "add estimated_hours (and estimated_pts)"))
            continue
        if t == "commit":
            commit_hrs += h
        else:
            stretch_hrs += h

    if total_hrs:
        fill = (commit_hrs + stretch_hrs) / total_hrs
        if commit_hrs > total_hrs:
            issues.append(Issue("fail", "(commits)",
                                f"commits {commit_hrs:.0f}h exceed capacity {total_hrs:.0f}h",
                                f"move {commit_hrs - commit_target_hrs:.0f}h of commits to stretch or the next sprint to reach the {commit_target_hrs:.0f}h target"))
        elif commit_hrs > commit_target_hrs * 1.1:
            issues.append(Issue("warn", "(commits)",
                                f"commits {commit_hrs:.0f}h > 1.1 x target {commit_target_hrs:.0f}h ({HEUR})",
                                f"move about {commit_hrs - commit_target_hrs:.0f}h of commits to stretch"))
        if fill > 1.0:
            issues.append(Issue("fail", "(capacity)",
                                f"commit + stretch = {commit_hrs + stretch_hrs:.0f}h = {fill:.0%} of {total_hrs:.0f}h capacity",
                                f"cut at least {commit_hrs + stretch_hrs - 0.9 * total_hrs:.0f}h to get to 90%"))
        elif fill > 0.9:
            issues.append(Issue("warn", "(capacity)",
                                f"commit + stretch = {fill:.0%} of capacity; above 90% leaves little for unplanned work ({HEUR})",
                                f"cut about {commit_hrs + stretch_hrs - 0.9 * total_hrs:.0f}h of stretch first"))
        if stretch_hrs > stretch_target_hrs * 1.5:
            issues.append(Issue("info", "(stretch)",
                                f"stretch {stretch_hrs:.0f}h > 1.5 x target {stretch_target_hrs:.0f}h ({HEUR})",
                                "drop the lowest-value stretch items"))

    for it in items:
        iid = str(it.get("id") or "(no-id)")
        title = str(it.get("title") or "")
        label = f"{title[:40]}" if title else iid
        if not it.get("refined"):
            issues.append(Issue("warn", iid, f"\"{label}\" is not marked refined",
                                "refine it before the sprint starts, or make it stretch"))
        pts = num(it.get("estimated_pts"), f"{iid}.estimated_pts")
        if pts is not None and pts >= 13:
            issues.append(Issue("warn", iid, f"{pts:g} pts (split threshold 13, {HEUR})",
                                "split into stories of 8 points or fewer"))
        if not it.get("assignee"):
            issues.append(Issue("warn", iid, f"\"{label}\" has no assignee", "name one owner"))
        deps = it.get("dependencies") or []
        if not isinstance(deps, list) or not all(isinstance(d, dict) for d in deps):
            raise BadInput(f"{iid}.dependencies must be a list of objects")
        for d in deps:
            dd = str(d.get("description") or "")[:40]
            if not d.get("owner"):
                issues.append(Issue("warn", iid, f"dependency \"{dd}\" has no owner",
                                    "name who delivers it and add needed_by"))
            if not d.get("confirmed"):
                issues.append(Issue("warn", iid, f"dependency \"{dd}\" not confirmed by its owner",
                                    "get the owner's date in writing, then set confirmed: true; otherwise list it as a risk"))
        if not (it.get("risks") or []) and itype(it) == "commit":
            issues.append(Issue("info", iid, "commit item has no risks listed",
                                "add one or two risks, each with mitigation and owner"))
        dod = {str(x).strip().lower() for x in (it.get("dod_items") or [])}
        missing_std = STANDARD_DOD - dod
        if missing_std:
            issues.append(Issue("info", iid, f"DoD missing default items: {', '.join(sorted(missing_std))}",
                                f"add {', '.join(sorted(missing_std))} to dod_items or note why they do not apply"))

    vh = plan.get("velocity_history_pts") or []
    if vh:
        if not isinstance(vh, list):
            raise BadInput("velocity_history_pts must be a list of numbers")
        vals = [num(v, "velocity_history_pts") for v in vh]
        vals = [v for v in vals if v is not None]
        if vals:
            avg = sum(vals) / len(vals)
            commit_pts = sum(num(i.get("estimated_pts"), "estimated_pts") or 0 for i in items if itype(i) == "commit")
            if commit_pts > avg * 1.05:
                issues.append(Issue("warn", "(velocity)",
                                    f"commit {commit_pts:g} pts > average velocity {avg:.0f} pts of the last {len(vals)} sprints (+5% tolerance, {HEUR})",
                                    f"trim commits to about {avg:.0f} pts"))
    return issues


def audit(plan: dict[str, Any]) -> dict[str, Any]:
    issues = check_goal(plan)
    cap_issues, total = check_capacity(plan)
    issues += cap_issues
    issues += check_items(plan, total)
    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in issues:
        sev[i.severity] += 1
    items = plan["items"]

    def hrs(t: str) -> float:
        return sum(num(i.get("estimated_hours"), "estimated_hours") or 0 for i in items if itype(i) == t)

    rank = {"fail": 0, "warn": 1, "info": 2}
    ordered = sorted(issues, key=lambda i: rank[i.severity])
    actions = [f"{i.item}: {i.fix}" for i in ordered if i.severity != "info"][:3]
    ch, sh = hrs("commit"), hrs("stretch")
    if sev["fail"] or sev["warn"]:
        verdict = f"FIX {sev['fail'] + sev['warn']} issues ({sev['fail']} fail, {sev['warn']} warn)"
    else:
        verdict = "PASS"
    return {
        "verdict": verdict,
        "read": {"items": len(items), "team_members": len((plan.get("capacity") or {}).get("team_members") or []),
                 "velocity_sprints": len(plan.get("velocity_history_pts") or [])},
        "sprint_name": plan.get("sprint_name", ""),
        "dates": plan.get("dates", ""),
        "goal": plan.get("goal", ""),
        "total_available_hours": total,
        "commit_count": sum(1 for i in items if itype(i) == "commit"),
        "commit_hours": ch,
        "stretch_count": sum(1 for i in items if itype(i) == "stretch"),
        "stretch_hours": sh,
        "total_hours_committed": ch + sh,
        "fill_pct": round(100 * (ch + sh) / total, 1) if total else None,
        "severity_counts": sev,
        "next_actions": actions,
        "issues": [{"severity": i.severity, "item": i.item, "message": i.message, "fix": i.fix} for i in ordered],
    }


def render_text(r: dict[str, Any]) -> str:
    L = [f"# Sprint plan audit: {r['sprint_name'] or '(unnamed)'}", ""]
    rd = r["read"]
    L.append(f"Read: {rd['items']} items, {rd['team_members']} team members, {rd['velocity_sprints']} velocity sprints.")
    L.append(f"Goal: {r['goal'] or '(none)'}")
    fill = f"{r['fill_pct']}%" if r["fill_pct"] is not None else "n/a"
    L.append(f"Capacity {r['total_available_hours']:.0f}h | commits {r['commit_count']} items / {r['commit_hours']:.0f}h | "
             f"stretch {r['stretch_count']} items / {r['stretch_hours']:.0f}h | fill {fill}")
    L.append("")
    if r["issues"]:
        L += ["## Findings", "| Severity | Item | Finding | Fix |", "|---|---|---|---|"]
        for i in r["issues"]:
            L.append(f"| {i['severity']} | {i['item']} | {i['message']} | {i['fix']} |")
        L.append("")
    if r["next_actions"]:
        L.append("## Next actions")
        L += [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
        L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Audit a sprint plan for discipline and capacity",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("input_pos", nargs="?", metavar="PLAN", help="JSON sprint plan (or use --input)")
    p.add_argument("--input", help="JSON sprint plan")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to file instead of stdout")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    path = args.input or args.input_pos
    if not path:
        print("error: give a sprint plan file (positional or --input)", file=sys.stderr)
        return 2
    try:
        plan = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    if not isinstance(plan, dict) or not isinstance(plan.get("items"), list) or not plan["items"] \
            or not all(isinstance(i, dict) for i in plan["items"]) \
            or not isinstance(plan.get("capacity"), dict):
        print("error: input must be a JSON object with a 'capacity' object and a non-empty 'items' list of objects", file=sys.stderr)
        return 2
    try:
        report = audit(plan)
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (args.json or args.format == "json") else render_text(report)
    if args.output:
        Path(args.output).write_text(out, encoding="utf-8")
        print(f"wrote {args.output}", file=sys.stderr)
    else:
        print(out)
    sc = report["severity_counts"]
    return 1 if sc["fail"] or sc["warn"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (TypeError, ValueError, AttributeError, KeyError) as exc:
        print(f"error: input has a field of the wrong type: {exc}", file=sys.stderr)
        sys.exit(2)
