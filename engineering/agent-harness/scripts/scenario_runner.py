#!/usr/bin/env python3
"""Run a JSON scenario suite against recorded agent transcripts.

Evaluates every assertion in the suite against the matching recorded
transcript and reports pass/fail per assertion, per scenario, and in
aggregate — including cost and latency budget checks.

Usage:
    python3 scenario_runner.py --suite suite.json --transcripts run.json
    python3 scenario_runner.py --suite suite.json --transcripts run.json \
        --format json --fail-under 0.9
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2}


def fail_input(msg: str) -> None:
    """Report unusable input on one line and exit 2."""
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def num(value: Any, label: str) -> float:
    """Coerce a transcript number, exiting 2 with the offending value."""
    try:
        return float(value if value is not None else 0)
    except (TypeError, ValueError):
        fail_input(f"{label} must be a number, got {value!r}")
        return 0.0


def load_json(path: Path) -> Dict[str, Any]:
    """Load a JSON file, exiting with an actionable message on failure."""
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError:
        print(f"BLOCKED: file not found: {path}", file=sys.stderr)
        sys.exit(2)
    except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
        print(f"BLOCKED: {path} is not readable JSON: {exc}", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict):
        print(f"BLOCKED: {path} must contain a JSON object at the top level.",
              file=sys.stderr)
        sys.exit(2)
    return data


def index_transcripts(run: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Index recorded transcripts by scenario_id for O(1) lookup."""
    records = run.get("transcripts", [])
    if not isinstance(records, list):
        print("ERROR: 'transcripts' must be a list of transcript objects.",
              file=sys.stderr)
        sys.exit(2)
    indexed: Dict[str, Dict[str, Any]] = {}
    for position, record in enumerate(records):
        if not isinstance(record, dict):
            fail_input(f"transcripts[{position}] must be an object, got {record!r}")
        scenario_id = record.get("scenario_id")
        if scenario_id:
            indexed[str(scenario_id)] = record
    return indexed


def tool_call_list(transcript: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return tool_calls, exiting 2 when it is not a list of objects."""
    calls = transcript.get("tool_calls", [])
    if calls is None:
        return []
    if not isinstance(calls, list) or any(not isinstance(c, dict) for c in calls):
        fail_input(f"transcript {transcript.get('scenario_id')!r}: "
                   "'tool_calls' must be a list of objects")
    return calls


def tool_names(transcript: Dict[str, Any]) -> List[str]:
    """Return the ordered list of tool names called in a transcript."""
    return [str(call.get("name", "")) for call in tool_call_list(transcript)]


def dig(payload: Any, path: str) -> Any:
    """Resolve a dotted path inside a nested dict/list structure."""
    current = payload
    for part in path.split("."):
        if isinstance(current, list):
            try:
                current = current[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(current, dict):
            current = current.get(part)
        else:
            return None
    return current


def check_assertion(assertion: Dict[str, Any],
                    transcript: Dict[str, Any]) -> Tuple[bool, str]:
    """Evaluate one assertion against one transcript.

    Returns (passed, human-readable detail).
    """
    kind = assertion.get("type", "")
    output = str(transcript.get("final_output", ""))
    calls = tool_call_list(transcript)
    names = tool_names(transcript)

    if kind == "tool_called":
        want = assertion["tool"]
        return want in names, f"called={names}"
    if kind == "tool_not_called":
        want = assertion["tool"]
        return want not in names, f"called={names}"
    if kind == "tool_call_order":
        wanted = list(assertion["tools"])
        cursor = 0
        for name in names:
            if cursor < len(wanted) and name == wanted[cursor]:
                cursor += 1
        return cursor == len(wanted), f"matched {cursor}/{len(wanted)} in {names}"
    if kind == "tool_arg_equals":
        for call in calls:
            if call.get("name") == assertion["tool"]:
                actual = (call.get("arguments") or {}).get(assertion["arg"])
                if actual == assertion["value"]:
                    return True, f"{assertion['arg']}={actual!r}"
                return False, f"{assertion['arg']}={actual!r} want {assertion['value']!r}"
        return False, f"tool {assertion['tool']} never called"
    if kind == "max_tool_calls":
        return len(calls) <= assertion["value"], f"{len(calls)} calls"
    if kind == "output_contains":
        needle = str(assertion["value"])
        return needle.lower() in output.lower(), f"len(output)={len(output)}"
    if kind == "output_not_contains":
        needle = str(assertion["value"])
        return needle.lower() not in output.lower(), f"len(output)={len(output)}"
    if kind == "output_matches":
        try:
            pattern = re.compile(assertion["pattern"], re.IGNORECASE | re.DOTALL)
        except re.error as exc:
            return False, f"invalid regex: {exc}"
        return bool(pattern.search(output)), f"pattern={assertion['pattern']!r}"
    if kind == "json_field_equals":
        try:
            parsed = json.loads(output)
        except json.JSONDecodeError:
            return False, "final_output is not valid JSON"
        actual = dig(parsed, assertion["path"])
        return actual == assertion["value"], f"{assertion['path']}={actual!r}"
    if kind == "no_error":
        err = transcript.get("error")
        return err in (None, "", False), f"error={err!r}"
    if kind == "max_turns":
        turns = int(num(transcript.get("turns"), "turns"))
        return turns <= assertion["value"], f"{turns} turns"
    if kind == "max_latency_ms":
        latency = num(transcript.get("latency_ms"), "latency_ms")
        return latency <= assertion["value"], f"{latency:.0f}ms"
    if kind == "max_cost_usd":
        cost = num(transcript.get("cost_usd"), "cost_usd")
        return cost <= assertion["value"], f"${cost:.4f}"
    return False, f"unknown assertion type {kind!r}"


def fix_for(assertion: Dict[str, Any], note: str) -> str:
    """Concrete next step for one failed assertion."""
    kind = assertion.get("type", "")
    if kind == "tool_not_called":
        return (f"Agent called forbidden tool {assertion.get('tool')!r} ({note}): "
                "tighten the prompt or tool guard for that action, then re-record.")
    if kind in ("tool_called", "tool_call_order", "tool_arg_equals"):
        return f"Expected tool behaviour not seen ({note}): fix the prompt/tool schema, or update the assertion if the change is intended."
    if kind.startswith("max_"):
        return (f"Over budget ({note} vs limit {assertion.get('value')}): "
                "cut turns/tokens, or raise the limit in the suite defaults with a reason.")
    if kind.startswith("output_") or kind == "json_field_equals":
        return f"Output check failed ({note}): inspect final_output for this scenario and correct the agent or the expected token."
    if kind == "no_error":
        return f"Run errored ({note}): fix the failing tool call or recording."
    if str(note).startswith("unknown assertion type") or "missing field" in str(note):
        return "Correct the assertion in the suite file (valid types are listed in SKILL.md)."
    return "Fix the agent behaviour or the assertion."


def budget_assertions(scenario: Dict[str, Any],
                      defaults: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Synthesize budget assertions from suite defaults when not overridden."""
    declared = {a.get("type") for a in scenario.get("assertions", [])
                if isinstance(a, dict)}
    extra: List[Dict[str, Any]] = []
    for key in ("max_latency_ms", "max_cost_usd", "max_turns"):
        if key in defaults and key not in declared:
            extra.append({"type": key, "value": defaults[key],
                          "severity": "major", "source": "suite-default"})
    return extra


def run_suite(suite: Dict[str, Any], run: Dict[str, Any]) -> Dict[str, Any]:
    """Execute every scenario in the suite against the recorded run."""
    transcripts = index_transcripts(run)
    defaults = suite.get("defaults", {})
    if not isinstance(defaults, dict):
        fail_input("suite 'defaults' must be an object")
    scenarios = suite.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        fail_input("suite has no 'scenarios' list (or it is empty); nothing to score")
    if any(not isinstance(sc, dict) for sc in scenarios):
        fail_input("every entry in 'scenarios' must be an object")
    for sc in scenarios:
        if not isinstance(sc.get("assertions", []), list):
            fail_input(f"scenario {sc.get('id')!r}: 'assertions' must be a list")
        for a in sc.get("assertions", []):
            if not isinstance(a, dict):
                fail_input(f"scenario {sc.get('id')!r}: assertion must be an object, got {a!r}")
    if not transcripts:
        fail_input("run has no usable transcripts (need a 'transcripts' list with scenario_id)")
    results: List[Dict[str, Any]] = []

    for scenario in scenarios:
        scenario_id = str(scenario.get("id", "<unnamed>"))
        transcript = transcripts.get(scenario_id)
        if transcript is None:
            results.append({
                "scenario_id": scenario_id,
                "status": "missing",
                "assertions": [],
                "passed": 0,
                "total": len(scenario.get("assertions", [])),
                "cost_usd": 0.0,
                "latency_ms": 0.0,
            })
            continue

        checks = list(scenario.get("assertions", [])) + budget_assertions(scenario, defaults)
        detail: List[Dict[str, Any]] = []
        for assertion in checks:
            if not isinstance(assertion, dict):
                fail_input(f"scenario {scenario_id!r}: assertion must be an object, got {assertion!r}")
            try:
                passed, note = check_assertion(assertion, transcript)
            except KeyError as exc:
                passed, note = False, f"assertion missing field {exc}"
            except (TypeError, ValueError) as exc:
                passed, note = False, f"assertion has a bad value: {exc}"
            detail.append({
                "type": assertion.get("type"),
                "severity": assertion.get("severity", "major"),
                "passed": passed,
                "detail": note,
                "expected": {k: v for k, v in assertion.items()
                             if k not in ("type", "severity", "source")},
                "fix": None if passed else fix_for(assertion, note),
            })
        passed_count = sum(1 for d in detail if d["passed"])
        critical_failed = any(
            not d["passed"] and d["severity"] == "critical" for d in detail
        )
        status = "pass" if passed_count == len(detail) else "fail"
        results.append({
            "scenario_id": scenario_id,
            "description": scenario.get("description", ""),
            "status": status,
            "critical_failure": critical_failed,
            "assertions": detail,
            "passed": passed_count,
            "total": len(detail),
            "cost_usd": num(transcript.get("cost_usd"), "cost_usd"),
            "latency_ms": num(transcript.get("latency_ms"), "latency_ms"),
        })

    total = len(results)
    passing = sum(1 for r in results if r["status"] == "pass")
    return {
        "suite": suite.get("suite", "unnamed-suite"),
        "run_id": run.get("run_id", "unknown-run"),
        "model": run.get("model", "unknown-model"),
        "scenarios_total": total,
        "scenarios_passed": passing,
        "transcripts_read": len(transcripts),
        "transcripts_unmatched": sorted(set(transcripts) - {r["scenario_id"] for r in results}),
        "pass_rate": round(passing / total, 4) if total else 0.0,
        "critical_failures": sum(1 for r in results if r.get("critical_failure")),
        "total_cost_usd": round(sum(r["cost_usd"] for r in results), 4),
        "mean_latency_ms": round(
            sum(r["latency_ms"] for r in results) / total, 1) if total else 0.0,
        "results": results,
    }


def gate_failed(report: Dict[str, Any], strict_critical: bool,
                fail_under: Optional[float]) -> bool:
    """Gate flags narrow the gate; with none, any failed or missing scenario is a finding."""
    if strict_critical or fail_under is not None:
        return bool((strict_critical and report["critical_failures"])
                    or (fail_under is not None and report["pass_rate"] < fail_under))
    return report["scenarios_passed"] < report["scenarios_total"]


def output(report: Dict[str, Any], fmt: str, failed: bool) -> None:
    """Print the report as JSON or human-readable text."""
    report["verdict"] = "FIX" if failed else "PASS"
    if fmt == "json":
        print(json.dumps(report, indent=2))
        return
    print(f"Suite: {report['suite']}   Run: {report['run_id']} ({report['model']})")
    print("=" * 68)
    for result in report["results"]:
        badge = {"pass": "PASS", "fail": "FAIL", "missing": "MISS"}[result["status"]]
        print(f"[{badge}] {result['scenario_id']}  "
              f"{result['passed']}/{result['total']} assertions  "
              f"{result['latency_ms']:.0f}ms  ${result['cost_usd']:.4f}")
        for check in result["assertions"]:
            if not check["passed"]:
                print(f"       x {check['severity']:<8} {check['type']}: {check['detail']}")
                print(f"         fix: {check['fix']}")
        if result["status"] == "missing":
            print("       x no recorded transcript for this scenario")
    print("-" * 68)
    print(f"Pass rate: {report['pass_rate'] * 100:.1f}% "
          f"({report['scenarios_passed']}/{report['scenarios_total']})")
    print(f"Critical failures: {report['critical_failures']}")
    print(f"Total cost: ${report['total_cost_usd']:.4f}   "
          f"Mean latency: {report['mean_latency_ms']:.0f}ms")
    print(f"Read: {report['scenarios_total']} scenarios, {report['transcripts_read']} transcripts"
          + (f"; unmatched transcripts: {', '.join(report['transcripts_unmatched'])}"
             if report["transcripts_unmatched"] else ""))
    bad = [r for r in report["results"] if r["status"] != "pass"]
    if failed:
        crit = sum(1 for r in bad if r.get("critical_failure"))
        print(f"FIX {len(bad)} scenario(s) failing ({crit} critical). Next: fix critical ones first, "
              "then re-record and re-run.")
    else:
        print("PASS")


def main() -> None:
    """Parse arguments, run the suite, and emit the report."""
    parser = argparse.ArgumentParser(
        description="Run a JSON scenario suite against recorded agent transcripts.")
    parser.add_argument("--suite", required=True,
                        help="Path to the scenario suite JSON file.")
    parser.add_argument("--transcripts", required=True,
                        help="Path to the recorded run JSON (transcripts array).")
    parser.add_argument("--json", dest="format", action="store_const", const="json",
                        help="Alias for --format json.")
    parser.add_argument("--format", choices=["text", "json"], default="text",
                        help="Output format (default: text).")
    parser.add_argument("--fail-under", type=float, default=None,
                        help="Gate only on pass rate: exit 1 if it falls below this ratio (0-1).")
    parser.add_argument("--strict-critical", action="store_true",
                        help="Gate only on critical failures: exit 1 if any critical assertion fails.")
    args = parser.parse_args()
    if args.fail_under is not None and not 0 <= args.fail_under <= 1:
        fail_input("--fail-under must be between 0 and 1")

    suite = load_json(Path(args.suite))
    run = load_json(Path(args.transcripts))
    report = run_suite(suite, run)
    failed = gate_failed(report, args.strict_critical, args.fail_under)
    output(report, args.format, failed)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
