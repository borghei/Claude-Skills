#!/usr/bin/env python3
"""
metric_tree_designer.py - review a product metric tree (North Star, inputs, drivers, guardrails).

Checks structure and anti-patterns and quotes each offending metric with a fix.
No score is produced: a count of checks passed does not measure whether a tree
is good. The 3-5 inputs/drivers/guardrails ranges are the skill's own
guidance (internal heuristic), not an external benchmark.

Exit codes: 0 no findings, 1 findings, 2 unusable input.

Usage:
    python3 metric_tree_designer.py assets/sample_metric_tree.json
    python3 metric_tree_designer.py --input metric_tree.json --format json

Input schema:
{
  "product_name": "Acme", "as_of": "2026-05-27",
  "north_star": {"name": "...", "definition": "...", "owner": "...",
                 "value_aligned": true, "single_number": true,
                 "can_move_weekly": true, "hard_to_game": true,
                 "is_revenue_or_count_metric": false},
  "inputs": [{"name": "...", "definition": "...", "owner": "...",
              "drivers": [{"name": "...", "owner": "..."}]}],
  "guardrails": [{"name": "...", "owner": "..."}]
}
The five north_star booleans are judgments you make; leave one out and the tool
reports it as undeclared rather than assuming a value.
"""
from __future__ import annotations

import re
from typing import Any

import common
from common import Unusable, finding

VANITY = {"signup": "signups", "signups": "signups", "view": "views", "views": "views", "pageview": "pageviews",
          "pageviews": "pageviews", "click": "clicks", "clicks": "clicks", "download": "downloads",
          "downloads": "downloads", "session": "sessions", "sessions": "sessions", "follower": "followers",
          "followers": "followers", "share": "shares", "shares": "shares", "open": "opens", "opens": "opens",
          "installs": "installs", "install": "installs"}
FLAGS = [("value_aligned", True, "not value aligned", "re-define the metric around the moment a user gets value, not activity"),
         ("single_number", True, "is not a single number", "reduce it to one ratio or count with one definition"),
         ("can_move_weekly", True, "does not move weekly", "pick a shorter-cycle metric or a weekly proxy that the team can steer"),
         ("hard_to_game", True, "is easy to game", "add a guardrail that moves the opposite way if the metric is gamed"),
         ("is_revenue_or_count_metric", False, "is a revenue or top-line count metric",
          "replace with value delivered per active user or account (see references/metric-tree-and-north-star.md)")]


def s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def named(items: Any, label: str) -> list[dict[str, Any]]:
    if items is None:
        return []
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise Unusable(f"'{label}' must be a list of objects")
    return items


def check_owner(f: list, where: str, m: dict) -> None:
    if not s(m.get("owner")):
        f.append(finding("warn", where, f"'{s(m.get('name')) or '(unnamed)'}' has no owner",
                         "every metric needs one owner", "name the single team or role that answers for this number"))


def analyze(tree: Any) -> dict[str, Any]:
    if not isinstance(tree, dict):
        raise Unusable("top level must be a JSON object with 'north_star' and 'inputs'")
    ns = tree.get("north_star")
    inputs = named(tree.get("inputs"), "inputs")
    guards = named(tree.get("guardrails"), "guardrails")
    if not isinstance(ns, dict) and not inputs and not guards:
        raise Unusable("no metric tree found: need at least 'north_star' (object) or 'inputs' (list)")
    f: list[dict[str, str]] = []
    if not isinstance(ns, dict) or not s(ns.get("name")):
        f.append(finding("fail", "north star", "missing or unnamed", "a tree needs one North Star",
                         "name one metric that measures value delivered, e.g. 'weekly active accounts completing the core action'"))
        ns = ns if isinstance(ns, dict) else {}
    else:
        name = s(ns["name"])
        if not s(ns.get("definition")):
            f.append(finding("fail", f"north star '{name}'", "no definition", "undefined metrics diverge across teams",
                             "write the formula: numerator, denominator, window, filters"))
        check_owner(f, "north star", ns)
        for key, want, msg, fix in FLAGS:
            if key not in ns:
                f.append(finding("info", f"north star '{name}'", f"'{key}' not declared", "judgment left blank",
                                 f"set \"{key}\" to true or false after discussing it with the team"))
            elif bool(ns[key]) != want:
                f.append(finding("warn", f"north star '{name}'", f"{key}={ns[key]!r}: {msg}", "North Star quality test (skill guidance)", fix))
        hit = [w for w in re.findall(r"[a-z]+", name.lower()) if w in VANITY]
        if hit:
            f.append(finding("warn", f"north star '{name}'", f"name contains '{hit[0]}'", "activity counts are usually vanity",
                             f"measure what the user achieves, e.g. replace {VANITY[hit[0]]} with completed core actions per active user",
                             "keyword list is an internal heuristic"))
    n = len(inputs)
    if n == 0:
        f.append(finding("fail", "inputs", "no input metrics", "the North Star must decompose into inputs",
                         "add 3-5 input metrics whose product or sum explains the North Star"))
    elif not 3 <= n <= 5:
        names = ", ".join(s(i.get("name")) or "(unnamed)" for i in inputs)[:80]
        f.append(finding("warn", "inputs", f"{n} inputs: {names}", "3-5 inputs keeps the tree steerable",
                         "add inputs to cover the missing drivers" if n < 3 else "merge or drop the weakest inputs until 5 remain",
                         "3-5 (internal heuristic)"))
    seen: dict[str, str] = {}
    for inp in inputs:
        nm = s(inp.get("name")) or "(unnamed)"
        if nm == "(unnamed)":
            f.append(finding("fail", "inputs", "an input has no name", "every metric needs a name", "give it a name"))
        if not s(inp.get("definition")):
            f.append(finding("warn", f"input '{nm}'", "no definition", "undefined metrics diverge", "write numerator, denominator, window"))
        check_owner(f, "input", inp)
        drivers = named(inp.get("drivers"), f"inputs[{nm}].drivers")
        if not drivers:
            f.append(finding("warn", f"input '{nm}'", "no drivers", "inputs need levers a team can pull",
                             "add 3-5 drivers, each owned by one team"))
        elif not 3 <= len(drivers) <= 5:
            f.append(finding("info", f"input '{nm}'", f"{len(drivers)} drivers", "3-5 drivers per input",
                             "add or merge drivers", "3-5 (internal heuristic)"))
        for d in drivers:
            check_owner(f, f"driver of '{nm}'", d)
            seen_key = s(d.get("name")).lower()
            if seen_key in seen and seen[seen_key] != nm:
                f.append(finding("warn", f"driver '{s(d.get('name'))}'", f"appears under '{seen[seen_key]}' and '{nm}'",
                                 "a driver should feed one input", "keep it under the input it moves most; remove or rename the other"))
            seen[seen_key] = nm
    if not guards:
        f.append(finding("fail", "guardrails", "none defined", "growth metrics need counter-metrics",
                         "add 3 guardrails that would worsen if the North Star were gamed (e.g. complaint rate, refund rate, latency)"))
    else:
        if len(guards) < 3:
            f.append(finding("warn", "guardrails", f"{len(guards)} guardrail(s)", "3-5 guardrails (internal heuristic)",
                             "add counter-metrics until there are at least 3"))
        for g in guards:
            check_owner(f, "guardrail", g)
    outline = ["# Metric tree: " + (s(ns.get("name")) or "(no North Star)")]
    for i in inputs:
        outline.append(f"- Input: {s(i.get('name')) or '(unnamed)'} (owner: {s(i.get('owner')) or 'MISSING'})")
        for d in i.get("drivers") or []:
            outline.append(f"  - Driver: {s(d.get('name')) or '(unnamed)'} (owner: {s(d.get('owner')) or 'MISSING'})")
    for g in guards:
        outline.append(f"- Guardrail: {s(g.get('name')) or '(unnamed)'} (owner: {s(g.get('owner')) or 'MISSING'})")
    return {"product": s(tree.get("product_name")), "as_of": s(tree.get("as_of")), "inputs": n,
            "drivers": sum(len(i.get("drivers") or []) for i in inputs), "guardrails": len(guards),
            "findings": f, "outline": "\n".join(outline)}


def main() -> int:
    ap = common.build_parser("Review a product metric tree", __doc__)
    args = ap.parse_args()
    r = analyze(common.load_json(args))
    f = r["findings"]
    verdict, code = common.verdict_line(f)
    actions = [x["fix"] for x in sorted(f, key=lambda x: {"fail": 0, "warn": 1}.get(x["severity"], 2)) if x["severity"] != "info"][:3]
    report = {"verdict": verdict, "read": {"inputs": r["inputs"], "drivers": r["drivers"], "guardrails": r["guardrails"]},
              "findings": f, "next_actions": actions, "artifact_markdown": r["outline"]}
    lines = [f"Metric tree review: {r['product'] or '(unnamed)'} {r['as_of']}".rstrip(),
             f"Read: {r['inputs']} inputs, {r['drivers']} drivers, {r['guardrails']} guardrails", ""]
    lines += common.findings_text(f) or ["No findings."]
    if actions:
        lines += ["", "Next actions:"] + [f"  {i}. {a}" for i, a in enumerate(actions, 1)]
    lines += ["", "Tree:", r["outline"], "", verdict]
    common.emit(args, report, "\n".join(lines))
    return code


if __name__ == "__main__":
    common.run(main)
