#!/usr/bin/env python3
"""
dashboard_designer.py - Audit a metrics dashboard spec for layering, ownership,
comparisons and vanity metrics.

Stdlib only. Reads a JSON spec (file, positional or --input, or "-" for stdin).

Usage:
    python3 dashboard_designer.py dashboard_spec.json
    python3 dashboard_designer.py --input dashboard_spec.json --format json

Exit codes: 0 no fail or warn findings, 1 at least one fail or warn finding,
2 unusable input (missing file, invalid JSON, empty spec, wrong shape).
Info findings are notes and never change the exit code.

All thresholds (3-5 inputs, 3-5 guardrails, per-audience metric limits, max 3
real-time metrics) are internal heuristics of this skill, not published benchmarks.

Input schema:
{
  "dashboard_name": "Product Growth Q3",
  "as_of": "2026-05-27",
  "audience": "team",   # team|exec|all-hands|partner|ic (board = exec, functional = team)
  "north_star": {"name": "...", "definition": "...", "owner": "...",
                 "has_comparison": true, "has_target": true},
  "inputs": [{"name": "...", "definition": "...", "owner": "...",
              "drives_ns": true, "has_comparison": true}],
  "guardrails": [{"name": "...", "definition": "...", "owner": "...",
                  "threshold_alert": true, "has_comparison": true}],
  "operational": [{"name": "...", "team": "...", "owner": "...",
                   "actionable_test_passed": true, "has_comparison": true,
                   "cadence": "real-time|hourly|daily|weekly"}]
}
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

VANITY_KEYWORDS = [
    "page views", "pageviews", "total signups",
    "total users", "session count", "time on site",
]

# Heuristic limits (internal to this skill).
AUDIENCE_MAX = {
    "exec": {"top_level": 8, "operational_per_team": 0},
    "team": {"top_level": 12, "operational_per_team": 8},
    "all-hands": {"top_level": 5, "operational_per_team": 0},
    "partner": {"top_level": 6, "operational_per_team": 0},
    "ic": {"top_level": 3, "operational_per_team": 0},
}
AUDIENCE_ALIAS = {"board": "exec", "functional": "team", "individual": "ic"}
LAYERS = ("north_star", "inputs", "guardrails", "operational")


class BadInput(Exception):
    pass


@dataclass
class Issue:
    severity: str
    layer: str
    message: str
    fix: str


def has_vanity(name: str) -> list[str]:
    n = (name or "").lower()
    return [v for v in VANITY_KEYWORDS if v in n]


def vanity_fix(name: str) -> str:
    return (f"replace '{name}' with a metric that changes a decision, e.g. a rate or "
            f"active-user count with a definition; apply the test: if it moved 10% next week, "
            f"what would we do?")


def check_north_star(ns: dict[str, Any]) -> list[Issue]:
    if not ns or not ns.get("name"):
        return [Issue("fail", "north_star", "no North Star defined",
                      'add "north_star": {"name": ..., "definition": ..., "owner": ..., '
                      '"has_comparison": true, "has_target": true}')]
    name = ns["name"]
    out = []
    if has_vanity(name):
        out.append(Issue("warn", "north_star",
                         f"North Star '{name}' uses vanity term: {', '.join(has_vanity(name))}",
                         vanity_fix(name)))
    if not ns.get("definition"):
        out.append(Issue("warn", "north_star", f"North Star '{name}' has no definition",
                         "write the formula and window, e.g. 'companies with >= 50 messages in trailing 7 days'"))
    if not ns.get("owner"):
        out.append(Issue("warn", "north_star", f"North Star '{name}' has no owner",
                         "set \"owner\" to one named role or team"))
    if not ns.get("has_comparison"):
        out.append(Issue("warn", "north_star", f"North Star '{name}' lacks a comparison",
                         "show it against the prior period or the target and set \"has_comparison\": true"))
    if not ns.get("has_target"):
        out.append(Issue("info", "north_star", f"North Star '{name}' has no target",
                         "set a target value and \"has_target\": true"))
    return out


def check_inputs(inputs: list[dict[str, Any]]) -> list[Issue]:
    if not inputs:
        return [Issue("fail", "inputs", "no input metrics, so the North Star is not decomposed",
                      "add 3-5 inputs whose combined movement drives the North Star "
                      "(e.g. activation rate, retention rate)")]
    out = []
    if len(inputs) > 6:
        out.append(Issue("warn", "inputs", f"{len(inputs)} inputs (heuristic: 3-5, warn above 6)",
                         f"cut to 5: drop the inputs nobody acts on weekly, starting with "
                         f"'{inputs[-1].get('name', '')}'"))
    elif len(inputs) < 3:
        out.append(Issue("info", "inputs", f"only {len(inputs)} input(s) (heuristic: 3-5)",
                         "add inputs until the North Star is decomposed into its drivers"))
    for inp in inputs:
        name = inp.get("name", "") or "(unnamed)"
        if has_vanity(name):
            out.append(Issue("warn", "inputs", f"input '{name}' uses vanity term: "
                             f"{', '.join(has_vanity(name))}", vanity_fix(name)))
        if not inp.get("owner"):
            out.append(Issue("warn", "inputs", f"input '{name}' has no owner",
                             f"set \"owner\" for '{name}' to one team"))
        if not inp.get("has_comparison"):
            out.append(Issue("warn", "inputs", f"input '{name}' lacks a comparison",
                             f"show '{name}' vs prior period or target; set \"has_comparison\": true"))
        if not inp.get("drives_ns"):
            out.append(Issue("info", "inputs", f"input '{name}' is not marked as driving the North Star",
                             f"state how '{name}' moves the North Star, or remove it"))
    return out


def check_guardrails(guards: list[dict[str, Any]]) -> list[Issue]:
    if not guards:
        return [Issue("fail", "guardrails",
                      "no guardrails: optimising the North Star with no counter-metric",
                      "add 3-5 counter-metrics, one per way the North Star could be gamed "
                      "(e.g. spam rate if the North Star is message volume)")]
    out = []
    if len(guards) < 3:
        out.append(Issue("info", "guardrails", f"only {len(guards)} guardrail(s) (heuristic: 3-5)",
                         "add guardrails for quality, latency/errors and power-user churn"))
    for g in guards:
        name = g.get("name", "") or "(unnamed)"
        if not g.get("owner"):
            out.append(Issue("warn", "guardrails", f"guardrail '{name}' has no owner",
                             f"set \"owner\" for '{name}'"))
        if not g.get("threshold_alert"):
            out.append(Issue("warn", "guardrails", f"guardrail '{name}' has no threshold alert",
                             f"set an alert threshold on '{name}' and \"threshold_alert\": true"))
    return out


def check_operational(ops: list[dict[str, Any]], audience: str) -> list[Issue]:
    out = []
    if not ops:
        if audience == "team":
            out.append(Issue("info", "operational", "no operational metrics on a team dashboard",
                             "add the 4-8 metrics each team acts on weekly"))
        return out
    by_team: dict[str, int] = {}
    for op in ops:
        t = op.get("team") or "(unknown)"
        by_team[t] = by_team.get(t, 0) + 1
    cap = AUDIENCE_MAX.get(audience, AUDIENCE_MAX["team"])["operational_per_team"]
    if audience == "team":
        for team, count in by_team.items():
            if count > cap:
                out.append(Issue("warn", "operational",
                                 f"team '{team}' has {count} operational metrics (heuristic max {cap})",
                                 f"cut '{team}' to {cap}: remove the {count - cap} least actionable"))
    rt = [op.get("name", "") for op in ops if (op.get("cadence") or "").lower() == "real-time"]
    if len(rt) > 3:
        out.append(Issue("warn", "operational",
                         f"{len(rt)} metrics on real-time cadence ({', '.join(rt[:4])}) (heuristic max 3)",
                         "move all but the triage metrics to hourly or daily"))
    for op in ops:
        name = op.get("name", "") or "(unnamed)"
        if has_vanity(name):
            out.append(Issue("warn", "operational", f"operational '{name}' uses vanity term: "
                             f"{', '.join(has_vanity(name))}", vanity_fix(name)))
        if not op.get("owner"):
            out.append(Issue("warn", "operational", f"operational '{name}' has no owner",
                             f"set \"owner\" for '{name}'"))
        if not op.get("actionable_test_passed"):
            out.append(Issue("info", "operational", f"operational '{name}' not confirmed actionable",
                             f"ask: if '{name}' moved 10%, what would we do? "
                             f"Set \"actionable_test_passed\": true or drop it"))
        if not op.get("has_comparison"):
            out.append(Issue("info", "operational", f"operational '{name}' lacks a comparison",
                             f"add a prior-period or target comparison to '{name}'"))
    return out


def resolve_audience(state: dict[str, Any]) -> tuple[str, list[Issue]]:
    raw = str(state.get("audience") or "team").lower()
    aud = AUDIENCE_ALIAS.get(raw, raw)
    if aud not in AUDIENCE_MAX:
        return "team", [Issue("warn", "(top-level)", f"unknown audience '{raw}'; team limits used",
                              "set \"audience\" to one of: exec, team, all-hands, partner, ic")]
    return aud, []


def validate(state: Any) -> None:
    if not isinstance(state, dict):
        raise BadInput("spec must be a JSON object")
    if not any(state.get(k) for k in LAYERS):
        raise BadInput("spec has none of north_star, inputs, guardrails, operational; nothing to audit")
    if state.get("north_star") and not isinstance(state["north_star"], dict):
        raise BadInput("north_star must be an object")
    for k in LAYERS[1:]:
        v = state.get(k)
        if v and (not isinstance(v, list) or not all(isinstance(x, dict) for x in v)):
            raise BadInput(f"{k} must be a list of objects")


def audit(state: dict[str, Any]) -> dict[str, Any]:
    validate(state)
    audience, issues = resolve_audience(state)
    ns = state.get("north_star") or {}
    inputs = state.get("inputs") or []
    guards = state.get("guardrails") or []
    ops = state.get("operational") or []
    issues += check_north_star(ns) + check_inputs(inputs) + check_guardrails(guards) \
        + check_operational(ops, audience)
    top = (1 if ns.get("name") else 0) + len(inputs) + len(guards)
    cap = AUDIENCE_MAX[audience]["top_level"]
    if top > cap:
        issues.append(Issue("warn", "(top-level)",
                            f"{top} top-level metrics (North Star + inputs + guardrails) for audience "
                            f"'{audience}' (heuristic max {cap})",
                            f"cut {top - cap} metrics or give this audience a separate, smaller view"))
    order = {"fail": 0, "warn": 1, "info": 2}
    issues.sort(key=lambda i: order[i.severity])
    sev = {"fail": 0, "warn": 0, "info": 0}
    for i in issues:
        sev[i.severity] += 1
    act = sev["fail"] + sev["warn"]
    verdict = "PASS" if not act else f"FIX {act} issue{'s' if act != 1 else ''}"
    next_actions = []
    for i in issues:
        if i.severity != "info" and i.fix not in next_actions:
            next_actions.append(i.fix)
        if len(next_actions) == 3:
            break
    return {
        "verdict": verdict,
        "dashboard_name": state.get("dashboard_name", ""),
        "as_of": state.get("as_of", ""),
        "audience": audience,
        "read": {"north_star": 1 if ns.get("name") else 0, "inputs": len(inputs),
                 "guardrails": len(guards), "operational": len(ops)},
        "severity_counts": sev,
        "issues": [{"severity": i.severity, "layer": i.layer, "message": i.message, "fix": i.fix}
                   for i in issues],
        "next_actions": next_actions,
    }


def render_text(r: dict[str, Any]) -> str:
    c = r["read"]
    L = [f"# Dashboard audit: {r['dashboard_name'] or '(unnamed)'}",
         f"audience: {r['audience']} | as of: {r['as_of'] or 'not given'}",
         f"read: North Star {c['north_star']}, inputs {c['inputs']}, guardrails {c['guardrails']}, "
         f"operational {c['operational']}",
         f"severity: fail {r['severity_counts']['fail']}, warn {r['severity_counts']['warn']}, "
         f"info {r['severity_counts']['info']}", "", "## Findings"]
    if not r["issues"]:
        L.append("none")
    for i in r["issues"]:
        L.append(f"- [{i['severity']}] {i['layer']}: {i['message']}\n  fix: {i['fix']}")
    if r["next_actions"]:
        L += ["", "## Next actions"] + [f"{n}. {a}" for n, a in enumerate(r["next_actions"], 1)]
    L += ["", r["verdict"]]
    return "\n".join(L)


def main() -> int:
    p = argparse.ArgumentParser(
        description="Audit a dashboard spec for layering, owners and vanity metrics",
        formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("spec", nargs="?", help="JSON dashboard spec ('-' for stdin)")
    p.add_argument("--input", dest="input", help="JSON dashboard spec (same as positional)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text",
                   help="text (default; markdown is an alias) or json")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write to this file instead of stdout")
    a = p.parse_args()
    src = a.input or a.spec
    if not src:
        print("error: no spec given (pass a file path or --input)", file=sys.stderr)
        return 2
    try:
        raw = sys.stdin.read() if src == "-" else Path(src).read_text(encoding="utf-8")
        if not raw.strip():
            raise BadInput("input is empty")
        report = audit(json.loads(raw))
    except OSError as e:
        print(f"error: cannot read input: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: invalid JSON: {e}", file=sys.stderr)
        return 2
    except BadInput as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = json.dumps(report, indent=2) if (a.json or a.format == "json") else render_text(report)
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
        print(f"wrote {a.output}", file=sys.stderr)
    else:
        print(out)
    return 1 if (report["severity_counts"]["fail"] or report["severity_counts"]["warn"]) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        print(f"error: bad input ({type(exc).__name__}): {exc}", file=sys.stderr)
        sys.exit(2)
