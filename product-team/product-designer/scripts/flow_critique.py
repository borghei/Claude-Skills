#!/usr/bin/env python3
"""
Flow Critique

Reads a wireframe or screen-flow description (JSON) and flags structural
problems: dead ends, screens with no way back or out, competing primary
actions, a main task that takes too many steps, long forms, destructive
actions without confirmation, unlabeled icons and screens with no purpose.

Thresholds (--max-steps, --max-fields) are internal heuristics, not published
limits; set them to your product's own budget.

Uses ONLY Python standard library.

Usage:
    python flow_critique.py flow.json
    python flow_critique.py flow.json --max-steps 4 --max-fields 6 --format json

Flow file shape:
    {"name": "...", "main_task": {"start": "id", "goal": "id"},
     "screens": [{"id": "s1", "purpose": "...", "terminal": false, "kind": "confirm",
                  "elements": [{"type": "button|link|icon|field|back|close|text",
                                "label": "...", "target": "screen id | back | exit",
                                "primary": true, "destructive": true}]}]}

Exit codes:
    0  no findings
    1  findings to act on
    2  unusable input (missing, empty, not a flow object, no screens, bad shape)
"""

import argparse
import json
import os
import re
import sys
from collections import deque
from typing import Dict, List

DESTRUCTIVE_WORDS = re.compile(r"\b(delete|remove|erase|discard|cancel (my )?(plan|subscription|account)|close account|reset all)\b", re.I)
BACK_TARGETS = {"back", "exit", "home", "close"}
ELEMENT_TYPES = {"button", "link", "icon", "field", "back", "close", "text", "tab", "menu"}


class InputError(Exception):
    """Raised for a flow file that cannot be read; reported with exit code 2."""


def load_flow(path: str) -> Dict:
    if not os.path.isfile(path):
        raise InputError(f"file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {path}: {exc}")
    if not raw.strip():
        raise InputError(f"{path} is empty")
    try:
        flow = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise InputError(f"{path} is not valid JSON ({exc.msg} at line {exc.lineno})")
    if not isinstance(flow, dict):
        raise InputError("flow file must be a JSON object with a 'screens' list")
    screens = flow.get("screens")
    if not isinstance(screens, list) or not screens:
        raise InputError("flow needs a non-empty 'screens' list")
    seen = set()
    for i, s in enumerate(screens, 1):
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"].strip():
            raise InputError(f"screen {i} needs a text 'id'")
        if s["id"] in seen:
            raise InputError(f"duplicate screen id '{s['id']}'")
        seen.add(s["id"])
        els = s.get("elements", [])
        if not isinstance(els, list) or not all(isinstance(e, dict) for e in els):
            raise InputError(f"screen '{s['id']}': 'elements' must be a list of objects")
        for e in els:
            t = e.get("type")
            if not isinstance(t, str) or t not in ELEMENT_TYPES:
                raise InputError(f"screen '{s['id']}': element type {t!r} must be one of {sorted(ELEMENT_TYPES)}")
            if "target" in e and not isinstance(e["target"], str):
                raise InputError(f"screen '{s['id']}': element target must be text, got {e['target']!r}")
            for flag in ("primary", "destructive", "confirm"):
                if flag in e and not isinstance(e[flag], bool):
                    raise InputError(f"screen '{s['id']}': element '{flag}' must be true or false, got {e[flag]!r}")
    mt = flow.get("main_task")
    if mt is not None and not (isinstance(mt, dict) and isinstance(mt.get("start"), str) and isinstance(mt.get("goal"), str)):
        raise InputError("'main_task' must be an object with text 'start' and 'goal' screen ids")
    if mt and (mt["start"] not in seen or mt["goal"] not in seen):
        raise InputError("'main_task' start/goal must name screens that exist in 'screens'")
    return flow


def _label(e: Dict) -> str:
    return (e.get("label") or "").strip() if isinstance(e.get("label"), str) else ""


def shortest_path(screens: Dict[str, Dict], start: str, goal: str):
    prev = {start: None}
    q = deque([start])
    while q:
        cur = q.popleft()
        if cur == goal:
            path = []
            while cur is not None:
                path.append(cur)
                cur = prev[cur]
            return path[::-1]
        for e in screens[cur].get("elements", []):
            t = e.get("target")
            if isinstance(t, str) and t in screens and t not in prev:
                prev[t] = cur
                q.append(t)
    return None


def analyse(flow: Dict, max_steps: int, max_fields: int) -> Dict:
    screens = {s["id"]: s for s in flow["screens"]}
    findings: List[Dict] = []
    start = (flow.get("main_task") or {}).get("start")

    def add(rule, screen, quote, fix):
        findings.append({"rule": rule, "screen": screen, "input": quote, "fix": fix,
                         "source": "internal heuristic"})

    for sid, s in screens.items():
        els = s.get("elements", [])
        terminal = bool(s.get("terminal"))
        purpose = s.get("purpose")
        if not isinstance(purpose, str) or not purpose.strip():
            add("no-purpose", sid, "purpose is missing or blank",
                f"Write one sentence for '{sid}': what the user came here to do or learn.")
        targets = [e.get("target") for e in els if isinstance(e.get("target"), str)]
        for t in targets:
            if t not in screens and t not in BACK_TARGETS:
                add("broken-target", sid, f"target '{t}'",
                    f"Point the element at an existing screen id, 'back' or 'exit' (unknown: '{t}').")
        if not terminal and not targets:
            add("dead-end", sid, f"{len(els)} element(s), none with a target",
                f"Add a primary action on '{sid}' that leads forward, or mark it \"terminal\": true if the flow really ends here.")
        has_out = any(
            (e.get("type") in ("back", "close")) or (isinstance(e.get("target"), str) and e["target"] in BACK_TARGETS)
            for e in els)
        if not terminal and sid != start and not has_out:
            add("no-way-back", sid, "no back, close or exit element",
                f"Add a back or close control on '{sid}' (target 'back' or 'exit') so users can leave without finishing.")
        primaries = [e for e in els if e.get("primary") is True]
        if len(primaries) > 1:
            names = ", ".join(repr(_label(e) or e.get("type")) for e in primaries)
            add("multiple-primary", sid, f"{len(primaries)} primary actions: {names}",
                f"Keep one primary action on '{sid}'; restyle the others as secondary or move them to another screen.")
        fields = [e for e in els if e.get("type") == "field"]
        if len(fields) > max_fields:
            add("form-over-budget", sid, f"{len(fields)} fields, budget {max_fields}",
                f"Cut '{sid}' to {max_fields} fields: drop optional ones, defer them to later, or split into two steps.")
        for e in els:
            if e.get("type") == "icon" and not _label(e):
                add("unlabeled-icon", sid, f"icon with target {e.get('target')!r} has no label",
                    f"Give the icon on '{sid}' a text label or an accessible name (for example 'Settings').")
            destructive = e.get("destructive") is True or bool(DESTRUCTIVE_WORDS.search(_label(e)))
            if destructive and e.get("destructive") is not False and s.get("kind") != "confirm":
                tgt = screens.get(e.get("target")) if isinstance(e.get("target"), str) else None
                confirmed = e.get("confirm") is True or (tgt is not None and (tgt.get("kind") == "confirm"))
                if not confirmed:
                    add("destructive-no-confirm", sid, f"'{_label(e) or e.get('type')}' is destructive with no confirmation step",
                        f"Route '{_label(e) or e.get('type')}' through a confirm screen (\"kind\": \"confirm\") that names what is lost, or offer undo.")

    task = {"checked": False}
    mt = flow.get("main_task")
    if mt:
        path = shortest_path(screens, mt["start"], mt["goal"])
        task = {"checked": True, "start": mt["start"], "goal": mt["goal"], "budget": max_steps}
        if path is None:
            task["steps"] = None
            add("goal-unreachable", mt["start"], f"no route from '{mt['start']}' to '{mt['goal']}'",
                f"Add a path of targets from '{mt['start']}' to '{mt['goal']}'; check for missing or misspelled targets.")
        else:
            steps = len(path) - 1
            task["steps"] = steps
            task["path"] = path
            if steps > max_steps:
                add("steps-over-budget", mt["start"],
                    f"{steps} steps ({' > '.join(path)}), budget {max_steps}",
                    f"Remove {steps - max_steps} step(s): merge adjacent screens, prefill known values, or skip optional screens on the main route.")
    return {"screens": len(screens), "elements": sum(len(s.get("elements", [])) for s in screens.values()),
            "task": task, "findings": findings}


def render_text(name: str, res: Dict) -> str:
    out = [f"Flow critique: {name}",
           f"Read {res['screens']} screens, {res['elements']} elements."]
    t = res["task"]
    if t["checked"]:
        s = t.get("steps")
        out.append(f"Main task '{t['start']}' -> '{t['goal']}': " + (f"{s} steps (budget {t['budget']})" if s is not None else "no route"))
    else:
        out.append("Main task: not given, so step count and reachability were not checked.")
    fs = res["findings"]
    if fs:
        out.append("")
        out.append("FINDINGS")
        for i, f in enumerate(fs, 1):
            out.append(f"  {i}. [{f['rule']}] screen '{f['screen']}': {f['input']}")
            out.append(f"     Rule: {f['rule']} ({f['source']})")
            out.append(f"     Fix: {f['fix']}")
        out.append("")
        counts: Dict[str, int] = {}
        for f in fs:
            counts[f["rule"]] = counts.get(f["rule"], 0) + 1
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:3]
        out.append("NEXT ACTIONS")
        for i, (rule, n) in enumerate(top, 1):
            out.append(f"  {i}. Resolve {n} '{rule}' finding(s)")
        out.append(f"FIX {len(fs)} issue(s)")
    else:
        out.append("PASS")
    return "\n".join(out)


def main() -> int:
    p = argparse.ArgumentParser(description="Critique a screen flow for dead ends, missing exits, competing primaries, long routes, long forms, unconfirmed destructive actions, unlabeled icons and missing purposes.")
    p.add_argument("input", nargs="?", help="flow JSON file")
    p.add_argument("--input", dest="input_opt", help="flow JSON file (alternative to positional)")
    p.add_argument("--max-steps", type=int, default=5, help="steps allowed on the main task (internal heuristic, default 5)")
    p.add_argument("--max-fields", type=int, default=6, help="fields allowed on one screen (internal heuristic, default 6)")
    p.add_argument("--format", choices=["text", "json"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    a = p.parse_args()
    path = a.input or a.input_opt
    try:
        if not path:
            raise InputError("no flow file given (pass a path)")
        if a.max_steps < 1 or a.max_fields < 1:
            raise InputError("--max-steps and --max-fields must be at least 1")
        flow = load_flow(path)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    name = flow.get("name") if isinstance(flow.get("name"), str) else os.path.basename(path)
    res = analyse(flow, a.max_steps, a.max_fields)
    verdict = f"FIX {len(res['findings'])} issue(s)" if res["findings"] else "PASS"
    if a.format == "json" or a.json:
        print(json.dumps({"flow": name, "verdict": verdict, **res}, indent=2))
    else:
        print(render_text(name, res))
    return 1 if res["findings"] else 0


if __name__ == "__main__":
    sys.exit(main())
