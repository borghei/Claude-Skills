#!/usr/bin/env python3
"""OKR Validator - Validate and score OKR sets against quality criteria.

Checks that objectives are qualitative and inspirational, key results are
measurable outcomes (not outputs), and each set follows the Radical Focus
framework. Scores each OKR set 0-100 and provides improvement suggestions.

Usage:
    python okr_validator.py --input okrs.json
    python okr_validator.py --input okrs.json --format json
    python okr_validator.py --demo
    python okr_validator.py --demo --format json

Input JSON format:
    {
        "okr_sets": [
            {
                "objective": "Become the most trusted onboarding experience",
                "key_results": [
                    {
                        "description": "Reduce time-to-first-value",
                        "metric": "minutes to first completed task",
                        "target_value": 5,
                        "current_value": 18
                    }
                ]
            }
        ]
    }

Standard library only. No external dependencies.
"""

import argparse
import json
import re
import sys
import textwrap


# Words that suggest an output (task/activity) rather than an outcome
OUTPUT_VERBS = [
    "launch", "build", "implement", "create", "develop", "design",
    "deploy", "ship", "release", "write", "publish", "deliver",
    "migrate", "refactor", "integrate", "set up", "configure",
    "hire", "onboard", "train", "document", "automate",
]

DEMO_DATA = {
    "okr_sets": [
        {
            "objective": "Become the most trusted onboarding experience in our category",
            "key_results": [
                {
                    "description": "Reduce time-to-first-value for new users",
                    "metric": "minutes to first completed task",
                    "target_value": 5,
                    "current_value": 18,
                },
                {
                    "description": "Increase onboarding completion rate",
                    "metric": "percent of users completing onboarding",
                    "target_value": 85,
                    "current_value": 52,
                },
                {
                    "description": "Keep support tickets per 100 new users falling",
                    "metric": "support tickets per 100 new users in first 14 days",
                    "target_value": 9,
                    "current_value": 11,
                    "counter_metric": True,
                },
            ],
        },
        {
            "objective": "Increase revenue by 25%",
            "key_results": [
                {
                    "description": "Launch 5 new features",
                    "metric": "features launched",
                    "target_value": 5,
                    "current_value": 0,
                },
                {
                    "description": "Build a new billing system",
                    "metric": "system built",
                    "target_value": 1,
                    "current_value": 0,
                },
            ],
        },
        {
            "objective": "Make our platform the fastest way for teams to collaborate on documents",
            "key_results": [
                {
                    "description": "Reduce average document collaboration cycle time",
                    "metric": "hours from draft to final version",
                    "target_value": 4,
                    "current_value": 24,
                },
                {
                    "description": "Increase concurrent editing adoption",
                    "metric": "percent of documents with 2+ simultaneous editors",
                    "target_value": 40,
                    "current_value": 12,
                },
                {
                    "description": "Reduce context-switching during collaboration",
                    "metric": "average tool switches per collaboration session",
                    "target_value": 1,
                    "current_value": 4,
                    "counter_metric": True,
                },
            ],
        },
    ]
}


def _issue(severity, message, fix=None, quote=None):
    d = {"severity": severity, "message": message}
    if quote is not None:
        d["quote"] = quote
    if fix:
        d["fix"] = fix
    return d


def _num(v):
    """Return v as float if it is a real number (not bool), else None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


COUNTER_HINTS = ("counter", "guardrail", "without", "while keeping", "while holding",
                 "no increase", "no drop", "no more than", "at most", "stay below",
                 "stay above", "not exceed", "does not", "do not", "churn", "error rate",
                 "complaint", "refund")


def validate_objective(objective) -> dict:
    """Validate an objective string. Returns issues and score."""
    issues = []
    score = 100
    if not isinstance(objective, str) or not objective.strip():
        return {"score": 0, "issues": [_issue(
            "error", "Objective is missing or not text.",
            fix="Write one qualitative sentence, e.g. 'Become the most trusted onboarding experience in our category'.",
            quote=repr(objective))]}
    q = objective
    words = objective.split()

    if re.search(r'\d+', objective):
        issues.append(_issue(
            "warning", "Objective contains numbers (internal heuristic: objectives are qualitative).",
            fix="Remove the number from the objective and put it in a key result with a metric and target.",
            quote=q))
        score -= 20

    if len(words) < 5:
        issues.append(_issue(
            "error", f"Objective has {len(words)} word(s); under 5 is too thin to be inspirational (heuristic).",
            fix="Name who it is for and the change they will notice, in 6-15 words.", quote=q))
        score -= 40

    if len(words) > 25:
        issues.append(_issue(
            "info", f"Objective has {len(words)} words; over 25 is hard to remember (heuristic).",
            fix="Cut to one clause under 15 words.", quote=q))
        score -= 5

    vague_words = ["improve", "better", "enhance", "optimize", "good", "great", "nice"]
    found_vague = [w for w in vague_words if w in objective.lower().split()]
    if found_vague and len(words) < 10:
        issues.append(_issue(
            "warning", f"Objective uses vague language ({', '.join(found_vague)}).",
            fix=f"Replace '{found_vague[0]}' with the specific change, e.g. 'Make onboarding the fastest in our category'.",
            quote=q))
        score -= 10

    if not issues:
        issues.append(_issue("pass", "Objective is qualitative and appears well-formed.", quote=q))
    return {"score": max(score, 0), "issues": issues}


def validate_key_result(kr, index: int) -> dict:
    """Validate a single key result. Returns issues and score."""
    issues = []
    score = 100
    if not isinstance(kr, dict):
        return {"score": 0, "issues": [_issue(
            "error", f"KR{index}: not an object.",
            fix='Use {"description", "metric", "target_value", "current_value"}.', quote=repr(kr))]}

    description = kr.get("description") if isinstance(kr.get("description"), str) else ""
    metric = kr.get("metric") if isinstance(kr.get("metric"), str) else ""
    raw_t, raw_c = kr.get("target_value"), kr.get("current_value")
    target_value, current_value = _num(raw_t), _num(raw_c)
    q = description or metric or repr(kr)

    if len(description.split()) < 3:
        issues.append(_issue(
            "error", f"KR{index}: description has {len(description.split())} word(s); a key result needs a readable statement of the change.",
            fix="Write 'Reduce <thing> from <baseline> to <target>' in at least 3 words.", quote=description or "(missing)"))
        score -= 30

    if raw_t is None:
        issues.append(_issue("error", f"KR{index}: missing target_value. Key results must be measurable.",
                             fix="Add a numeric target_value (e.g. 85).", quote=q))
        score -= 30
    elif target_value is None:
        issues.append(_issue("error", f"KR{index}: target_value is not a number.",
                             fix="Use a plain number such as 85 (put the unit in 'metric').", quote=repr(raw_t)))
        score -= 30

    if raw_c is None:
        issues.append(_issue("warning", f"KR{index}: missing current_value; no baseline to measure progress from.",
                             fix="Add today's measured value as current_value.", quote=q))
        score -= 10
    elif current_value is None:
        issues.append(_issue("error", f"KR{index}: current_value is not a number.",
                             fix="Use a plain number for today's baseline.", quote=repr(raw_c)))
        score -= 20

    if len(metric.strip()) < 3:
        issues.append(_issue("error", f"KR{index}: missing metric (what unit is measured?).",
                             fix="Add e.g. 'percent of users completing onboarding'.", quote=metric or "(missing)"))
        score -= 20

    desc_lower = description.lower()
    found_outputs = [v for v in OUTPUT_VERBS if desc_lower.startswith(v + " ")
                     or any(f" {w} {v} " in f" {desc_lower} " for w in ("to", "and", "will", "then"))]
    if found_outputs:
        issues.append(_issue(
            "warning", f"KR{index}: output-oriented language ({', '.join(found_outputs)}); key results measure outcomes, not activities.",
            fix=f"Ask what result '{description}' produces and state that result as the KR (e.g. 'Increase <outcome> from X to Y').",
            quote=description))
        score -= 25

    if target_value is not None and current_value is not None and target_value == current_value:
        issues.append(_issue("error", f"KR{index}: target equals current value ({raw_t}); no improvement to measure.",
                             fix="Set a target that stretches beyond today's value.", quote=q))
        score -= 30

    if not issues:
        issues.append(_issue("pass", f"KR{index}: well-formed measurable key result.", quote=q))
    return {"score": max(score, 0), "issues": issues}


def validate_okr_set(okr_set: dict, set_index: int) -> dict:
    """Validate a complete OKR set (objective + key results)."""
    objective = okr_set.get("objective", "")
    key_results = okr_set.get("key_results", [])
    bad_kr_list = not isinstance(key_results, list)
    if bad_kr_list:
        key_results = []

    result = {
        "set_index": set_index,
        "objective": objective if isinstance(objective, str) else repr(objective),
        "objective_validation": validate_objective(objective),
        "key_result_validations": [],
        "structural_issues": [],
        "overall_score": 0,
    }

    # Validate KR count
    kr_count = len(key_results)
    if kr_count == 0:
        result["structural_issues"].append({
            "severity": "error",
            "message": "No key results defined. Each objective needs exactly 3 key results.",
            "fix": "Add three KRs: primary, second dimension, counter-metric.",
            "quote": objective,
        })
    elif kr_count < 3:
        result["structural_issues"].append({
            "severity": "warning",
            "message": f"Only {kr_count} key result(s). Best practice is exactly 3 per objective.",
            "fix": "Add a second-dimension KR and a counter-metric.", "quote": objective,
        })
    elif kr_count > 3:
        result["structural_issues"].append({
            "severity": "warning",
            "message": f"{kr_count} key results defined. More than 3 dilutes focus. Pick the 3 most important.",
            "fix": "Move the extra KRs to an initiatives list.", "quote": objective,
        })

    if bad_kr_list:
        result["structural_issues"].append(_issue(
            "error", "key_results is not a list.", fix="Use a list of three key result objects.",
            quote=repr(okr_set.get("key_results"))))

    descs = [str(k.get("description", "")).strip().lower() for k in key_results if isinstance(k, dict)]
    dups = sorted({d for d in descs if d and descs.count(d) > 1})
    for d in dups:
        result["structural_issues"].append(_issue(
            "error", "Duplicate key results.", fix="Replace the copies with distinct outcomes (primary, second dimension, counter-metric).",
            quote=d))

    if kr_count >= 2:
        def _is_counter(k):
            if not isinstance(k, dict):
                return False
            if k.get("counter_metric") is True:
                return True
            text = f"{k.get('description', '')} {k.get('metric', '')}".lower()
            return any(h in text for h in COUNTER_HINTS)
        if not any(_is_counter(k) for k in key_results):
            result["structural_issues"].append(_issue(
                "error", "No counter-metric found (a KR that would expose gaming the others).",
                fix='Add a KR such as "Keep support tickets per 100 users at or below 4" or set "counter_metric": true on an existing KR.',
                quote=objective))
            result["missing_counter_metric"] = True

    # Validate each KR
    kr_scores = []
    for i, kr in enumerate(key_results, 1):
        kr_validation = validate_key_result(kr, i)
        result["key_result_validations"].append(kr_validation)
        kr_scores.append(kr_validation["score"])

    # Calculate overall score
    obj_score = result["objective_validation"]["score"]
    kr_avg = sum(kr_scores) / len(kr_scores) if kr_scores else 0

    # Structural penalty
    structural_penalty = 0
    if kr_count == 0:
        structural_penalty = 40
    elif kr_count != 3:
        structural_penalty = 10
    if dups:
        structural_penalty += 40
    if result.get("missing_counter_metric"):
        structural_penalty += 10

    result["overall_score"] = max(
        int(obj_score * 0.3 + kr_avg * 0.6 + (100 - min(structural_penalty, 100)) * 0.1),
        0,
    )

    all_issues = (result["objective_validation"]["issues"] + result["structural_issues"]
                  + [i for k in result["key_result_validations"] for i in k["issues"]])
    result["has_error"] = any(i["severity"] == "error" for i in all_issues)
    if result["has_error"]:
        result["overall_score"] = min(result["overall_score"], 60)

    # Generate suggestions
    result["suggestions"] = _generate_suggestions(result)

    return result


def _generate_suggestions(result: dict) -> list[str]:
    """Generate improvement suggestions based on validation results."""
    suggestions = []

    obj_score = result["objective_validation"]["score"]
    if obj_score < 80:
        suggestions.append(
            "Rewrite the objective to be qualitative and inspirational. "
            "Remove numbers and metrics -- those belong in key results."
        )

    kr_validations = result["key_result_validations"]
    output_krs = []
    for i, krv in enumerate(kr_validations, 1):
        for issue in krv["issues"]:
            if "output-oriented" in issue.get("message", ""):
                output_krs.append(i)

    if output_krs:
        kr_list = ", ".join(f"KR{k}" for k in output_krs)
        suggestions.append(
            f"{kr_list} read like tasks, not outcomes. For each, ask 'So what? What result does "
            f"completing this produce?' and use that result as the key result instead."
        )

    if len(kr_validations) != 3:
        suggestions.append(
            "Adjust to exactly 3 key results. Include one counter-metric to prevent gaming."
        )

    if result["overall_score"] >= 80:
        suggestions.append("This OKR set is strong. Confirm 60-70% confidence in hitting targets.")

    return suggestions


def format_text_report(results: list[dict], demo: bool = False, threshold: int = 80) -> str:
    """Format validation results as human-readable text."""
    lines = []
    if demo:
        lines.append("DEMO DATA (built-in sample, not your OKRs)")
    lines.append("=" * 60)
    lines.append("OKR VALIDATION REPORT")
    lines.append("=" * 60)
    lines.append("")

    for r in results:
        lines.append(f"--- OKR Set {r['set_index']} (Score: {r['overall_score']}/100) ---")
        lines.append(f"Objective: \"{r['objective']}\"")
        lines.append("")

        # Objective issues
        lines.append("  Objective Validation:")
        for issue in r["objective_validation"]["issues"]:
            icon = _severity_icon(issue["severity"])
            lines.extend(_fmt_issue(icon, issue))
        lines.append("")

        # Structural issues
        if r["structural_issues"]:
            lines.append("  Structure:")
            for issue in r["structural_issues"]:
                icon = _severity_icon(issue["severity"])
                lines.extend(_fmt_issue(icon, issue))
            lines.append("")

        # KR issues
        if r["key_result_validations"]:
            lines.append("  Key Results:")
            for krv in r["key_result_validations"]:
                for issue in krv["issues"]:
                    icon = _severity_icon(issue["severity"])
                    lines.extend(_fmt_issue(icon, issue))
            lines.append("")

        # Suggestions
        if r["suggestions"]:
            lines.append("  Suggestions:")
            for s in r["suggestions"]:
                wrapped = textwrap.fill(s, width=70, initial_indent="    -> ", subsequent_indent="       ")
                lines.append(wrapped)
            lines.append("")

    # Summary
    lines.append("=" * 60)
    scores = [r["overall_score"] for r in results]
    avg_score = sum(scores) / len(scores) if scores else 0
    lines.append(f"Average Score: {avg_score:.0f}/100")
    lines.append(f"Sets Evaluated: {len(results)}")

    strong = sum(1 for s in scores if s >= 80)
    needs_work = sum(1 for s in scores if s < 80)
    lines.append(f"Strong: {strong}  |  Needs Work: {needs_work}")
    lines.append("=" * 60)
    nbad = sum(1 for r in results if r["overall_score"] < threshold or r.get("has_error"))
    kr_total = sum(len(r["key_result_validations"]) for r in results)
    lines.append(f"Read: {len(results)} OKR set(s), {kr_total} key result(s).")
    lines.append("PASS" if not nbad else f"FIX {nbad} of {len(results)} set(s)")

    return "\n".join(lines)


def _fmt_issue(icon, issue):
    out = [f"    {icon} {issue['message']}"]
    if issue.get("quote") and issue["severity"] != "pass":
        out.append(f"           input: \"{issue['quote']}\"")
    if issue.get("fix"):
        out.append(f"           fix:   {issue['fix']}")
    return out


def _severity_icon(severity: str) -> str:
    return {
        "error": "[ERROR]",
        "warning": "[WARN] ",
        "info": "[INFO] ",
        "pass": "[OK]   ",
    }.get(severity, "[????] ")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and score OKR sets against quality criteria.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            Examples:
              python okr_validator.py --demo
              python okr_validator.py --input okrs.json
              python okr_validator.py --input okrs.json --format json --threshold 80

            Exit codes: 0 every set scores >= threshold with no errors, 1 at least one below or with an error, 2 bad input.
            Input: {"okr_sets": [{"objective": "...", "key_results": [{"description",
              "metric", "target_value", "current_value"}]}]} - see assets/sample_okrs.json
        """),
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--input",
        help="Path to JSON file containing OKR sets to validate",
    )
    group.add_argument(
        "--demo",
        action="store_true",
        help="Run validation on built-in demo data (mix of good and bad OKRs)",
    )
    parser.add_argument(
        "--threshold", type=int, default=80,
        help="Minimum set score to pass (default 80, the 'Strong' line); exit 1 below it",
    )
    parser.add_argument("--json", dest="format", action="store_const", const="json",
                        help="Alias for --format json")
    parser.add_argument(
        "--format",
        choices=["text", "json"],
        default="text",
        help="Output format: text (default) or json",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.demo:
        data = DEMO_DATA
    else:
        try:
            with open(args.input, "r", encoding="utf-8") as f:
                data = json.load(f)
        except OSError as e:
            print(f"error: cannot read {args.input}: {e.strerror or e}", file=sys.stderr)
            return 2
        except ValueError as e:
            print(f"error: invalid JSON in {args.input}: {e}", file=sys.stderr)
            return 2

    okr_sets = data.get("okr_sets") if isinstance(data, dict) else None
    if not isinstance(okr_sets, list) or not okr_sets or not all(isinstance(o, dict) for o in okr_sets):
        print("error: input must be a JSON object with a non-empty 'okr_sets' list of objects", file=sys.stderr)
        return 2

    try:
        results = [validate_okr_set(okr_set, i) for i, okr_set in enumerate(okr_sets, 1)]
    except (AttributeError, TypeError) as e:
        print(f"error: malformed OKR set: {e}", file=sys.stderr)
        return 2

    below = [r["set_index"] for r in results if r["overall_score"] < args.threshold or r.get("has_error")]
    if args.format == "json":
        out = {"demo": bool(args.demo), "threshold": args.threshold, "sets_read": len(results),
               "verdict": "FIX" if below else "PASS", "failing_sets": below, "results": results}
        if args.demo:
            out["label"] = "DEMO DATA"
        print(json.dumps(out, indent=2))
    else:
        print(format_text_report(results, args.demo, args.threshold))
    if below:
        print(f"Below threshold {args.threshold}: set(s) {', '.join(map(str, below))}", file=sys.stderr)
    return 1 if below else 0


if __name__ == "__main__":
    sys.exit(main())
