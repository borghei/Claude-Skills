#!/usr/bin/env python3
"""
ost_validator.py - Audit an Opportunity Solution Tree (outcome quality,
opportunity-vs-solution discipline, solution diversity, assumption-test
coverage, freshness). Every finding quotes the input and gives a fix.

Stdlib only, no network.

Usage:
    python3 ost_validator.py ost.json
    python3 ost_validator.py --input ost.json --format json
    python3 ost_validator.py ost.json --output report.md

Exit codes: 0 clean (info notes only), 1 at least one fail or warn finding,
2 unusable input (missing file, invalid JSON, wrong shape, empty tree).

Input schema (the tree is read as-is; flags are checked against the text):
{
  "tree_name": "Activation Q3",
  "as_of": "2026-05-27",            # optional; defaults to today (reported)
  "last_updated": "2026-05-20",
  "outcome": {"statement": "Lift W1 activation from 28% to 40% by end of Q3",
              "is_measurable": true, "is_behavioral_or_business": true,
              "is_bounded": true, "team_can_influence": true},
  "opportunities": [{
      "id": "O1", "statement": "...", "is_customer_phrased": true,
      "has_evidence": true, "evidence_sources": ["interview-007"],
      "solutions": [{"id": "O1-S1", "statement": "...",
          "is_solution_not_opportunity": true,
          "assumption_tests": [{"description": "...", "time_bounded": true,
                                "success_criterion_defined": true}]}]}]
}
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

BUILD_VERBS = {"add", "build", "create", "implement", "launch", "integrate", "redesign",
               "replace", "ship", "introduce", "enable", "develop", "migrate", "automate"}
OUTPUT_WORDS = ("ship", "build", "launch", "release", "deliver")
TIME_RE = re.compile(r"\b(q[1-4]|h[12]|by |within|week|month|quarter|day|20\d\d)", re.I)


class BadInput(Exception):
    pass


def issue(sev: str, loc: str, quote: str, rule: str, fix: str) -> dict[str, str]:
    return {"severity": sev, "location": loc, "quote": quote, "rule": rule, "fix": fix}


def parse_date(s: Any) -> date | None:
    try:
        return datetime.strptime(str(s), "%Y-%m-%d").date()
    except ValueError:
        return None


def need_dict(v: Any, what: str) -> dict:
    if not isinstance(v, dict):
        raise BadInput(f"{what} must be an object, got {type(v).__name__}")
    return v


def need_list(v: Any, what: str) -> list:
    if v is None:
        return []
    if not isinstance(v, list):
        raise BadInput(f"{what} must be a list, got {type(v).__name__}")
    return v


def check_outcome(o: dict[str, Any]) -> list[dict]:
    out = []
    stmt = str(o.get("statement", "")).strip()
    if not stmt:
        return [issue("fail", "outcome", "", "an outcome statement is required",
                      'add one, e.g. "Lift week-1 activation from 28% to 40% by end of Q3"')]
    q = stmt
    if not o.get("is_measurable") or not re.search(r"\d", stmt):
        out.append(issue("fail", "outcome", q,
                         "outcome must be measurable (flag set and a number in the text)",
                         "state baseline and target as numbers, e.g. 'from X% to Y%'"))
    if not o.get("is_behavioral_or_business"):
        out.append(issue("fail", "outcome", q, "outcome must be a behavior or business change, not an output",
                         "name the customer behavior or metric that should move"))
    if not o.get("is_bounded") or not TIME_RE.search(stmt):
        out.append(issue("warn", "outcome", q, "outcome must be time-bounded (flag set and a date/period in the text)",
                         "add a deadline such as 'by end of Q3'"))
    if not o.get("team_can_influence"):
        out.append(issue("warn", "outcome", q, "team must be able to influence the outcome directly",
                         "pick a metric one level closer to the team's work"))
    hit = [w for w in OUTPUT_WORDS if re.search(rf"\b{w}\w*", stmt.lower())]
    if hit:
        out.append(issue("warn", "outcome", q, f"output language ('{hit[0]}') in the outcome",
                         "rewrite as the behavior or metric change the output should cause"))
    return out


def check_opportunities(opps: list[dict]) -> list[dict]:
    out = []
    if not opps:
        return [issue("fail", "opportunities", "", "a tree needs opportunities under the outcome",
                      "add 3-7 customer needs drawn from interviews, tickets or analytics")]
    if len(opps) > 8:
        out.append(issue("warn", "opportunities", f"{len(opps)} opportunities",
                         "more than 8 (heuristic: 3-7 per outcome)", "cluster similar ones and keep the top 3-7"))
    elif len(opps) < 2:
        out.append(issue("info", "opportunities", f"{len(opps)} opportunity",
                         "fewer than 2 (heuristic: 3+ gives real choice)", "add rival needs from your interview notes"))
    for opp in opps:
        oid = opp.get("id", "?")
        st = str(opp.get("statement", "")).strip()
        loc = f"opp:{oid}"
        if not st:
            out.append(issue("fail", loc, "", "opportunity has no statement", "write the customer need in their words"))
            continue
        words = st.lower().split()
        first = words[0] if words else ""
        if first in BUILD_VERBS:
            out.append(issue("warn", loc, st, f"starts with build verb '{first}', so it reads as a solution",
                             "ask 'why would a customer want that?' and write the answer, e.g. "
                             "'Admins want to ...'"))
        elif not opp.get("is_customer_phrased"):
            out.append(issue("warn", loc, st, "not marked customer-phrased",
                             "rephrase as the customer's need or pain, then set is_customer_phrased"))
        sources = opp.get("evidence_sources") or []
        if not isinstance(sources, list):
            raise BadInput(f"opp {oid}: evidence_sources must be a list")
        if not sources:
            out.append(issue("warn", loc, st, "no evidence sources listed",
                             "cite interviews, tickets or funnel data (e.g. 'interview-007')"))
        elif not opp.get("has_evidence"):
            out.append(issue("warn", loc, st, "sources listed but has_evidence not set",
                             "confirm the sources support the need, then set has_evidence"))
    return out


def check_solutions_and_tests(opps: list[dict]) -> list[dict]:
    out = []
    for opp in opps:
        oid = opp.get("id", "?")
        sols = need_list(opp.get("solutions"), f"opp {oid} solutions")
        if not sols:
            out.append(issue("warn", f"opp:{oid}", str(opp.get("statement", "")),
                             "opportunity has no solutions", "brainstorm 3 distinct ways to address it"))
            continue
        if len(sols) == 1:
            out.append(issue("warn", f"opp:{oid}", str(need_dict(sols[0], "solution").get("statement", "")),
                             "only 1 solution (heuristic: 3+ avoids defending a favourite)",
                             "ask 'what if we could not build this?' and add two alternatives"))
        elif len(sols) > 6:
            out.append(issue("info", f"opp:{oid}", f"{len(sols)} solutions",
                             "more than 6 (heuristic: 3-5)", "pick the top few before testing"))
        for sol in sols:
            sol = need_dict(sol, "solution")
            sid = sol.get("id", "?")
            loc = f"opp:{oid}/sol:{sid}"
            sst = str(sol.get("statement", ""))
            if not sol.get("is_solution_not_opportunity"):
                out.append(issue("info", loc, sst, "not confirmed as a solution rather than a need",
                                 "check it names something to build, then set is_solution_not_opportunity"))
            tests = need_list(sol.get("assumption_tests"), f"sol {sid} assumption_tests")
            if not tests:
                out.append(issue("warn", loc, sst, "no assumption tests",
                                 "name the riskiest assumption and a cheap test, e.g. "
                                 "'5-user prototype test: 4 of 5 finish unaided within a week'"))
            for t in tests:
                t = need_dict(t, "assumption test")
                d = str(t.get("description", ""))
                if not t.get("time_bounded"):
                    out.append(issue("warn", loc, d, "test is not time-bounded",
                                     "add a time box, e.g. 'run within 5 working days'"))
                if not t.get("success_criterion_defined"):
                    out.append(issue("warn", loc, d, "test has no success criterion",
                                     "state the pass threshold, e.g. '4 of 5 users complete'"))
    return out


def check_freshness(tree: dict[str, Any], today: date) -> list[dict]:
    raw = tree.get("last_updated")
    if not raw:
        return [issue("info", "freshness", "", "no last_updated date", 'add "last_updated": "YYYY-MM-DD"')]
    last = parse_date(raw)
    if not last:
        raise BadInput(f"last_updated '{raw}' is not YYYY-MM-DD")
    days = (today - last).days
    if days > 30:
        return [issue("fail", "freshness", f"last_updated {raw}",
                      f"{days} days old (limit 30, heuristic from weekly-cadence practice)",
                      "review the tree against this week's interviews and test results, then update the date")]
    if days > 14:
        return [issue("warn", "freshness", f"last_updated {raw}", f"{days} days old (limit 14)",
                      "update weekly: add new opportunities, record test results")]
    return []


def validate(tree: Any) -> dict[str, Any]:
    tree = need_dict(tree, "tree")
    if "outcome" not in tree and "opportunities" not in tree:
        raise BadInput("not an OST: need an 'outcome' and/or 'opportunities' key")
    outcome = need_dict(tree.get("outcome", {}), "outcome")
    opps = [need_dict(o, "opportunity") for o in need_list(tree.get("opportunities"), "opportunities")]
    as_of_raw = tree.get("as_of")
    today = parse_date(as_of_raw) if as_of_raw else date.today()
    if today is None:
        raise BadInput(f"as_of '{as_of_raw}' is not YYYY-MM-DD")
    issues = (check_outcome(outcome) + check_opportunities(opps)
              + check_solutions_and_tests(opps) + check_freshness(tree, today))
    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in issues:
        sev[i["severity"]] += 1
    sols = [s for o in opps for s in (o.get("solutions") or [])]
    tests = sum(len(s.get("assumption_tests") or []) for s in sols)
    n = sev["fail"] + sev["warn"]
    verdict = "PASS" if n == 0 else f"FIX {n} issue{'s' if n != 1 else ''} ({sev['fail']} fail, {sev['warn']} warn)"
    ranked = [i for i in issues if i["severity"] != "info"]
    ranked.sort(key=lambda i: 0 if i["severity"] == "fail" else 1)
    return {
        "verdict": verdict,
        "tree_name": tree.get("tree_name", ""),
        "as_of": str(today) + ("" if as_of_raw else " (today; no as_of in file)"),
        "read": {"opportunities": len(opps), "solutions": len(sols), "assumption_tests": tests},
        "severity_counts": sev,
        "issues": issues,
        "next_actions": [f"{i['location']}: {i['fix']}" for i in ranked[:3]],
    }


def render_text(r: dict[str, Any]) -> str:
    c = r["read"]
    L = [f"# OST audit: {r['tree_name'] or '(unnamed)'}", "",
         f"Read: {c['opportunities']} opportunities, {c['solutions']} solutions, "
         f"{c['assumption_tests']} assumption tests. As of {r['as_of']}.", "", r["verdict"], ""]
    if r["issues"]:
        L += ["| Severity | Location | Input | Rule | Fix |", "|---|---|---|---|---|"]
        order = {"fail": 0, "warn": 1, "info": 2}
        for i in sorted(r["issues"], key=lambda i: order[i["severity"]]):
            q = f'"{i["quote"]}"' if i["quote"] else "(missing)"
            L.append(f"| {i['severity']} | {i['location']} | {q} | {i['rule']} | {i['fix']} |")
        L.append("")
    if r["next_actions"]:
        L.append("Next actions:")
        L += [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
        L.append("")
    L.append(r["verdict"])
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(description="Validate an Opportunity Solution Tree (JSON)",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("path", nargs="?", help="JSON tree (or use --input)")
    p.add_argument("--input", help="JSON tree")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                   help="text (markdown table, default) or json; 'markdown' is an alias of text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file instead of stdout")
    args = p.parse_args()
    src = args.input or args.path
    if not src:
        print("error: give a tree file (positional or --input)", file=sys.stderr)
        return 2
    try:
        tree = json.loads(Path(src).read_text(encoding="utf-8"))
        report = validate(tree)
    except OSError as e:
        print(f"error: cannot read {src}: {e.strerror or e}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        print(f"error: {src} is not valid JSON: {e}", file=sys.stderr)
        return 2
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    as_json = args.json or args.format == "json"
    out = json.dumps(report, indent=2) if as_json else render_text(report)
    if args.output:
        Path(args.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {args.output}: {report['verdict']}")
    else:
        print(out)
    return 1 if report["severity_counts"]["fail"] + report["severity_counts"]["warn"] else 0


if __name__ == "__main__":
    sys.exit(main())
