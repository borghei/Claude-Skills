#!/usr/bin/env python3
"""Refinement Scorer -- grade backlog stories against INVEST and say what to fix.

Reads a JSON backlog ({"stories": [...]}) and checks each story against the six INVEST
criteria (Independent, Negotiable, Valuable, Estimable, Small, Testable). Every failed
criterion quotes the story's own value, names the rule and threshold, and gives a concrete
fix. The 0-6 count is the number of criteria passed; the thresholds are internal heuristics
(see --help), not an industry standard.

Exit codes: 0 every story is READY, 1 at least one story needs refinement or discovery,
2 unusable input (missing file, invalid JSON, no stories, wrong shape).

Usage:
    python3 refinement_scorer.py backlog.json
    python3 refinement_scorer.py --input backlog.json --format json
    python3 refinement_scorer.py --input backlog.json --format mermaid
    python3 refinement_scorer.py --demo            # labelled DEMO DATA

Standard library only. No network.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from typing import Any

SCHEMA = "pm/backlog-refinement/v2"
DEFAULT_THRESHOLD = 5
DEFAULT_MAX_DAYS = 5.0
DEFAULT_MIN_ACS = 4
MAX_WHAT_CHARS = 800
MIN_WHY_WORDS = 8
MIN_AC_WORDS = 2  # only rejects one-word placeholders; precision is judged by VAGUE_AC, not length

VALUE_KEYWORDS = re.compile(
    r"\b(okr|metric|revenue|retention|churn|adoption|activation|customers?|users?|arr|mrr|"
    r"reduce[sd]?|increase[sd]?|grow|conversion|engagement|cost|risk|compliance|north star|"
    r"nps|tickets?|blocker)\b",
    re.IGNORECASE,
)
VAGUE_AC = re.compile(
    r"^\s*(it works|works|works well|works as expected|users? like it|looks good|is better|"
    r"is cleaner|code is cleaner|done|tested|good|fast|nice|as expected)\W*$",
    re.IGNORECASE,
)
IMPL_AC = re.compile(
    r"\b(endpoint|api|post|get|put|component|table|schema|status code|http|sql|class|function)\b",
    re.IGNORECASE,
)

HEURISTIC_NOTE = (
    "Thresholds are internal heuristics (<=5 days, >=4 observable ACs, WHY >=8 words with an "
    "outcome keyword), not an external benchmark; override with --max-days / --min-acs."
)


def _q(value: Any) -> str:
    text = str(value).replace("\n", " ").strip()
    return '"' + (text if len(text) <= 80 else text[:77] + "...") + '"'


def _as_list(value: Any) -> list[Any]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return value
    return [value]


def score_invest(story: dict[str, Any], max_days: float, min_acs: int) -> dict[str, Any]:
    why = story.get("why")
    why = why.strip() if isinstance(why, str) else ""
    what = story.get("what") or story.get("description") or ""
    what = what.strip() if isinstance(what, str) else ""
    acs = [a for a in _as_list(story.get("acceptance_criteria"))]
    estimate = story.get("estimate_days")
    deps = [d for d in _as_list(story.get("dependencies"))]
    title = story.get("title") or "(untitled)"

    criteria: dict[str, dict[str, Any]] = {}

    def add(name: str, ok: bool, reason: str, fix: str = "") -> None:
        criteria[name] = {"pass": ok, "reason": reason, "fix": "" if ok else fix}

    # Independent
    add(
        "Independent",
        not deps,
        "No declared dependencies" if not deps
        else f"Depends on {', '.join(_q(d) for d in deps)} (rule: no open dependencies)",
        f"Split {_q(title)} so it ships without {', '.join(str(d) for d in deps)}, or schedule it "
        "after those stories are Done and clear the dependency.",
    )

    # Negotiable
    if not what:
        add("Negotiable", False, "WHAT is missing (field 'what' or 'description')",
            "Add 'what': 2-4 sentences of observable behaviour, e.g. 'Users can <action> so that <result>', "
            "without naming tables, endpoints or components.")
    elif len(what) > MAX_WHAT_CHARS:
        add("Negotiable", False,
            f"WHAT is {len(what)} chars (rule: <= {MAX_WHAT_CHARS}), likely prescribes implementation",
            f"Cut WHAT to the outcome in under {MAX_WHAT_CHARS} chars and move design detail to a "
            "separate spike or note.")
    else:
        add("Negotiable", True, f"WHAT is present ({len(what)} chars, <= {MAX_WHAT_CHARS})")

    # Valuable
    words = len(why.split())
    has_kw = bool(VALUE_KEYWORDS.search(why))
    if why and has_kw and words >= MIN_WHY_WORDS:
        add("Valuable", True, f"WHY ({words} words) names a customer or business outcome")
    elif not why:
        add("Valuable", False, "WHY is missing",
            "Add 'why': who is affected and what measurable outcome changes, e.g. "
            "'Reduces <metric> for <user group> by <target>'.")
    else:
        add("Valuable", False,
            f"WHY {_q(why)} has {words} words and "
            f"{'an outcome keyword' if has_kw else 'no customer/metric keyword'} "
            f"(rule: >= {MIN_WHY_WORDS} words and a customer/metric/outcome keyword)",
            f"Rewrite WHY as: 'For <user group>, {title.lower()} so that <outcome>, measured by "
            "<metric> moving from <now> to <target>.'")

    # Estimable
    est_ok = isinstance(estimate, (int, float)) and not isinstance(estimate, bool) and estimate > 0
    if est_ok:
        add("Estimable", True, f"Estimated at {estimate} days")
    elif estimate is None:
        add("Estimable", False, "No estimate_days provided (reported as missing, not scored as zero)",
            "Ask the team for a day estimate and add 'estimate_days'; if they cannot give one, "
            "write a spike story first.")
    else:
        add("Estimable", False, f"estimate_days {_q(estimate)} is not a positive number",
            "Set estimate_days to a number of days greater than 0.")

    # Small
    if not est_ok:
        add("Small", False, "Cannot judge size: no valid estimate",
            f"Get an estimate first; stories over {max_days:g} days need splitting.")
    elif estimate > max_days:
        add("Small", False, f"{estimate} days exceeds the {max_days:g}-day cap",
            f"Split {_q(title)} into vertical slices of <= {max_days:g} days each "
            f"(about {int(-(-estimate // max_days))} slices); see references/invest-and-splitting-guide.md.")
    else:
        add("Small", True, f"{estimate} days is within the {max_days:g}-day cap")

    # Testable
    good, bad = [], []
    for a in acs:
        t = a if isinstance(a, str) else str(a)
        if VAGUE_AC.match(t) or len(t.split()) < MIN_AC_WORDS:
            bad.append(t)
        else:
            good.append(t)
    impl = [t for t in good if IMPL_AC.search(t)]
    if len(good) >= min_acs:
        note = f" ({len(impl)} read like implementation steps, e.g. {_q(impl[0])})" if impl else ""
        add("Testable", True, f"{len(good)} observable acceptance criteria (rule: >= {min_acs}){note}")
    else:
        detail = f"; vague: {', '.join(_q(b) for b in bad[:3])}" if bad else ""
        add("Testable", False,
            f"{len(good)} observable acceptance criteria out of {len(acs)} (rule: >= {min_acs} "
            f"that are not placeholders like 'it works'){detail}",
            f"Write {min_acs - len(good)} more criteria as observable outcomes, e.g. "
            "'Given <state>, when the user <action>, then <visible result within N seconds>'"
            + (f"; replace {_q(bad[0])} with a checkable statement." if bad else "."))

    return {
        "id": story.get("id", "(no id)"),
        "title": title,
        "score": sum(1 for c in criteria.values() if c["pass"]),
        "max_score": 6,
        "criteria": criteria,
    }


def verdict_for_score(score: int, threshold: int) -> str:
    if score >= threshold:
        return "READY"
    if score >= 3:
        return "REFINE"
    return "SEND_TO_DISCOVERY"


def grade_backlog(stories: list[dict[str, Any]], threshold: int,
                  max_days: float = DEFAULT_MAX_DAYS, min_acs: int = DEFAULT_MIN_ACS) -> dict[str, Any]:
    graded = [score_invest(s, max_days, min_acs) for s in stories]
    for g in graded:
        g["verdict"] = verdict_for_score(g["score"], threshold)
    n = len(graded)
    summary = {
        "total_stories": n,
        "ready": sum(1 for g in graded if g["verdict"] == "READY"),
        "refine": sum(1 for g in graded if g["verdict"] == "REFINE"),
        "send_to_discovery": sum(1 for g in graded if g["verdict"] == "SEND_TO_DISCOVERY"),
        "average_score": round(sum(g["score"] for g in graded) / n, 2) if n else 0,
        "threshold": threshold,
    }
    # Next actions: criteria failing in the most stories, ranked.
    counts: dict[str, list[str]] = {}
    for g in graded:
        for name, c in g["criteria"].items():
            if not c["pass"]:
                counts.setdefault(name, []).append(str(g["id"]))
    ranked = sorted(counts.items(), key=lambda kv: -len(kv[1]))[:3]
    actions = [f"Fix {name} on {len(ids)} stor{'y' if len(ids) == 1 else 'ies'}: {', '.join(ids[:5])}"
               for name, ids in ranked]
    return {"stories": graded, "summary": summary, "next_actions": actions, "note": HEURISTIC_NOTE}


def verdict_line(graded: dict[str, Any]) -> str:
    s = graded["summary"]
    not_ready = s["refine"] + s["send_to_discovery"]
    if not_ready == 0:
        return f"PASS: all {s['total_stories']} stories READY (score >= {s['threshold']}/6)"
    return (f"FIX {not_ready} of {s['total_stories']} stories: "
            f"{s['refine']} to refine, {s['send_to_discovery']} back to discovery")


# ============================================================
# Demo data (only behind --demo, labelled)
# ============================================================

DEMO_BACKLOG = {
    "stories": [
        {
            "id": "DEMO-1", "title": "Export search results as CSV",
            "why": "Power users export search results to feed downstream workflows; reduces support tickets from manual copy-paste.",
            "what": "Add a 'Download CSV' button to the search results page that exports the current result set.",
            "acceptance_criteria": [
                "Button is visible on the results page when results exist",
                "Downloaded CSV matches the on-screen columns and order",
                "Export is capped at 10K rows with a notice when truncated",
                "Filename follows search-results-YYYY-MM-DD.csv",
            ],
            "estimate_days": 3, "dependencies": [],
        },
        {
            "id": "DEMO-2", "title": "Implement the new dashboard",
            "why": "Customers want a better dashboard.",
            "what": "Build the new dashboard with all the widgets.",
            "acceptance_criteria": ["It works", "Users like it"],
            "estimate_days": 18, "dependencies": ["DEMO-0"],
        },
    ]
}


# ============================================================
# Formatters
# ============================================================

def _failures(g: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    return [(n, c) for n, c in g["criteria"].items() if not c["pass"]]


def fmt_text(graded: dict[str, Any], demo: bool = False) -> str:
    s = graded["summary"]
    out = ["# Backlog Refinement Report", ""]
    if demo:
        out += ["DEMO DATA: built-in sample, not your backlog.", ""]
    out += [
        f"Read {s['total_stories']} stories. Ready (>= {s['threshold']}/6): {s['ready']}; "
        f"refine (3-{s['threshold'] - 1}): {s['refine']}; back to discovery (0-2): {s['send_to_discovery']}; "
        f"average {s['average_score']}/6.",
        "",
        "| ID | Title | Score | Verdict |",
        "|----|-------|-------|---------|",
    ]
    for g in graded["stories"]:
        out.append(f"| {g['id']} | {g['title']} | {g['score']}/6 | {g['verdict']} |")
    out.append("")
    for g in graded["stories"]:
        fails = _failures(g)
        if not fails:
            continue
        out.append(f"## {g['id']} -- {g['title']} ({g['score']}/6, {g['verdict']})")
        for name, c in fails:
            out.append(f"- {name}: {c['reason']}")
            out.append(f"  Fix: {c['fix']}")
        out.append("")
    if graded["next_actions"]:
        out.append("## Next actions")
        for i, a in enumerate(graded["next_actions"], 1):
            out.append(f"{i}. {a}")
        out.append("")
    out.append(f"Note: {graded['note']}")
    out.append("")
    out.append(verdict_line(graded))
    return "\n".join(out)


def fmt_json(graded: dict[str, Any], demo: bool = False) -> str:
    payload = {
        "schema": SCHEMA,
        "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "demo": demo,
        "verdict": verdict_line(graded),
        "data": graded,
    }
    return json.dumps(payload, indent=2)


def fmt_mermaid(graded: dict[str, Any], demo: bool = False) -> str:
    s = graded["summary"]
    return "\n".join([
        "```mermaid",
        "pie title Backlog Readiness" + (" (DEMO DATA)" if demo else ""),
        f'    "Ready ({s["ready"]})" : {s["ready"]}',
        f'    "Refine ({s["refine"]})" : {s["refine"]}',
        f'    "Send to discovery ({s["send_to_discovery"]})" : {s["send_to_discovery"]}',
        "```",
        verdict_line(graded),
    ])


def fmt_confluence(graded: dict[str, Any], demo: bool = False) -> str:
    esc = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    rows = "\n".join(
        f"<tr><td>{esc(g['id'])}</td><td>{esc(g['title'])}</td><td>{g['score']}/6</td>"
        f"<td>{g['verdict']}</td><td>{esc('; '.join(n + ': ' + c['fix'] for n, c in _failures(g)))}</td></tr>"
        for g in graded["stories"]
    )
    return (f"<h2>Backlog Refinement Report{' (DEMO DATA)' if demo else ''}</h2>\n"
            f"<p>{esc(verdict_line(graded))}</p>\n<table>\n"
            f"<tr><th>ID</th><th>Title</th><th>Score</th><th>Verdict</th><th>Fixes</th></tr>\n{rows}\n</table>")


def fmt_notion(graded: dict[str, Any], demo: bool = False) -> str:
    out = ["## Backlog Refinement Report" + (" (DEMO DATA)" if demo else ""), "",
           f"> {verdict_line(graded)}", "",
           "| ID | Title | Score | Verdict |", "|----|-------|-------|---------|"]
    for g in graded["stories"]:
        out.append(f"| {g['id']} | {g['title']} | {g['score']}/6 | {g['verdict']} |")
    out += ["", "### Action items", ""]
    for g in graded["stories"]:
        for name, c in _failures(g):
            out.append(f"- [ ] {g['id']} {name}: {c['fix']}")
    return "\n".join(out)


def fmt_linear(graded: dict[str, Any], demo: bool = False) -> str:
    out = [f"**Backlog Refinement Report{' (DEMO DATA)' if demo else ''}**", "", verdict_line(graded), ""]
    for g in graded["stories"]:
        out.append(f"- [{g['id']}] {g['title']} -- {g['score']}/6 -- {g['verdict']}")
        for name, c in _failures(g):
            out.append(f"  - {name}: {c['fix']}")
    return "\n".join(out)


FORMATTERS = {
    "text": fmt_text,
    "json": fmt_json,
    "markdown": fmt_text,
    "mermaid": fmt_mermaid,
    "confluence": fmt_confluence,
    "notion": fmt_notion,
    "linear": fmt_linear,
}


# ============================================================
# CLI
# ============================================================

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Grade backlog stories against INVEST; each failure quotes the story and gives a fix. "
                    "Exit 0 all READY, 1 stories need work, 2 unusable input. " + HEURISTIC_NOTE,
        epilog="Example: python3 refinement_scorer.py assets/flawed_backlog.json",
    )
    p.add_argument("path", nargs="?", help="JSON backlog file ({\"stories\": [...]}); same as --input")
    p.add_argument("--input", dest="input", help="JSON backlog file")
    p.add_argument("--demo", action="store_true", help="grade a tiny built-in backlog, labelled DEMO DATA")
    p.add_argument("--format", choices=list(FORMATTERS), default="text",
                   help="text (default, same as markdown), json, mermaid, confluence, notion, linear")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to this file instead of stdout")
    p.add_argument("--threshold", type=int, default=DEFAULT_THRESHOLD,
                   help=f"min INVEST score (0-6) for READY (default {DEFAULT_THRESHOLD})")
    p.add_argument("--max-days", type=float, default=DEFAULT_MAX_DAYS,
                   help=f"largest estimate that counts as Small (default {DEFAULT_MAX_DAYS:g})")
    p.add_argument("--min-acs", type=int, default=DEFAULT_MIN_ACS,
                   help=f"observable acceptance criteria needed for Testable (default {DEFAULT_MIN_ACS})")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    path = args.input or args.path
    if args.json:
        args.format = "json"

    if args.demo:
        backlog = DEMO_BACKLOG
    else:
        if not path:
            print("error: give a backlog file (positional or --input), or --demo", file=sys.stderr)
            return 2
        try:
            if path == "-":
                backlog = json.loads(sys.stdin.read())
            else:
                with open(path, "r", encoding="utf-8-sig") as f:
                    backlog = json.load(f)
        except OSError:
            print(f"error: cannot read input file: {path}", file=sys.stderr)
            return 2
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            print(f"error: {path} is not valid JSON: {e}", file=sys.stderr)
            return 2

    stories = backlog.get("stories") if isinstance(backlog, dict) else None
    if not isinstance(stories, list) or not all(isinstance(s, dict) for s in stories):
        print("error: input must be a JSON object with a 'stories' list of objects", file=sys.stderr)
        return 2
    if not stories:
        print("error: 'stories' is empty, nothing to grade", file=sys.stderr)
        return 2

    graded = grade_backlog(stories, args.threshold, args.max_days, args.min_acs)
    rendered = FORMATTERS[args.format](graded, args.demo)
    if not rendered.endswith("\n"):
        rendered += "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(rendered)
    else:
        sys.stdout.write(rendered)
    s = graded["summary"]
    return 0 if s["refine"] + s["send_to_discovery"] == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (TypeError, ValueError, AttributeError, KeyError) as exc:
        print(f"error: input has a field of the wrong type: {exc}", file=sys.stderr)
        sys.exit(2)
