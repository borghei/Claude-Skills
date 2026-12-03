#!/usr/bin/env python3
"""Score evaluation results from JSON test cases against expected outputs.

Supports three matching strategies: exact match, contains, and regex.
Reads a test suite JSON file where each test case defines an input,
the actual output, and expected criteria. Produces per-case and aggregate
scores aligned with the Prompt Engineer Toolkit evaluation rubric.

No external dependencies -- uses Python standard library only.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter


# Internal heuristics: a case passes at >= 0.80 of its checks, warns at >= 0.70.
PASS_THRESHOLD = 0.80
WARNING_THRESHOLD = 0.70


def check_exact_match(actual: str, expected: str, case_sensitive: bool = True) -> dict:
    """Check if actual output exactly matches expected string."""
    if case_sensitive:
        matched = actual.strip() == expected.strip()
    else:
        matched = actual.strip().lower() == expected.strip().lower()
    return {
        "method": "exact_match",
        "matched": matched,
        "score": 1.0 if matched else 0.0,
        "expected": expected[:100],
        "actual_preview": actual[:100],
    }


def check_contains(actual: str, expected_phrases: list, case_sensitive: bool = True) -> dict:
    """Check if actual output contains all expected phrases."""
    results = []
    for phrase in expected_phrases:
        if case_sensitive:
            found = phrase in actual
        else:
            found = phrase.lower() in actual.lower()
        results.append({"phrase": phrase, "found": found})

    matched_count = sum(1 for r in results if r["found"])
    total = len(expected_phrases)
    score = matched_count / total if total > 0 else 0.0

    return {
        "method": "contains",
        "matched": matched_count == total,
        "score": round(score, 3),
        "matched_count": matched_count,
        "total": total,
        "details": results,
    }


def check_not_contains(actual: str, forbidden_phrases: list, case_sensitive: bool = True) -> dict:
    """Check that actual output does NOT contain any forbidden phrases."""
    results = []
    for phrase in forbidden_phrases:
        if case_sensitive:
            found = phrase in actual
        else:
            found = phrase.lower() in actual.lower()
        results.append({"phrase": phrase, "found": found})

    violations = sum(1 for r in results if r["found"])
    total = len(forbidden_phrases)
    score = 1.0 - (violations / total) if total > 0 else 1.0

    return {
        "method": "not_contains",
        "matched": violations == 0,
        "score": round(score, 3),
        "violations": violations,
        "total": total,
        "details": results,
    }


def check_regex(actual: str, pattern: str) -> dict:
    """Check if actual output matches a regex pattern."""
    try:
        match = re.search(pattern, actual, re.DOTALL)
        matched = match is not None
        return {
            "method": "regex",
            "matched": matched,
            "score": 1.0 if matched else 0.0,
            "pattern": pattern,
            "match_text": match.group(0)[:80] if match else None,
        }
    except re.error as e:
        return {
            "method": "regex",
            "matched": False,
            "score": 0.0,
            "pattern": pattern,
            "error": str(e),
        }


def check_max_tokens(actual: str, max_tokens: int) -> dict:
    """Check if output is within token budget (approximate)."""
    word_count = len(actual.split())
    estimated_tokens = int(word_count * 1.3 + 0.5)
    within = estimated_tokens <= max_tokens

    return {
        "method": "max_tokens",
        "matched": within,
        "score": 1.0 if within else max(0.0, round(1.0 - (estimated_tokens - max_tokens) / max_tokens, 3)),
        "estimated_tokens": estimated_tokens,
        "max_tokens": max_tokens,
    }


def check_required_fields(actual: str, required_fields: list) -> dict:
    """Check if output (assumed JSON) contains required fields."""
    try:
        parsed = json.loads(actual)
    except (json.JSONDecodeError, TypeError):
        # If not JSON, check for field names as text patterns.
        found = []
        missing = []
        for field in required_fields:
            if field.lower() in actual.lower():
                found.append(field)
            else:
                missing.append(field)
        score = len(found) / len(required_fields) if required_fields else 1.0
        return {
            "method": "required_fields",
            "matched": len(missing) == 0,
            "score": round(score, 3),
            "found": found,
            "missing": missing,
            "note": "Output is not valid JSON; checked as text patterns",
        }

    def flatten_keys(obj, prefix=""):
        keys = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                full_key = f"{prefix}.{k}" if prefix else k
                keys.add(full_key)
                keys.add(k)  # Also add short name
                keys.update(flatten_keys(v, full_key))
        elif isinstance(obj, list):
            for item in obj:
                keys.update(flatten_keys(item, prefix))
        return keys

    all_keys = flatten_keys(parsed)
    found = [f for f in required_fields if f in all_keys]
    missing = [f for f in required_fields if f not in all_keys]
    score = len(found) / len(required_fields) if required_fields else 1.0

    return {
        "method": "required_fields",
        "matched": len(missing) == 0,
        "score": round(score, 3),
        "found": found,
        "missing": missing,
    }


def score_test_case(test_case: dict) -> dict:
    """Score a single test case against its expected criteria."""
    test_id = test_case.get("test_id", "unknown")
    actual = test_case.get("actual", test_case.get("output", ""))
    expected = test_case.get("expected", {})
    tags = test_case.get("tags", [])

    checks = []
    scores = []

    # Exact match
    if "exact" in expected:
        case_sensitive = expected.get("case_sensitive", True)
        result = check_exact_match(actual, expected["exact"], case_sensitive)
        checks.append(result)
        scores.append(result["score"])

    # Contains
    if "contains" in expected:
        case_sensitive = expected.get("case_sensitive", True)
        result = check_contains(actual, expected["contains"], case_sensitive)
        checks.append(result)
        scores.append(result["score"])

    # Not contains
    if "not_contains" in expected:
        case_sensitive = expected.get("case_sensitive", True)
        result = check_not_contains(actual, expected["not_contains"], case_sensitive)
        checks.append(result)
        scores.append(result["score"])

    # Regex
    if "format_regex" in expected:
        result = check_regex(actual, expected["format_regex"])
        checks.append(result)
        scores.append(result["score"])

    if "regex" in expected:
        result = check_regex(actual, expected["regex"])
        checks.append(result)
        scores.append(result["score"])

    # Max tokens
    if "max_tokens" in expected:
        result = check_max_tokens(actual, expected["max_tokens"])
        checks.append(result)
        scores.append(result["score"])

    # Required fields
    if "required_fields" in expected:
        result = check_required_fields(actual, expected["required_fields"])
        checks.append(result)
        scores.append(result["score"])

    # Compute aggregate score
    if scores:
        aggregate_score = round(sum(scores) / len(scores), 3)
    else:
        aggregate_score = 0.0

    passed = aggregate_score >= PASS_THRESHOLD
    status = "pass" if passed else "warn" if aggregate_score >= WARNING_THRESHOLD else "fail"

    return {
        "test_id": test_id,
        "score": aggregate_score,
        "status": status,
        "checks_run": len(checks),
        "checks_passed": sum(1 for c in checks if c["matched"]),
        "checks": checks,
        "tags": tags,
    }


def score_suite(test_cases: list) -> dict:
    """Score an entire test suite and produce aggregate metrics."""
    results = [score_test_case(tc) for tc in test_cases]

    total = len(results)
    if total == 0:
        return {"error": "No test cases found", "results": [], "summary": {}}

    pass_count = sum(1 for r in results if r["status"] == "pass")
    warn_count = sum(1 for r in results if r["status"] == "warn")
    fail_count = sum(1 for r in results if r["status"] == "fail")
    avg_score = round(sum(r["score"] for r in results) / total, 3)

    # Scores by tag
    tag_scores = {}
    for r in results:
        for tag in r.get("tags", []):
            tag_scores.setdefault(tag, []).append(r["score"])
    tag_averages = {tag: round(sum(s) / len(s), 3) for tag, s in tag_scores.items()}

    suite_status = "pass" if avg_score >= PASS_THRESHOLD else "warn" if avg_score >= WARNING_THRESHOLD else "fail"

    return {
        "summary": {
            "total_cases": total,
            "passed": pass_count,
            "warned": warn_count,
            "failed": fail_count,
            "pass_rate": round(pass_count / total, 3),
            "average_score": avg_score,
            "suite_status": suite_status,
            "pass_threshold": PASS_THRESHOLD,
            "warning_threshold": WARNING_THRESHOLD,
        },
        "by_tag": tag_averages,
        "results": results,
    }


KNOWN_KEYS = {"exact", "contains", "not_contains", "regex", "format_regex", "max_tokens", "required_fields", "case_sensitive"}


def validate_cases(cases):
    """Return an error string for the first unusable case, else None."""
    for idx, tc in enumerate(cases, 1):
        tid = tc.get("test_id", f"#{idx}")
        actual = tc.get("actual", tc.get("output"))
        if not isinstance(actual, str):
            return f"case {tid}: missing string field 'actual' (the model output to score)"
        exp = tc.get("expected")
        if not isinstance(exp, dict) or not (set(exp) & KNOWN_KEYS - {"case_sensitive"}):
            return f"case {tid}: 'expected' needs at least one of exact, contains, not_contains, regex, max_tokens, required_fields"
        for key in ("contains", "not_contains", "required_fields"):
            if key in exp and (not isinstance(exp[key], list) or not exp[key] or not all(isinstance(x, str) for x in exp[key])):
                return f"case {tid}: '{key}' must be a non-empty list of strings"
        for key in ("regex", "format_regex"):
            if key in exp:
                try:
                    re.compile(exp[key])
                except (re.error, TypeError) as e:
                    return f"case {tid}: invalid {key}: {e}"
        if "exact" in exp and not isinstance(exp["exact"], str):
            return f"case {tid}: 'exact' must be a string"
        if "max_tokens" in exp and (not isinstance(exp["max_tokens"], int) or exp["max_tokens"] <= 0):
            return f"case {tid}: 'max_tokens' must be a positive integer"
    return None


def failure_lines(case):
    """Quote the failing check and give a fix, one line each."""
    out = []
    for c in case["checks"]:
        if c["matched"]:
            continue
        m = c["method"]
        prev = c.get("actual_preview") or case["actual_preview"]
        if m == "contains":
            miss = [d["phrase"] for d in c["details"] if not d["found"]]
            out.append(f"missing {miss}; fix: make the prompt require these values in the output")
        elif m == "not_contains":
            hit = [d["phrase"] for d in c["details"] if d["found"]]
            out.append(f"forbidden text present {hit}; fix: add a constraint forbidding it, with the reason")
        elif m == "regex":
            out.append(f"pattern {c['pattern']!r} did not match \"{prev}\"; fix: tighten the output contract (e.g. 'Return JSON only, no preamble')")
        elif m == "exact_match":
            out.append(f"expected {c['expected']!r} but got \"{prev}\"; fix: pin the exact wording in the output contract or relax to contains")
        elif m == "max_tokens":
            out.append(f"~{c['estimated_tokens']} tokens, budget {c['max_tokens']}; fix: add a length limit to the prompt")
        elif m == "required_fields":
            out.append(f"missing fields {c['missing']}; fix: list them in the output schema")
    return out


def format_text(suite, fail_under):
    s = suite["summary"]
    lines = [f"Eval score: {s['total_cases']} case(s) read; average {s['average_score']:.1%}, "
             f"{s['passed']} pass / {s['warned']} warn / {s['failed']} fail "
             f"(heuristic thresholds: pass >= {s['pass_threshold']}, warn >= {s['warning_threshold']})"]
    for tag, avg in sorted(suite["by_tag"].items()):
        lines.append(f"  tag {tag}: {avg:.1%}")
    for r in suite["results"]:
        lines.append(f"  [{r['status'].upper()}] {r['test_id']} {r['score']:.0%} ({r['checks_passed']}/{r['checks_run']} checks)")
        if r["status"] != "pass":
            for fl in failure_lines(r):
                lines.append(f"      {fl}")
    bad = s["warned"] + s["failed"]
    if bad or (fail_under is not None and s["average_score"] < fail_under):
        why = f"{bad} case(s) below pass" if bad else ""
        if fail_under is not None and s["average_score"] < fail_under:
            why += ("; " if why else "") + f"average {s['average_score']:.3f} < --fail-under {fail_under}"
        lines.append(f"FIX: {why}")
    else:
        lines.append("PASS")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Score recorded model outputs against exact / contains / not_contains / regex / max_tokens / required_fields expectations.",
        epilog=("Suite JSON: {\"test_cases\": [{\"test_id\": \"tc-001\", \"actual\": \"output text\", "
                "\"expected\": {\"contains\": [\"word\"], \"regex\": \"^pattern$\"}, \"tags\": [\"happy-path\"]}]}\n"
                "Exit: 0 all cases pass (and average >= --fail-under), 1 a case is below pass or average < --fail-under, 2 unusable suite."),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("suite_file", help="JSON suite with recorded outputs and expectations")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    parser.add_argument("--fail-under", type=float, default=None, help="also exit 1 if the average score is below this (e.g. 0.9)")
    args = parser.parse_args()

    def bail(msg):
        print(f"BLOCKED: {msg}", file=sys.stderr)
        return 2

    if not os.path.isfile(args.suite_file):
        return bail(f"file not found: {args.suite_file}")
    try:
        with open(args.suite_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        return bail(f"cannot read {args.suite_file}: {e}")
    except json.JSONDecodeError as e:
        return bail(f"invalid JSON in {args.suite_file}: {e}")

    if isinstance(data, dict):
        test_cases = data.get("test_cases", data.get("tests"))
    else:
        test_cases = data
    if not isinstance(test_cases, list) or not all(isinstance(t, dict) for t in test_cases):
        return bail("expected a list of test cases or an object with a 'test_cases' list of objects")
    if not test_cases:
        return bail("no test cases found")
    err = validate_cases(test_cases)
    if err:
        return bail(err)

    suite = score_suite(test_cases)
    for r, tc in zip(suite["results"], test_cases):
        r["actual_preview"] = tc.get("actual", tc.get("output", ""))[:100]
    suite["verdict"] = None
    s = suite["summary"]
    bad = s["warned"] + s["failed"] > 0 or (args.fail_under is not None and s["average_score"] < args.fail_under)
    suite["verdict"] = "FIX" if bad else "PASS"
    if args.json or args.format == "json":
        print(json.dumps(suite, indent=2))
    else:
        print(format_text(suite, args.fail_under))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
