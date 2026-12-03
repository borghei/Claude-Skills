#!/usr/bin/env python3
"""Check a planned PR sequence for size, missing artifacts and ordering problems.

Reads a JSON plan (see assets/sample_pr_plan.json):
  {"feature_name": "...", "prs": [{"id": "PR-1", "title": "...", "estimated_lines": 120,
    "type": "scaffolding|backend|frontend|telemetry|docs|rollout|other",
    "behind_feature_flag": true, "has_tests": true, "has_telemetry": false,
    "depends_on": [], "risk": "low|medium|high"}]}

Thresholds (heuristics, tune to your own history): over 400 lines warn, over 1000 fail;
a rollout PR over 50 lines warns. `info` items are reported but do not change the exit code.

Usage:
  python3 pr_scope_analyzer.py --input pr_plan.json
  python3 pr_scope_analyzer.py pr_plan.json --format json

Exit codes: 0 = no fail/warn findings, 1 = at least one fail or warn, 2 = input missing,
unreadable, or not a plan with a non-empty "prs" list. Standard library only; no network.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

WARN_LINES, FAIL_LINES, ROLLOUT_LINES = 400, 1000, 50
BEHAVIOUR = ("backend", "frontend")
TYPES = {"scaffolding", "backend", "frontend", "telemetry", "docs", "rollout", "other"}


def issue(sev: str, pr: str, msg: str, fix: str) -> dict[str, str]:
    return {"severity": sev, "pr_id": pr, "message": msg, "fix": fix}


def check_pr(pr: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    pid = str(pr.get("id", "")) or "?"
    kind = str(pr.get("type") or "").lower()
    risk = str(pr.get("risk") or "").lower()
    raw = pr.get("estimated_lines")
    lines = raw if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None
    if lines is None:
        out.append(issue("warn", pid, "no estimated_lines given, size cannot be checked",
                         "add estimated_lines (a rough count is enough)"))
    elif lines > FAIL_LINES:
        out.append(issue("fail", pid, f"estimated_lines={int(lines)} exceeds {FAIL_LINES}",
                         f"split into {-(-int(lines) // WARN_LINES)} PRs of at most {WARN_LINES} lines, scaffolding first"))
    elif lines > WARN_LINES:
        out.append(issue("warn", pid, f"estimated_lines={int(lines)} exceeds {WARN_LINES}",
                         f"split off the part that can merge on its own to get under {WARN_LINES}"))
    if kind and kind not in TYPES:
        out.append(issue("warn", pid, f"type '{kind}' is not one of {sorted(TYPES)}",
                         "use a known type so the ordering checks apply"))
    if kind in BEHAVIOUR:
        if not pr.get("has_tests"):
            out.append(issue("fail", pid, f"type={kind} with has_tests not true",
                             "add tests to this PR or add a test PR before it"))
        if not pr.get("behind_feature_flag"):
            out.append(issue("warn", pid, f"type={kind} with behind_feature_flag not true",
                             "put the change behind a flag so it can merge dark"))
        if not pr.get("has_telemetry"):
            out.append(issue("info", pid, "no telemetry declared",
                             "add the events here or in a telemetry PR if the behaviour is user-visible"))
    if kind == "rollout" and lines is not None and lines > ROLLOUT_LINES:
        out.append(issue("warn", pid, f"rollout PR is {int(lines)} lines (limit {ROLLOUT_LINES})",
                         "keep the flag-enable PR to the flag change only"))
    if kind == "telemetry" and not pr.get("has_telemetry"):
        out.append(issue("warn", pid, "type=telemetry but has_telemetry not true",
                         "set has_telemetry or change the type"))
    if risk == "high" and kind not in ("scaffolding", "rollout") and not pr.get("behind_feature_flag"):
        out.append(issue("fail", pid, "risk=high and not behind a feature flag",
                         "gate it behind a flag or lower the risk with a smaller change"))
    return out


def check_sequence(prs: list[dict[str, Any]]) -> list[dict[str, str]]:
    out = []
    ids = [str(p.get("id", "")) for p in prs]
    for pid in {i for i in ids if i and ids.count(i) > 1}:
        out.append(issue("fail", pid, "duplicate PR id", "give each PR a unique id"))
    for pr in prs:
        for dep in pr.get("depends_on") or []:
            if str(dep) not in ids:
                out.append(issue("warn", str(pr.get("id", "?")), f"depends_on '{dep}' is not in the plan",
                                 f"add a PR '{dep}' or remove the dependency"))
    kinds = [str(p.get("type") or "").lower() for p in prs]
    beh = [i for i, k in enumerate(kinds) if k in BEHAVIOUR]
    roll = [i for i, k in enumerate(kinds) if k == "rollout"]
    tel = [i for i, k in enumerate(kinds) if k == "telemetry"]
    if roll and beh and min(roll) < max(beh):
        out.append(issue("warn", ids[min(roll)] or "(plan)",
                         f"rollout PR '{ids[min(roll)]}' comes before behaviour PR '{ids[max(beh)]}'",
                         "move every flag-enable PR after the last behaviour PR"))
    if tel and beh and min(tel) < max(beh):
        out.append(issue("info", ids[min(tel)] or "(plan)", "telemetry PR comes before the last behaviour PR",
                         "check the events still match what ships"))
    return out


def analyze(plan: dict[str, Any]) -> dict[str, Any]:
    prs = plan["prs"]
    found = [i for pr in prs for i in check_pr(pr)] + check_sequence(prs)
    counts = {s: sum(1 for i in found if i["severity"] == s) for s in ("fail", "warn", "info")}
    sized = [p["estimated_lines"] for p in prs
             if isinstance(p.get("estimated_lines"), (int, float)) and not isinstance(p["estimated_lines"], bool)]
    return {"feature_name": plan.get("feature_name", ""), "read": len(prs),
            "prs_with_size": len(sized), "total_estimated_lines": int(sum(sized)),
            "severity_counts": counts, "issues": found}


def render_text(rep: dict[str, Any], md: bool) -> str:
    c = rep["severity_counts"]
    lines = [("# PR scope: " if md else "PR scope: ") + (rep["feature_name"] or "(unnamed)"),
             f"Read {rep['read']} PRs ({rep['prs_with_size']} with a size, {rep['total_estimated_lines']} lines)"]
    order = {"fail": 0, "warn": 1, "info": 2}
    for i in sorted(rep["issues"], key=lambda i: order[i["severity"]]):
        lines.append(f"  [{i['severity']:4}] {i['pr_id']}: {i['message']}\n         fix: {i['fix']}")
    act = c["fail"] + c["warn"]
    lines.append(f"FIX {act} issues ({c['fail']} fail, {c['warn']} warn, {c['info']} info)" if act
                 else f"PASS: {rep['read']} PRs, {c['info']} info notes")
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description="Analyze a planned PR sequence for size and completeness")
    p.add_argument("input_pos", nargs="?", help="PR plan JSON")
    p.add_argument("--input", help="PR plan JSON")
    p.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    p.add_argument("--output", help="write the report to this file")
    a = p.parse_args()
    src = a.input or a.input_pos
    if not src:
        print("error: give a PR plan file (positional or --input)", file=sys.stderr)
        return 2
    try:
        plan = json.loads(Path(src).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: cannot read {src}: {e}", file=sys.stderr)
        return 2
    prs = plan.get("prs") if isinstance(plan, dict) else None
    if not isinstance(prs, list) or not prs or not all(isinstance(x, dict) for x in prs):
        print(f"error: {src} needs an object with a non-empty 'prs' list of objects", file=sys.stderr)
        return 2
    rep = analyze(plan)
    fmt = "json" if a.json else a.format
    out = json.dumps(rep, indent=2) if fmt == "json" else render_text(rep, fmt == "markdown")
    if a.output:
        Path(a.output).write_text(out + "\n", encoding="utf-8")
    else:
        print(out)
    return 1 if rep["severity_counts"]["fail"] or rep["severity_counts"]["warn"] else 0


if __name__ == "__main__":
    sys.exit(main())
