#!/usr/bin/env python3
"""Validate a bug-diagnosis log and rank its open hypotheses.

Checks the reproduction signal against the gate (command, red rate, runtime,
symptom assertion), checks every hypothesis is falsifiable, checks experiments
change one variable at a time, applies stop rules, and ranks the hypotheses
still open by expected information per minute (prior / cost).

Usage:
  python3 hypothesis_log.py diagnosis.json
  python3 hypothesis_log.py --input diagnosis.json --max-runtime 30 --format json

Exit codes: 0 log passes, 1 gate failures found, 2 input could not be read or is not a diagnosis log.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

STATUSES = {"open", "refuted", "confirmed", "inconclusive"}
PREDICTION_RE = re.compile(r"\bif\b.+\bthen\b", re.IGNORECASE | re.DOTALL)
VAGUE_WORDS = ("something", "somehow", "maybe", "weird", "flaky", "some issue", "race-y")


def finding(level: str, where: str, message: str, fix: str = "") -> Dict[str, str]:
    """Build one finding record; every finding carries a concrete fix."""
    return {"level": level, "where": where, "message": message, "fix": fix}


def num(value: Any, where: str) -> float:
    """Convert a field to a number or raise ValueError naming the field."""
    if value is None or value == "":
        return 0.0
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{where} must be a number, got {value!r}")
    try:
        return float(value)
    except ValueError:
        raise ValueError(f"{where} must be a number, got {value!r}") from None


def check_repro(repro: Dict[str, Any], max_runtime: float, min_red_rate: float) -> List[Dict[str, str]]:
    """Check the reproduction signal against the feedback-loop gate."""
    out: List[Dict[str, str]] = []
    if not repro:
        return [finding("error", "repro", "no reproduction signal recorded",
                        "add a repro object: command, runs, red_runs, runtime_seconds, asserts_symptom, minimised")]
    if not str(repro.get("command", "")).strip():
        out.append(finding("error", "repro.command", "no runnable command; the loop must be one invocation",
                           "set repro.command to the single command that goes red on the bug"))
    runs = int(num(repro.get("runs"), "repro.runs"))
    red = int(num(repro.get("red_runs"), "repro.red_runs"))
    if runs < 3:
        out.append(finding("error", "repro.runs", f"loop executed {runs} time(s); run it at least 3 times",
                           "run the repro command 3+ times and record runs and red_runs"))
    elif red / runs < min_red_rate:
        out.append(finding("error", "repro.red_runs",
                           f"red rate {red}/{runs} is below {min_red_rate:.0%}; raise the repro rate first",
                           "loop in-process, run copies in parallel or inject delay until >= 30% of runs go red"))
    runtime = num(repro.get("runtime_seconds"), "repro.runtime_seconds")
    if runtime <= 0:
        out.append(finding("warn", "repro.runtime_seconds", "runtime not recorded",
                           "time one run and set repro.runtime_seconds"))
    elif runtime > max_runtime:
        out.append(finding("warn", "repro.runtime_seconds",
                           f"loop takes {runtime:g}s (budget {max_runtime:g}s); tighten it before bisecting",
                           "drop fixtures, narrow the test to one seam, or cache setup"))
    if not repro.get("asserts_symptom"):
        out.append(finding("error", "repro.asserts_symptom",
                           "loop does not assert the reported symptom; 'does not crash' is not a signal",
                           "assert the exact wrong value, exception text or latency budget from the report"))
    if not repro.get("minimised"):
        out.append(finding("warn", "repro.minimised", "repro not minimised; extra moving parts widen the search",
                           "remove inputs, records and config one at a time while it stays red"))
    return out


def check_hypotheses(hyps: List[Dict[str, Any]], min_h: int, max_h: int) -> List[Dict[str, str]]:
    """Check hypothesis count, falsifiability, and status consistency."""
    out: List[Dict[str, str]] = []
    if len(hyps) < min_h:
        out.append(finding("error", "hypotheses",
                           f"{len(hyps)} hypothesis(es); list at least {min_h} before testing any",
                           f"write {min_h - len(hyps)} more competing mechanisms, each with an 'if X then Y' prediction"))
    if len(hyps) > max_h:
        out.append(finding("warn", "hypotheses", f"{len(hyps)} hypotheses; above {max_h} the list stops being ranked",
                           f"merge or drop the weakest until {max_h} remain"))
    seen = set()
    confirmed = 0
    for i, h in enumerate(hyps):
        hid = str(h.get("id") or f"#{i + 1}")
        where = f"hypothesis {hid}"
        if hid in seen:
            out.append(finding("error", where, "duplicate hypothesis id", "give each hypothesis a unique id (H1, H2, ...)"))
        seen.add(hid)
        pred = str(h.get("prediction", ""))
        if not PREDICTION_RE.search(pred):
            out.append(finding("error", where, f"prediction {pred!r} is not in 'if <cause> then <observable>' form",
                               "rewrite as: If <mechanism> is the cause, then <change> makes the symptom disappear"))
        stmt = str(h.get("statement", "")).lower()
        if any(w in stmt for w in VAGUE_WORDS):
            vague = [w for w in VAGUE_WORDS if w in stmt]
            out.append(finding("warn", where, f"statement uses vague wording ({', '.join(vague)}): {stmt!r}",
                               "replace it with the specific function, state or interaction you suspect"))
        if not str(h.get("experiment", "")).strip():
            out.append(finding("error", where, "no experiment that could refute it",
                               "name one change or probe whose result would disprove this hypothesis"))
        status = str(h.get("status", "open")).lower()
        if status not in STATUSES:
            out.append(finding("error", where, f"unknown status '{status}'",
                               "use one of: " + ", ".join(sorted(STATUSES))))
        if status in ("confirmed", "refuted") and not str(h.get("evidence", "")).strip():
            out.append(finding("error", where, f"marked {status} with no recorded evidence",
                               "record the command output or observation that decided it"))
        prior = h.get("prior")
        if not isinstance(prior, (int, float)) or not 0 < float(prior) <= 1:
            out.append(finding("error", where, ("prior missing" if prior is None else f"prior {prior!r} outside (0, 1]") + "; it is left out of the ranking",
                               "estimate the probability this is the cause, e.g. 0.3"))
        if status in ("open", "inconclusive") and not num(h.get("cost_minutes"), where + " cost_minutes") > 0:
            out.append(finding("error", where, "cost_minutes missing; it is left out of the ranking",
                               "estimate minutes to run the experiment, e.g. 15"))
        confirmed += status == "confirmed"
    if confirmed > 1:
        out.append(finding("warn", "hypotheses", f"{confirmed} confirmed causes; check they are not one cause twice",
                           "merge duplicates or mark the weaker one inconclusive"))
    return out


def check_experiments(exps: List[Dict[str, Any]], hyp_ids: set, stop_after: int) -> List[Dict[str, str]]:
    """Check one-variable discipline and the no-progress stop rule."""
    out: List[Dict[str, str]] = []
    streak = 0
    for i, e in enumerate(exps):
        where = f"experiment {i + 1}"
        if str(e.get("hypothesis", "")) not in hyp_ids:
            out.append(finding("error", where, f"hypothesis {e.get('hypothesis')!r} is not a listed hypothesis id; probes must test a prediction",
                               "set 'hypothesis' to an existing id or add that hypothesis first"))
        changed = e.get("variables_changed", [])
        if isinstance(changed, list) and len(changed) > 1:
            out.append(finding("error", where,
                               f"changed {len(changed)} variables ({', '.join(map(str, changed))}); change one",
                               "split into one experiment per variable and re-run the repro after each"))
        result = str(e.get("result", "")).lower()
        streak = streak + 1 if result in ("inconclusive", "") else 0
    if streak >= stop_after:
        out.append(finding("error", "experiments",
                           f"{streak} inconclusive experiments in a row; stop rule hit",
                           "re-check the repro asserts the symptom, rewrite the hypothesis list, or escalate"))
    return out


def rank(hyps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Rank open hypotheses by prior divided by experiment cost in minutes."""
    ranked = []
    for h in hyps:
        if str(h.get("status", "open")).lower() not in ("open", "inconclusive"):
            continue
        prior = h.get("prior")
        cost = h.get("cost_minutes")
        if isinstance(prior, bool) or not isinstance(prior, (int, float)) or not 0 < float(prior) <= 1:
            continue
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or float(cost) <= 0:
            continue
        prior, cost = float(prior), float(cost)
        ranked.append({"id": h.get("id"), "statement": h.get("statement", ""),
                       "prior": prior, "cost_minutes": cost, "score": round(prior / max(cost, 1.0) * 60, 3)})
    ranked.sort(key=lambda r: (-r["score"], str(r["id"])))
    return ranked


def analyse(data: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    """Run all checks and return the report."""
    hyps = data.get("hypotheses", []) or []
    exps = data.get("experiments", []) or []
    if not isinstance(hyps, list) or not all(isinstance(h, dict) for h in hyps):
        raise ValueError("'hypotheses' must be a list of objects")
    if not isinstance(exps, list) or not all(isinstance(e, dict) for e in exps):
        raise ValueError("'experiments' must be a list of objects")
    if not isinstance(data.get("repro", {}) or {}, dict):
        raise ValueError("'repro' must be an object")
    if not any(k in data for k in ("repro", "hypotheses", "experiments")):
        raise ValueError("no 'repro', 'hypotheses' or 'experiments' key; this is not a diagnosis log")
    findings = check_repro(data.get("repro", {}) or {}, args.max_runtime, args.min_red_rate)
    findings += check_hypotheses(hyps, args.min_hypotheses, args.max_hypotheses)
    findings += check_experiments(exps,
                                  {str(h.get("id")) for h in hyps}, args.stop_after)
    if data.get("status") == "fixed":
        reg = data.get("regression_test", {}) or {}
        if not reg.get("path") and not reg.get("no_seam_reason"):
            findings.append(finding("error", "regression_test",
                                    "marked fixed with no regression test and no recorded reason",
                                    "set regression_test.path, or regression_test.no_seam_reason"))
        elif reg.get("path") and not reg.get("seen_failing"):
            findings.append(finding("error", "regression_test", f"regression test {reg.get('path')!r} was never seen failing",
                                    "revert the fix, watch the test fail, then set seen_failing: true"))
        if data.get("instrumentation_tag") and not data.get("instrumentation_removed"):
            findings.append(finding("error", "instrumentation", f"tagged debug output {data.get('instrumentation_tag')!r} not confirmed removed",
                                    f"run grep -rn '{data.get('instrumentation_tag')}' ., delete the hits, set instrumentation_removed: true"))
    errors = sum(f["level"] == "error" for f in findings)
    ranked = rank(hyps)
    actions = [f"Fix: {f['where']}: {f['fix']}" for f in findings if f["level"] == "error"][:3]
    if not actions and ranked:
        actions = [f"Run the experiment for {ranked[0]['id']} ({ranked[0]['cost_minutes']:g} min)"]
    return {"bug": data.get("bug", ""), "errors": errors, "next_actions": actions,
            "warnings": sum(f["level"] == "warn" for f in findings),
            "verdict": "FAIL" if errors else "PASS",
            "read": {"hypotheses": len(hyps), "experiments": len(exps)}, "findings": findings,
            "next_to_test": ranked[0] if ranked else None, "ranking": ranked}


def output(report: Dict[str, Any], fmt: str) -> None:
    """Print the report as text or JSON."""
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    print(f"Diagnosis log: {report['bug'] or '(unnamed bug)'}")
    print(f"Verdict: {report['verdict']}  ({report['errors']} error(s), {report['warnings']} warning(s); "
          f"read {report['read']['hypotheses']} hypotheses, {report['read']['experiments']} experiments)")
    for f in report["findings"]:
        print(f"  [{f['level'].upper():5}] {f['where']}: {f['message']}")
        print(f"          fix: {f['fix']}")
    if report["ranking"]:
        print("\nOpen hypotheses by information per hour (prior / cost):")
        for r in report["ranking"]:
            print(f"  {str(r['id']):>4}  score {r['score']:<6} prior {r['prior']:<4} "
                  f"cost {r['cost_minutes']:g}m  {r['statement']}")
        print(f"\nTest next: {report['next_to_test']['id']}")
    for i, a in enumerate(report["next_actions"], 1):
        print(f"Next {i}: {a}")


def main() -> None:
    """Parse arguments, load the log, and exit with the gate result."""
    p = argparse.ArgumentParser(description="Validate a diagnosis log and rank open hypotheses.")
    p.add_argument("log", nargs="?", help="diagnosis log JSON file")
    p.add_argument("--input", help="diagnosis log JSON file (same as the positional argument)")
    p.add_argument("--max-runtime", type=float, default=30.0, help="loop runtime budget in seconds (default 30)")
    p.add_argument("--min-red-rate", type=float, default=0.3, help="minimum red-run fraction (default 0.3)")
    p.add_argument("--min-hypotheses", type=int, default=3, help="minimum hypotheses before testing (default 3)")
    p.add_argument("--max-hypotheses", type=int, default=6, help="warn above this many (default 6)")
    p.add_argument("--stop-after", type=int, default=4, help="inconclusive streak that trips the stop rule")
    p.add_argument("--format", choices=("text", "json"), default="text", help="output format (default text)")
    p.add_argument("--json", action="store_true", help="alias for --format json")
    args = p.parse_args()
    if args.json:
        args.format = "json"
    path = args.input or args.log
    if not path:
        print("error: give a diagnosis log file (positional or --input)", file=sys.stderr)
        sys.exit(2)
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level must be a JSON object")
        report = analyse(data, args)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        print(f"error: cannot use diagnosis log {path}: {exc}", file=sys.stderr)
        sys.exit(2)
    output(report, args.format)
    sys.exit(1 if report["errors"] else 0)


if __name__ == "__main__":
    main()
