#!/usr/bin/env python3
"""Validate ML pipeline definitions for completeness, ordering, and best practices.

Reads a pipeline definition file (JSON) and checks for missing stages,
incorrect ordering, missing validation gates, absent monitoring hooks,
and configuration issues.

Usage:
    python3 pipeline_validator.py pipeline.json
    python3 pipeline_validator.py --pipeline pipeline.json --strict --format json

Exit codes: 0 no errors or warnings, 1 at least one error or warning,
2 unusable input (missing/unreadable file, invalid JSON, empty object, "stages" not a list
of objects). Info-level findings (strict only) do not change the exit code.
Inputs that come from outside the pipeline (e.g. a held-out test set) are declared in a
top-level "external_inputs" list so they are not reported as unresolved.

Pipeline definition format:
{
    "name": "fraud_detection_training",
    "stages": [
        {
            "name": "data_ingestion",
            "type": "data",
            "inputs": ["raw_transactions"],
            "outputs": ["cleaned_data"],
            "timeout_minutes": 30
        },
        {
            "name": "feature_engineering",
            "type": "transform",
            "inputs": ["cleaned_data"],
            "outputs": ["feature_set"],
            "validation": {"null_check": true, "schema_check": true}
        },
        {
            "name": "model_training",
            "type": "train",
            "inputs": ["feature_set"],
            "outputs": ["trained_model"],
            "parameters": {"algorithm": "xgboost"}
        },
        {
            "name": "model_evaluation",
            "type": "evaluate",
            "inputs": ["trained_model", "test_data"],
            "outputs": ["metrics"],
            "gate": {"metric": "f1", "threshold": 0.85}
        },
        {
            "name": "model_deployment",
            "type": "deploy",
            "inputs": ["trained_model", "metrics"],
            "outputs": ["serving_endpoint"],
            "rollback": true
        }
    ],
    "external_inputs": ["raw_transactions", "test_data"],
    "schedule": "0 2 * * 1",
    "notifications": {"on_failure": "ml-team@company.com"}
}
"""

import argparse
import json
import os
import re
import sys


# ---------------------------------------------------------------------------
# Validation rules
# ---------------------------------------------------------------------------

REQUIRED_STAGE_TYPES = {"data", "transform", "train", "evaluate"}
RECOMMENDED_STAGE_TYPES = {"deploy", "monitor"}
VALID_STAGE_TYPES = {"data", "transform", "train", "evaluate", "deploy", "monitor", "validate", "register", "test"}

EXPECTED_ORDER = ["data", "transform", "train", "evaluate", "deploy", "monitor"]
CRON_PATTERN = re.compile(r"^(\*|[0-9,\-\/]+)\s+(\*|[0-9,\-\/]+)\s+(\*|[0-9,\-\/]+)\s+(\*|[0-9,\-\/]+)\s+(\*|[0-9,\-\/]+)$")


CRON_RANGES = [(0, 59), (0, 23), (1, 31), (1, 12), (0, 7)]


def _valid_cron(expr) -> bool:
    if not isinstance(expr, str) or not CRON_PATTERN.match(expr.strip()):
        return False
    for field, (lo, hi) in zip(expr.split(), CRON_RANGES):
        for part in field.split(","):
            base, _, step = part.partition("/")
            if step and not step.isdigit():
                return False
            if base == "*":
                continue
            for n in base.split("-"):
                if not n.isdigit() or not lo <= int(n) <= hi:
                    return False
    return True


def _validate_pipeline(pipeline: dict, strict: bool = False) -> list:
    issues = []
    name = pipeline.get("name", "(unnamed)")

    # Top-level checks
    if not pipeline.get("name"):
        issues.append({"severity": "error", "rule": "MISSING_NAME", "message": "Pipeline is missing a 'name' field."})

    stages = pipeline.get("stages", [])
    if not stages:
        issues.append({"severity": "error", "rule": "NO_STAGES", "message": "Pipeline has no stages defined."})
        return issues

    # Check required stage types
    stage_types = [s.get("type", "unknown") for s in stages]
    for req in REQUIRED_STAGE_TYPES:
        if req not in stage_types:
            issues.append({
                "severity": "error",
                "rule": "MISSING_REQUIRED_STAGE",
                "message": f"Pipeline is missing a required '{req}' stage.",
            })

    for rec in RECOMMENDED_STAGE_TYPES:
        if rec not in stage_types and strict:
            issues.append({
                "severity": "warning",
                "rule": "MISSING_RECOMMENDED_STAGE",
                "message": f"Pipeline is missing recommended '{rec}' stage.",
                "fix": f'Add a stage with "type": "{rec}" (or ignore this strict-only note).',
            })

    # Per-stage validation
    all_outputs = set(pipeline.get("external_inputs") or [])
    stage_names = []

    for i, stage in enumerate(stages):
        sname = stage.get("name", f"stage_{i}")
        stype = stage.get("type", "unknown")
        stage_names.append(sname)

        # Required fields
        if not stage.get("name"):
            issues.append({"severity": "error", "rule": "STAGE_MISSING_NAME", "message": f"Stage #{i+1} is missing a name."})

        if stype not in VALID_STAGE_TYPES:
            issues.append({"severity": "warning", "rule": "UNKNOWN_STAGE_TYPE", "message": f"Stage '{sname}' has unknown type '{stype}'."})

        # Inputs/outputs
        inputs = stage.get("inputs", [])
        outputs = stage.get("outputs", [])

        if not outputs:
            issues.append({"severity": "warning", "rule": "NO_OUTPUTS", "message": f"Stage '{sname}' defines no outputs."})

        # Check that inputs are produced by earlier stages (except first stage)
        if inputs:
            for inp in inputs:
                if inp not in all_outputs:
                    issues.append({
                        "severity": "warning",
                        "rule": "UNRESOLVED_INPUT",
                        "message": f"Stage '{sname}' requires input '{inp}' which is not produced by any earlier stage.",
                    })

        for out in outputs:
            if out in all_outputs:
                issues.append({
                    "severity": "warning",
                    "rule": "DUPLICATE_OUTPUT",
                    "message": f"Output '{out}' is produced by multiple stages.",
                })
            all_outputs.add(out)

        # Evaluation gate
        if stype == "evaluate" and not stage.get("gate"):
            issues.append({
                "severity": "warning" if not strict else "error",
                "rule": "MISSING_EVAL_GATE",
                "message": f"Evaluation stage '{sname}' has no quality gate defined. Models may deploy without validation.",
            })

        # Deploy should have rollback
        if stype == "deploy" and not stage.get("rollback"):
            issues.append({
                "severity": "warning",
                "rule": "NO_ROLLBACK",
                "message": f"Deploy stage '{sname}' has no rollback configuration.",
            })

        # Timeout
        if strict and not stage.get("timeout_minutes"):
            issues.append({
                "severity": "info",
                "rule": "NO_TIMEOUT",
                "message": f"Stage '{sname}' has no timeout configured.",
            })

    # Ordering check
    order_positions = {}
    for i, stype in enumerate(stage_types):
        if stype in EXPECTED_ORDER:
            order_positions[stype] = i

    for a, b in zip(EXPECTED_ORDER, EXPECTED_ORDER[1:]):
        if a in order_positions and b in order_positions:
            if order_positions[a] > order_positions[b]:
                issues.append({
                    "severity": "error",
                    "rule": "STAGE_ORDER",
                    "message": f"Stage type '{a}' appears after '{b}'; expected order: {' -> '.join(EXPECTED_ORDER)}.",
                })

    # Duplicate stage names
    seen_names = set()
    for sn in stage_names:
        if sn in seen_names:
            issues.append({"severity": "error", "rule": "DUPLICATE_STAGE_NAME", "message": f"Duplicate stage name: '{sn}'."})
        seen_names.add(sn)

    # Schedule validation
    schedule = pipeline.get("schedule")
    if schedule is not None and not _valid_cron(schedule):
        issues.append({"severity": "warning", "rule": "INVALID_SCHEDULE", "message": f"Schedule '{schedule}' is not a valid 5-field cron expression."})

    # Notifications
    if not pipeline.get("notifications"):
        issues.append({"severity": "warning", "rule": "NO_NOTIFICATIONS", "message": "Pipeline has no notification configuration for failures."})

    return issues


FIXES = {
    "MISSING_NAME": 'Add a top-level "name": "<pipeline_name>".',
    "NO_STAGES": 'Add a "stages" list with at least data, transform, train and evaluate stages.',
    "MISSING_REQUIRED_STAGE": 'Add a stage with that "type" (see the pipeline format in the module docstring).',
    "MISSING_RECOMMENDED_STAGE": 'Add a "deploy" and/or "monitor" stage, or ignore this strict-only note.',
    "STAGE_MISSING_NAME": 'Give the stage a unique "name".',
    "UNKNOWN_STAGE_TYPE": "Use one of: data, transform, train, evaluate, deploy, monitor, validate, register, test.",
    "NO_OUTPUTS": 'Declare an "outputs" list so later stages can depend on this stage.',
    "UNRESOLVED_INPUT": 'Produce the input in an earlier stage, or list it under top-level "external_inputs" if it comes from outside.',
    "DUPLICATE_OUTPUT": "Rename one of the outputs so every artifact has a single producer.",
    "MISSING_EVAL_GATE": 'Add "gate": {"metric": "<metric>", "threshold": <value>} to the evaluate stage.',
    "NO_ROLLBACK": 'Add "rollback": true (and make sure the previous model version is kept).',
    "NO_TIMEOUT": 'Add "timeout_minutes": <n> to the stage.',
    "STAGE_ORDER": "Reorder the stages to follow data -> transform -> train -> evaluate -> deploy -> monitor.",
    "DUPLICATE_STAGE_NAME": "Rename one of the stages; names must be unique.",
    "INVALID_SCHEDULE": 'Use a 5-field cron expression such as "0 2 * * 1" with in-range values.',
    "NO_NOTIFICATIONS": 'Add "notifications": {"on_failure": "<address or channel>"}.',
}


def validate(pipeline: dict, strict: bool = False) -> dict:
    issues = _validate_pipeline(pipeline, strict)
    for i in issues:
        i.setdefault("fix", FIXES.get(i["rule"], ""))
    errors = sum(1 for i in issues if i["severity"] == "error")
    warnings = sum(1 for i in issues if i["severity"] == "warning")
    infos = sum(1 for i in issues if i["severity"] == "info")

    return {
        "pipeline_name": pipeline.get("name", "(unnamed)"),
        "total_stages": len(pipeline.get("stages", [])),
        "total_issues": len(issues),
        "errors": errors,
        "warnings": warnings,
        "info": infos,
        "valid": errors == 0 and warnings == 0,
        "issues": issues,
    }


def _fail(msg):
    print(f"BLOCKED: {msg}", file=sys.stderr)
    sys.exit(2)


def main():
    parser = argparse.ArgumentParser(description="Validate ML pipeline definitions for completeness and best practices.")
    parser.add_argument("path", nargs="?", help="pipeline definition JSON file (same as --pipeline)")
    parser.add_argument("--pipeline", help="pipeline definition JSON file")
    parser.add_argument("--strict", action="store_true", help="strict validation (recommended stages, timeouts, gate errors)")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="output format (default text)")
    parser.add_argument("--json", action="store_true", help="alias for --format json")
    args = parser.parse_args()

    path = args.pipeline or args.path
    if not path:
        _fail("no pipeline file given (pass a path or --pipeline <file>)")
    if not os.path.isfile(path):
        _fail(f"file not found: {path}")
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            pipeline = json.load(f)
    except (OSError, UnicodeDecodeError) as e:
        _fail(f"cannot read {path}: {e}")
    except json.JSONDecodeError as e:
        _fail(f"{path} is not valid JSON: {e}")

    if not isinstance(pipeline, dict) or not pipeline:
        _fail("pipeline definition must be a non-empty JSON object")
    stages = pipeline.get("stages")
    if not isinstance(stages, list) or not stages or not all(isinstance(s, dict) for s in stages):
        _fail('"stages" must be a non-empty list of objects')
    for key in ("inputs", "outputs"):
        for s in stages:
            if key in s and not (isinstance(s[key], list) and all(isinstance(x, str) for x in s[key])):
                _fail(f'stage "{s.get("name", "?")}": "{key}" must be a list of strings')
    ext = pipeline.get("external_inputs", [])
    if not isinstance(ext, list) or not all(isinstance(x, str) for x in ext):
        _fail('"external_inputs" must be a list of strings')

    result = validate(pipeline, args.strict)
    findings = result["errors"] + result["warnings"]

    if args.json or args.format == "json":
        print(json.dumps(result, indent=2))
    else:
        print(f"Read pipeline '{result['pipeline_name']}' with {result['total_stages']} stage(s)")
        for issue in result["issues"]:
            print(f"  [{issue['severity'].upper()}] {issue['rule']}: {issue['message']}")
            print(f"    fix: {issue['fix']}")
        print()
        if findings:
            print(f"FIX {findings} issue(s): {result['errors']} error(s), {result['warnings']} warning(s)")
        else:
            print(f"PASS pipeline '{result['pipeline_name']}' has no errors or warnings")
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
