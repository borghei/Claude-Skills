#!/usr/bin/env python3
"""
agent_delegation_scorer.py - Score backlog tickets for AI-agent eligibility
and check planned agent work against human review capacity.

Each ticket gets a 0-100 eligibility score from clarity, risk, blast radius,
verifiability and ticket type, plus hard blocks for sensitive areas. Then
the review hours needed for tickets planned for agents (with a rework
allowance) are compared with the reviewer hours the team actually has.

Stdlib only. Deterministic.

Usage:
    python3 agent_delegation_scorer.py --input backlog.json
    python3 agent_delegation_scorer.py --input backlog.json --format json

Missing ticket fields (risk, blast_radius, test_coverage, type, acceptance
criteria, points) are reported as missing and score 0 for that factor; they
are never filled with a default.

Exit codes:
    0  plan fits review capacity and no policy violations
    1  gate failed: planned agent review load exceeds review capacity, or a
       ticket planned for an agent is scored human-only / hard-blocked
    2  unusable input (missing file, invalid JSON, wrong shape, bad values)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCHEMA = "pm/agents-in-the-team/delegation/v1"
RISK = {"low": 25, "medium": 12, "high": 0}
BLAST = {"isolated": 20, "module": 15, "service": 8, "cross-system": 0, "customer-data": 0}
COVERAGE = {"good": 15, "partial": 8, "none": 0}
TYPE_FIT = {"test": 10, "docs": 10, "dependency-update": 10, "chore": 9, "bug": 8,
            "refactor": 7, "feature": 5, "migration": 2, "spike": 1, "incident": 0,
            "architecture": 0, "security": 3}
HARD_BLOCK_AREAS = {"auth", "payments", "secrets", "pii", "iam", "prod-migration", "crypto"}
HARD_BLOCK_TYPES = {"incident", "architecture"}
RISK_REVIEW_MULT = {"low": 1.0, "medium": 1.5, "high": 2.0}


def fail(msg: str) -> None:
    """Print a one-line message and exit 2 (unusable input)."""
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(2)


def pick(t: dict[str, Any], field: str, table: dict[str, int]) -> str | None:
    """Read an enumerated field; None when absent, exit 2 when not in the table."""
    if t.get(field) in (None, ""):
        return None
    val = str(t[field]).lower()
    if val not in table:
        fail(f"ticket {t.get('id', '?')}: {field} must be one of {', '.join(table)}")
    return val


def score_ticket(t: dict[str, Any], model: dict[str, float]) -> dict[str, Any]:
    """Score one ticket and estimate its review hours."""
    if not isinstance(t, dict):
        fail(f"each ticket must be an object, got {type(t).__name__}")
    tid = str(t.get("id", "?"))
    risk = pick(t, "risk", RISK)
    blast = pick(t, "blast_radius", BLAST)
    cov = pick(t, "test_coverage", COVERAGE)
    ttype = pick(t, "type", TYPE_FIT)
    acs = t.get("acceptance_criteria") or []
    if not isinstance(acs, list):
        fail(f"ticket {tid}: acceptance_criteria must be a list")
    reasons: list[str] = []
    fixes: list[str] = []
    missing = [f for f, v in (("risk", risk), ("blast_radius", blast),
                              ("test_coverage", cov), ("type", ttype)) if v is None]
    for f in missing:
        reasons.append(f"{f} not given - scored 0 for that factor")
        fixes.append(f"set '{f}' on {tid} (one of: "
                     + ", ".join({"risk": RISK, "blast_radius": BLAST, "test_coverage": COVERAGE,
                                  "type": TYPE_FIT}[f]) + ")")

    touches_raw = t.get("touches")
    if touches_raw is not None and (not isinstance(touches_raw, list)
                                    or not all(isinstance(x, str) for x in touches_raw)):
        fail(f"ticket {tid}: touches must be a list of strings")
    for fld in ("points", "est_review_hours"):
        v = t.get(fld)
        if v not in (None, ""):
            if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                fail(f"ticket {tid}: {fld} must be a number of 0 or more")
    asg = t.get("planned_assignee")
    if asg not in (None, "") and str(asg).lower() not in ("agent", "human"):
        fail(f"ticket {tid}: planned_assignee must be 'agent' or 'human'")
    ac_pts = 20 if len(acs) >= 2 else (10 if len(acs) == 1 else 0)
    if ac_pts < 20:
        reasons.append(f"{len(acs)} acceptance criteria - agents need 2+ checkable criteria")
        fixes.append(f"add {2 - len(acs)} more checkable acceptance criteria to {tid} "
                     "(a test name, a command, an observable value)")
    ctx_pts = (5 if t.get("context_links") else 0) + (5 if t.get("constraints") else 0)
    if ctx_pts < 10:
        reasons.append("missing context links or constraints (files, patterns, do-not-touch)")
        fixes.append(f"add to {tid}: " + " and ".join(
            x for x, k in (("context_links (paths to start from)", "context_links"),
                           ("constraints (do not touch, scope ceiling)", "constraints"))
            if not t.get(k)))
    score = ac_pts + ctx_pts + RISK.get(risk, 0) + BLAST.get(blast, 0) \
        + COVERAGE.get(cov, 0) + TYPE_FIT.get(ttype, 0)
    if risk not in (None, "low"):
        reasons.append(f"{risk} risk")
    if blast is not None and BLAST[blast] <= 8:
        reasons.append(f"blast radius '{blast}'")
        fixes.append(f"split {tid} so each piece stays inside one module (blast radius is '{blast}')")
    if cov == "none":
        reasons.append("no automated tests to verify the change")
        fixes.append(f"add tests around the code {tid} touches before delegating it")

    touches = {str(x).lower() for x in touches_raw or []}
    blocked = sorted(touches & HARD_BLOCK_AREAS)
    if blocked:
        reasons.append("hard block: touches " + ", ".join(blocked))
        fixes.append(f"assign {tid} to a human, or remove the {', '.join(blocked)} work from it")
    if ttype in HARD_BLOCK_TYPES:
        blocked.append(ttype)
        reasons.append(f"hard block: type '{ttype}' needs human judgement")
        fixes.append(f"assign {tid} to a human")

    if blocked:
        band = "human-only"
    elif score >= 75:
        band = "agent-eligible"
    elif score >= 50:
        band = "agent-assisted"
    else:
        band = "human-only"

    pts_given = t.get("points") not in (None, "")
    if t.get("est_review_hours") is not None:
        try:
            review = float(t["est_review_hours"])
        except (TypeError, ValueError):
            fail(f"ticket {tid}: est_review_hours must be a number")
    else:
        if not pts_given:
            reasons.append("points not given - review hours estimated as 1 point")
            fixes.append(f"add 'points' (or est_review_hours) to {tid}")
        try:
            pts = float(t.get("points") or 1)
        except (TypeError, ValueError):
            fail(f"ticket {tid}: points must be a number")
        review = (model["base_hours"] + model["hours_per_point"] * pts) \
            * RISK_REVIEW_MULT.get(risk or "high", 2.0)
    review = round(review * (1 + model["rework_allowance"]), 2)
    planned = str(t.get("planned_assignee", "")).lower()
    return {"id": tid, "title": t.get("title", ""), "type": ttype or "missing", "score": score,
            "band": band, "planned_assignee": planned or "unplanned", "review_hours": review,
            "reasons": reasons or ["clear, low-risk, verifiable"], "fixes": fixes}


def analyze(doc: dict[str, Any]) -> dict[str, Any]:
    """Score the backlog and run the review-capacity gate."""
    tickets = doc.get("tickets")
    if not isinstance(tickets, list) or not tickets:
        fail("input needs a non-empty 'tickets' list")
    team = doc.get("team", {}) or {}
    if not isinstance(team, dict):
        fail("'team' must be an object")
    reviewers = team.get("reviewers") or []
    if not isinstance(reviewers, list) or not all(isinstance(r, dict) for r in reviewers):
        fail("team.reviewers must be a list of objects")
    try:
        hours = sum(float(r.get("review_hours_per_sprint", 0)) for r in reviewers)
        util = float(team.get("max_review_utilization", 0.8))
        m = team.get("review_model", {}) or {}
        if not isinstance(m, dict):
            raise TypeError
        model = {"base_hours": float(m.get("base_hours", 0.5)),
                 "hours_per_point": float(m.get("hours_per_point", 0.5)),
                 "rework_allowance": float(m.get("rework_allowance", 0.3))}
    except (TypeError, ValueError):
        fail("team.reviewers[].review_hours_per_sprint, max_review_utilization and "
             "review_model values must be numbers")
    if hours <= 0:
        fail("team.reviewers must list at least one reviewer with review_hours_per_sprint > 0")
    rows = [score_ticket(t, model) for t in tickets]
    rows.sort(key=lambda r: (-r["score"], r["id"]))

    planned = [r for r in rows if r["planned_assignee"] == "agent"]
    if not planned and not any(r["planned_assignee"] != "unplanned" for r in rows):
        planned = [r for r in rows if r["band"] == "agent-eligible"]
    need = round(sum(r["review_hours"] for r in planned), 2)
    budget = round(hours * util, 2)
    violations = [f"{r['id']} planned for an agent but scored {r['band']}"
                  for r in planned if r["band"] == "human-only"]
    warnings = [f"{r['id']} planned for an agent but scored agent-assisted - tighten the "
                "ticket or have a human lead with the agent drafting"
                for r in planned if r["band"] == "agent-assisted"]
    blocking = list(violations)
    actions: list[str] = []
    if need > budget:
        blocking.append(f"agent work needs {need} review hours; budget is {budget} "
                        f"({hours} reviewer hours x {util} max utilization) - cut "
                        f"{round(need - budget, 2)} hours of agent work or add reviewers")
    cut = round(need - budget, 2)
    if need > budget:
        actions.append(f"cut {cut} review hours of agent work: move the lowest-scoring planned "
                       f"tickets ({', '.join(r['id'] for r in sorted(planned, key=lambda r: r['score'])[:3])}) "
                       "to humans, or add reviewer hours")
    for r in planned:
        if r["band"] == "human-only":
            actions.append(f"reassign {r['id']} to a human ({'; '.join(r['reasons'][-1:])})")
        elif r["band"] == "agent-assisted" and r["fixes"]:
            actions.append(r["fixes"][0])
    return {"team": team.get("name", ""), "tickets_read": len(tickets),
            "reviewers_read": len(reviewers), "next_actions": actions[:3], "sprint": doc.get("sprint", ""),
            "reviewer_hours": hours, "review_budget": budget, "planned_agent_tickets":
            [r["id"] for r in planned], "planned_review_hours": need,
            "utilization": round(need / hours, 2), "review_model": model,
            "tickets": rows, "warnings": warnings, "blocking": blocking, "passed": not blocking}


def render_text(res: dict[str, Any]) -> str:
    """Render the analysis as markdown text, verdict line first."""
    n = len(res["blocking"])
    verdict = "PASS" if res["passed"] else f"FIX {n} issue{'s' if n != 1 else ''}"
    out = [verdict, "",
           f"# Agent Delegation Plan: {res['team'] or 'team'} {res['sprint']}".rstrip(), "",
           f"Read {res['tickets_read']} tickets and {res['reviewers_read']} reviewers.", "",
           "| Ticket | Type | Score | Band | Planned | Review h | Reasons |",
           "|--------|------|-------|------|---------|----------|---------|"]
    for r in res["tickets"]:
        out.append(f"| {r['id']} | {r['type']} | {r['score']} | {r['band']} | "
                   f"{r['planned_assignee']} | {r['review_hours']} | {'; '.join(r['reasons'])} |")
    out += ["", "## Review capacity", "",
            f"- Reviewer hours this sprint: {res['reviewer_hours']}",
            f"- Review budget (after utilization cap): {res['review_budget']}",
            f"- Planned agent tickets: {', '.join(res['planned_agent_tickets']) or 'none'}",
            f"- Review hours needed (incl. {int(res['review_model']['rework_allowance'] * 100)}% "
            f"rework allowance): {res['planned_review_hours']} "
            f"({int(res['utilization'] * 100)}% of reviewer hours)", "", "## Gate", "",
            "**PASS**" if res["passed"] else "**FAIL**"]
    out += [f"- warning: {w}" for w in res["warnings"]]
    out += [f"- {b}" for b in res["blocking"]]
    fixes = [f for r in res["tickets"] if r["planned_assignee"] == "agent" for f in r["fixes"]]
    if fixes:
        out += ["", "## Fixes for planned agent tickets", ""] + [f"- {f}" for f in fixes]
    if res["next_actions"]:
        out += ["", "## Next actions (by impact)", ""] + \
            [f"{i}. {a}" for i, a in enumerate(res["next_actions"], 1)]
    return "\n".join(out) + "\n"


def main() -> None:
    """CLI entry point."""
    ap = argparse.ArgumentParser(
        description="Score tickets for agent eligibility and check review capacity.",
        epilog="Exit codes: 0 pass, 1 gate failed (over review capacity or policy "
               "violation), 2 unusable input.")
    ap.add_argument("--input", required=True, help="backlog JSON (see assets/)")
    ap.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                    help="output format (default: text; 'markdown' is an alias)")
    ap.add_argument("--json", action="store_true", help="alias for --format json")
    ap.add_argument("--output", help="write to this file instead of stdout")
    args = ap.parse_args()
    try:
        doc = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except FileNotFoundError:
        fail(f"input file not found: {args.input}")
    except json.JSONDecodeError as exc:
        fail(f"invalid JSON in {args.input}: {exc}")
    except (OSError, UnicodeDecodeError) as exc:
        fail(f"cannot read {args.input}: {exc}")
    if not isinstance(doc, dict):
        fail("top-level JSON must be an object")
    res = analyze(doc)
    text = (json.dumps({"schema": SCHEMA, "generated_at": str(doc.get("as_of", "")),
                        "data": res}, indent=2) + "\n") if (args.json or args.format == "json") \
        else render_text(res)
    try:
        if args.output:
            Path(args.output).write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
    except OSError as exc:
        fail(f"cannot write output: {exc}")
    sys.exit(0 if res["passed"] else 1)


if __name__ == "__main__":
    main()
