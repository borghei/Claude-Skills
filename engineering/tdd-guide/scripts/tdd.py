#!/usr/bin/env python3
"""Command-line entry point for the tdd-guide modules.

Subcommands:
  coverage  Parse an LCOV / Istanbul JSON / Cobertura XML report, list files below the
            threshold with uncovered lines, and exit 1 when any gap remains (a CI gate).
  generate  Turn a requirements JSON (user stories, acceptance criteria, error and edge
            cases) into a framework-specific test file of stubs to fill in.
  quality   Score an existing test file: assertion density, isolation, naming, smells.
  phase     Check one red-green-refactor step from the files and the test run's status.
  fixtures  Build boundary values, edge-case scenarios and seeded mock records from a spec.
  convert   Rewrite a test file's suite and test names into another framework; bodies become
            failing stubs that point at the source line to port.

Usage:
  python scripts/tdd.py coverage assets/sample_coverage_report.lcov --threshold 80
  python scripts/tdd.py coverage assets/sample_coverage_gaps.lcov --format json
  python scripts/tdd.py generate assets/sample_input_python.json --module discount
  python scripts/tdd.py quality path/to/test_file.py
  python scripts/tdd.py phase red --test tests/test_discount.py --status failed
  python scripts/tdd.py fixtures assets/sample_fixture_spec.json --fixture-format python
  python scripts/tdd.py convert assets/sample_jest_test.ts --to pytest

Exit codes: 0 ok (coverage: every file meets the threshold; phase: step complete),
1 coverage gaps found or phase step not complete, 2 bad input (missing or unreadable file,
unknown report format, invalid JSON, missing phase file, empty spec, no tests found).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict


import os  # noqa: E402
import importlib.util as _ilu  # noqa: E402


def _sibling(name):
    """Load a sibling script as a module (keeps each script standalone)."""
    if name in sys.modules and hasattr(sys.modules[name], "__file__"):
        return sys.modules[name]
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = _ilu.spec_from_file_location(name, path)
    mod = _ilu.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


CoverageAnalyzer = _sibling("coverage_analyzer").CoverageAnalyzer
FormatDetector = _sibling("format_detector").FormatDetector
MetricsCalculator = _sibling("metrics_calculator").MetricsCalculator
TestFramework = _sibling("test_generator").TestFramework
TestGenerator = _sibling("test_generator").TestGenerator
OutputFormatter = _sibling("output_formatter").OutputFormatter
TDDWorkflow = _sibling("tdd_workflow").TDDWorkflow
FixtureGenerator = _sibling("fixture_generator").FixtureGenerator
_adapter = _sibling("framework_adapter")
FrameworkAdapter, Framework, Language = _adapter.FrameworkAdapter, _adapter.Framework, _adapter.Language


def fail(message: str) -> None:
    """Print a one-line error and exit 2."""
    print(f"error: {message}", file=sys.stderr)
    sys.exit(2)


def read_text(path: str) -> str:
    file = Path(path)
    if not file.is_file():
        fail(f"file not found: {path}")
    try:
        text = file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        fail(f"cannot read {path}: {exc}")
    if not text.strip():
        fail(f"{path} is empty")
    return text


def cmd_coverage(args: argparse.Namespace) -> int:
    content = read_text(args.report)
    fmt = FormatDetector().detect_coverage_format(content)
    if fmt == "unknown":
        fail(f"{args.report}: not an LCOV, Istanbul JSON or Cobertura XML report")
    if fmt == "json":
        try:
            entries = json.loads(content)
        except json.JSONDecodeError:
            entries = None
        ok = isinstance(entries, dict) and bool(entries) and all(
            isinstance(v, dict) and ("s" in v or "statementMap" in v) for v in entries.values())
        if not ok:
            fail(f"{args.report}: JSON is not an Istanbul coverage report (no per-file statement data)")
    analyzer = CoverageAnalyzer()
    try:
        analyzer.parse_coverage_report(content, fmt)
    except (ValueError, KeyError, TypeError) as exc:
        fail(f"{args.report}: could not parse {fmt} report: {exc}")
    if not analyzer.coverage_data:
        fail(f"{args.report}: report contains no file entries")
    summary = analyzer.calculate_summary()
    gaps = analyzer.identify_gaps(threshold=args.threshold)
    result = {"format": fmt, "threshold": args.threshold, "summary": summary,
              "gaps": gaps, "recommendations": analyzer.generate_recommendations()}
    if args.format == "json":
        print(json.dumps(result, indent=2, default=str))
    elif args.format == "markdown":
        print(coverage_markdown(result))
    else:
        print(f"Coverage ({fmt}): lines {summary['line_coverage']}%  branches "
              f"{summary['branch_coverage']}%  functions {summary['function_coverage']}%")
        if not gaps:
            print(f"All files meet the {args.threshold}% threshold.")
        for gap in gaps:
            print(f"\n  {gap.get('file')}  [{gap.get('priority', '?')}]")
            for key in ("line_coverage", "branch_coverage", "function_coverage"):
                if key in gap:
                    print(f"    {key.replace('_', ' ')}: {gap[key]}%")
            lines = gap.get("uncovered_lines") or []
            if lines:
                shown = ", ".join(str(n) for n in lines[:15])
                print(f"    uncovered lines: {shown}{' ...' if len(lines) > 15 else ''}")
        for rec in result["recommendations"][:5]:
            print(f"  - [{rec.get('priority', '')}] {rec.get('message', rec.get('recommendation', rec))}")
    return 1 if gaps else 0


def coverage_markdown(result: Dict[str, Any]) -> str:
    """Paste-ready markdown: verdict, summary, a gap table and the recommendations."""
    gaps, threshold = result["gaps"], result["threshold"]
    fmt = OutputFormatter(environment="desktop", verbose=True)
    verdict = (f"PASS: every file meets the {threshold:g}% threshold" if not gaps
               else f"FIX {len(gaps)} file(s) below the {threshold:g}% threshold")
    lines = [f"**{verdict}** ({result['format']} report)", "",
             fmt.format_coverage_summary(result["summary"], detailed=True, threshold=threshold)]
    if gaps:
        lines += ["## Files below threshold", "",
                  "| File | Priority | Lines % | Branches % | Uncovered lines |",
                  "|------|----------|---------|------------|-----------------|"]
        for gap in gaps:
            uncovered = gap.get("uncovered_lines") or []
            shown = ", ".join(str(n) for n in uncovered[:15]) + (" ..." if len(uncovered) > 15 else "")
            lines.append(f"| `{gap.get('file')}` | {gap.get('priority', '?')} | {gap.get('line_coverage', '-')} "
                         f"| {gap.get('branch_coverage', '-')} | {shown or '-'} |")
        lines.append("")
    lines.append(fmt.format_recommendations(result["recommendations"], max_items=3))
    return "\n".join(lines)


def load_json(path: str) -> Dict[str, Any]:
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        fail(f"{path} is not valid JSON (line {exc.lineno}): {exc.msg}")
    if not isinstance(data, dict):
        fail(f"{path} must contain a JSON object")
    return data


def cmd_generate(args: argparse.Namespace) -> int:
    data = load_json(args.input)
    framework = (args.framework or data.get("framework") or "").lower()
    try:
        fw = TestFramework(framework)
    except ValueError:
        fail(f"unknown framework '{framework}'; use one of {', '.join(f.value for f in TestFramework)}")
    requirements = data.get("requirements")
    if not isinstance(requirements, dict):
        fail(f"{args.input}: expected a 'requirements' object (user_stories, acceptance_criteria, api_specs)")
    language = data.get("language") or ("python" if fw == TestFramework.PYTEST else
                                        "java" if fw == TestFramework.JUNIT else "typescript")
    generator = TestGenerator(framework=fw, language=language)
    cases = generator.generate_from_requirements(requirements)
    if not cases:
        fail(f"{args.input}: no test cases could be derived from the requirements")
    code = generator.generate_test_file(args.module, cases)
    if args.output:
        Path(args.output).write_text(code, encoding="utf-8")
        print(f"wrote {len(cases)} test stubs to {args.output}", file=sys.stderr)
    elif args.format == "json":
        print(json.dumps({"framework": fw.value, "test_cases": cases, "code": code}, indent=2, default=str))
    else:
        print(code)
    return 0


ASSERT_RE = re.compile(r"\bassert[A-Z]\w*\s*\(|\bexpect\s*\(|^\s*assert\b|\.should\.|\bself\.assert\w+\(|\bpytest\.raises\b|\bassertThat\(|\bt\.(?:Error|Fatal)f?\(")
SLEEP_RE = re.compile(r"\btime\.sleep\(|\bThread\.sleep\(|\bsetTimeout\(|(?<![\w.])sleep\(")
BRANCH_RE = re.compile(r"^\s*(?:if\b|for\b|while\b)|\}\s*else\b")
VAGUE_RE = re.compile(r"^(?:test\s*\d*|it|works?|basic|simple|foo|bar|stuff|temp|new test)$", re.I)


def analyze_tests(code: str):
    """Per-test findings from the test source: (tests, findings). Every finding quotes the line and gives a fix."""
    _, tests = extract_tests(code)
    lines = code.splitlines()
    starts = [ln for _, ln in tests] + [len(lines) + 1]
    records, findings, seen = [], [], {}
    for (name, ln), end in zip(tests, starts[1:]):
        body = lines[ln - 1:end - 1]
        asserts = sum(1 for l in body if ASSERT_RE.search(l))
        records.append({"name": name, "line": ln, "assertions": asserts})
        quote = lines[ln - 1].strip()

        def add(rule, detail, fix, line=ln, text=quote):
            findings.append({"rule": rule, "line": line, "quote": text, "detail": detail, "fix": fix})
        if asserts == 0:
            add("no-assertion", f"'{name}' runs code but checks nothing, so it cannot fail",
                "add an assertion on the return value or side effect; for an error path use toThrow() / pytest.raises")
        elif asserts > 5:
            add("assertion-roulette", f"'{name}' has {asserts} assertions (limit 5, heuristic)",
                "split it into one test per behaviour, each named for what it checks")
        for off, l in enumerate(body):
            if SLEEP_RE.search(l):
                add("sleep-in-test", "fixed delay makes the test slow and flaky",
                    "wait on the condition (fake timers, await the promise, poll with a timeout)", ln + off, l.strip())
            if BRANCH_RE.match(l):
                add("conditional-logic", "branching inside a test hides which path was checked",
                    "split into separate tests, or use a parameterised/table test", ln + off, l.strip())
        if VAGUE_RE.match(name.strip()) or len(name.split()) < 2:
            add("vague-name", f"name '{name}' does not say behaviour or expected outcome",
                "rename as '<unit> <does what> when <condition>', e.g. 'applyDiscount rejects an expired coupon'")
        if name in seen:
            add("duplicate-name", f"'{name}' repeats line {seen[name]}", "give each test a distinct behaviour name")
        seen.setdefault(name, ln)
    return records, findings


def cmd_quality(args: argparse.Namespace) -> int:
    code = read_text(args.test_file)
    tests, findings = analyze_tests(code)
    if not tests:
        fail(f"{args.test_file}: no tests found (looked for it()/test(), def test_*, @Test methods)")
    total = sum(t["assertions"] for t in tests)
    summary = {"tests": len(tests), "assertions": total,
               "avg_assertions_per_test": round(total / len(tests), 2),
               "tests_without_assertions": sum(1 for t in tests if t["assertions"] == 0)}
    verdict = "PASS" if not findings else f"FIX {len(findings)} issue(s)"
    if args.format == "json":
        print(json.dumps({"verdict": verdict, "file": args.test_file, "summary": summary,
                          "tests": tests, "findings": findings}, indent=2))
    else:
        print(f"Read {len(tests)} test(s), {total} assertion(s) from {args.test_file}")
        for f in findings:
            print(f"  line {f['line']} [{f['rule']}] {f['quote']}\n    {f['detail']}\n    fix: {f['fix']}")
        print(verdict)
    return 1 if findings else 0


CODE_RE = re.compile(r"\b(def|class|function|return|func|fn|public|private|const|let|var|import|export)\b|=>|\bif\b|\bfor\b")


def require_code(path: str, text: str, what: str) -> None:
    """Reject input that holds no code at all (a phase verdict on it would be invented)."""
    stripped = text.strip()
    if stripped in ("{}", "[]") or not CODE_RE.search(text):
        fail(f"{path}: no {what} code found (expected source with def/function/class/return ...)")


PHASE_FILES = {"red": ("test",), "green": ("impl", "status"), "refactor": ("before", "after", "status")}


def cmd_phase(args: argparse.Namespace) -> int:
    missing = [f"--{name}" for name in PHASE_FILES[args.step] if not getattr(args, name)]
    if missing:
        fail(f"phase {args.step} needs {', '.join(missing)}")
    status = {"status": args.status} if args.status else None
    workflow = TDDWorkflow()
    if args.step == "green":
        impl_text = read_text(args.impl)
        require_code(args.impl, impl_text, "implementation")
        if args.test:
            test_text = read_text(args.test)
            if not ASSERT_RE.search(test_text):
                fail(f"{args.test}: no assertions found in the test file")
    elif args.step == "refactor":
        for label, path in (("before", args.before), ("after", args.after)):
            require_code(path, read_text(path), f"{label}-refactor")
    if args.step == "red":
        result = workflow.validate_red_phase(read_text(args.test), status)
    elif args.step == "green":
        result = workflow.validate_green_phase(read_text(args.impl), status)
    else:
        result = workflow.validate_refactor_phase(read_text(args.before), read_text(args.after), status)
    result = {"step": args.step.upper(), **result}
    if args.format == "json":
        print(json.dumps(result, indent=2, default=str))
    else:
        if result.get("phase_complete"):
            after = "cycle complete" if result.get("cycle_complete") else f"next: {result.get('next_phase')}"
            print(f"PASS: {result['step']} step complete ({after})")
        else:
            failed = sum(1 for v in result["validations"] if v["valid"] is False)
            print(f"FIX {failed} issue(s): {result['step']} step not complete")
        for v in result["validations"]:
            mark = {True: "ok", False: "FAIL", None: "--"}[v["valid"]]
            print(f"  [{mark}] {v['message']}")
        if result.get("instruction") or result.get("message"):
            print(f"Next: {result.get('instruction') or result.get('message')}")
        for tip in result.get("refactoring_suggestions", [])[:3]:
            print(f"  - {tip}")
    return 0 if result.get("phase_complete") else 1


BOUNDARY_TYPES = ("int", "string", "array", "date", "email", "url")
EDGE_SCENARIOS = ("auth", "payment", "form", "api", "file_upload")


def cmd_fixtures(args: argparse.Namespace) -> int:
    spec = load_json(args.spec)
    schema, boundaries = spec.get("schema"), spec.get("boundaries")
    scenarios = spec.get("edge_cases") or []
    if not (schema or boundaries or scenarios):
        fail(f"{args.spec}: give at least one of 'schema', 'boundaries' or 'edge_cases'")
    seed = args.seed if args.seed is not None else spec.get("seed", 0)
    count = args.count if args.count is not None else spec.get("count", 3)
    if not isinstance(count, int) or count < 1:
        fail(f"count must be a whole number of at least 1 (got {count!r})")
    gen = FixtureGenerator(seed=seed)
    data: Dict[str, Any] = {}
    if boundaries:
        if not isinstance(boundaries, dict):
            fail(f"{args.spec}: 'boundaries' must map field names to {{\"type\": ..., constraints}}")
        data["boundaries"] = {}
        for field, rule in boundaries.items():
            kind = (rule or {}).get("type") if isinstance(rule, dict) else None
            if kind not in BOUNDARY_TYPES:
                fail(f"{args.spec}: boundary '{field}' has type {kind!r}; use one of {', '.join(BOUNDARY_TYPES)}")
            data["boundaries"][field] = gen.generate_boundary_values(kind, rule)
    if scenarios:
        if isinstance(scenarios, str):
            scenarios = [scenarios]
        data["edge_cases"] = {}
        for scenario in scenarios:
            if scenario not in EDGE_SCENARIOS:
                fail(f"{args.spec}: edge-case scenario {scenario!r}; use one of {', '.join(EDGE_SCENARIOS)}")
            context = {"fields": spec.get("form_fields", [])}
            cases = gen.generate_edge_cases(scenario, context)
            if not cases:
                fail(f"{args.spec}: scenario 'form' needs a 'form_fields' list of {{\"name\", \"type\"}}")
            data["edge_cases"][scenario] = cases
    if schema:
        if not isinstance(schema, dict) or not all(isinstance(v, dict) for v in schema.values()):
            fail(f"{args.spec}: 'schema' must map field names to {{\"type\": ...}}")
        data["records"] = gen.generate_mock_data(schema, count=count)
    name = re.sub(r"\W+", "_", str(spec.get("name") or Path(args.spec).stem)).strip("_") or "fixture"
    if args.format == "json":
        output = json.dumps({"name": name, "seed": seed, "count": count if schema else 0, **data},
                            indent=2, default=str)
    else:
        output = gen.generate_fixture_file(name, data, format=args.fixture_format)
    if args.output:
        Path(args.output).write_text(output + "\n", encoding="utf-8")
        print(f"wrote {name} fixtures (seed {seed}) to {args.output}", file=sys.stderr)
    else:
        print(output)
    return 0


CONVERT_TARGETS = ("jest", "vitest", "mocha", "pytest", "unittest", "junit", "testng")


def _words(identifier: str) -> str:
    """test_rejects_bad_email / testRejectsBadEmail -> 'rejects bad email'."""
    name = re.sub(r"^test_?", "", identifier)
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", name).replace("_", " ")
    return " ".join(name.split()).lower() or identifier


def extract_tests(code: str):
    """(suite name or None, [(test name, line number)]) from Python, JS/TS or Java test code."""
    tests = []
    for i, line in enumerate(code.splitlines(), 1):
        js = re.search(r"\b(?:it|test)\(\s*(['\"`])(.+?)\1", line)
        py = re.match(r"\s*(?:async\s+)?def\s+(test_?\w*)\s*\(", line)
        java = re.search(r"\bvoid\s+(\w+)\s*\(", line)
        if js:
            tests.append((js.group(2), i))
        elif py:
            tests.append((_words(py.group(1)), i))
        elif java and "@Test" in "\n".join(code.splitlines()[max(0, i - 4):i]):
            tests.append((_words(java.group(1)), i))
    suite = re.search(r"\bdescribe\(\s*(['\"`])(.+?)\1", code) or re.search(r"\bclass\s+(?:Test)?(\w+?)(?:Test)?\b", code)
    return (suite.group(suite.lastindex) if suite else None), tests


def cmd_convert(args: argparse.Namespace) -> int:
    code = read_text(args.test_file)
    suite, tests = extract_tests(code)
    if not tests:
        fail(f"{args.test_file}: no tests found (looked for it()/test(), def test_*, @Test methods)")
    target = Framework(args.to)
    language = (Language.PYTHON if target in (Framework.PYTEST, Framework.UNITTEST) else
                Language.JAVA if target in (Framework.JUNIT, Framework.TESTNG) else Language.TYPESCRIPT)
    adapter = FrameworkAdapter(target, language)
    detected = adapter.detect_framework(code) or FormatDetector().detect_test_framework(code)
    source = getattr(detected, "value", detected) or "unknown"
    suite = suite or Path(args.test_file).stem
    blocks = []
    for name, line in tests:
        where = f"{Path(args.test_file).name}:{line}"
        if language == Language.TYPESCRIPT:
            safe = name.replace("\\", "\\\\").replace("'", "\\'")
            body = f"throw new Error('not ported yet: see {where}');"
        else:
            safe = " ".join(re.sub(r"[^0-9A-Za-z]+", " ", name).split()) or "unnamed"
            body = {Framework.PYTEST: f'pytest.fail("not ported yet: see {where}")',
                    Framework.UNITTEST: f'self.fail("not ported yet: see {where}")'}.get(
                        target, f'fail("not ported yet: see {where}");')
        blocks.append(adapter.generate_test_function(safe, body, f"ported from {where}"))
    output = adapter.generate_imports() + "\n\n" + adapter.generate_test_suite_wrapper(suite, "\n\n".join(blocks)) + "\n"
    if args.format == "json":
        print(json.dumps({"source_framework": source, "target_framework": target.value, "suite": suite,
                          "tests": [{"name": n, "line": ln} for n, ln in tests], "code": output}, indent=2))
    elif args.output:
        Path(args.output).write_text(output, encoding="utf-8")
        print(f"converted {len(tests)} test(s) from {source} to {target.value}: {args.output}", file=sys.stderr)
    else:
        print(output, end="")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="TDD helpers: coverage gaps, test stubs, test quality, phase checks, fixtures, conversion.")
    sub = parser.add_subparsers(dest="command", required=True)
    cov = sub.add_parser("coverage", help="find files below a coverage threshold")
    cov.add_argument("report", help="LCOV, Istanbul JSON or Cobertura XML file")
    cov.add_argument("--threshold", type=float, default=80.0, help="minimum percent per file (default 80)")
    gen = sub.add_parser("generate", help="test stubs from a requirements JSON")
    gen.add_argument("input", help="JSON with framework, language and requirements (see assets/)")
    gen.add_argument("--framework", help="override the framework in the input")
    gen.add_argument("--module", default="module_under_test", help="module name for imports")
    gen.add_argument("--output", "-o", help="write the test file here instead of stdout")
    qual = sub.add_parser("quality", help="score an existing test file")
    qual.add_argument("test_file", help="test source file")
    ph = sub.add_parser("phase", help="check one red-green-refactor step")
    ph.add_argument("step", choices=["red", "green", "refactor"], help="the step you just finished")
    ph.add_argument("--test", help="red: the new test file")
    ph.add_argument("--impl", help="green: the implementation file")
    ph.add_argument("--before", help="refactor: the implementation before refactoring")
    ph.add_argument("--after", help="refactor: the implementation after refactoring")
    ph.add_argument("--status", choices=["failed", "passed"],
                    help="result of running the test(s): red expects failed; green and refactor need passed")
    fix = sub.add_parser("fixtures", help="boundary values, edge cases and mock records from a spec JSON")
    fix.add_argument("spec", help="JSON with name, seed, count, schema, boundaries, edge_cases (see assets/)")
    fix.add_argument("--count", type=int, help="mock records to generate (overrides the spec; default 3)")
    fix.add_argument("--seed", type=int, help="random seed (overrides the spec; default 0)")
    fix.add_argument("--fixture-format", choices=["json", "python", "yaml"], default="json",
                     help="text-mode fixture file format (default json)")
    fix.add_argument("--output", "-o", help="write the fixture file here instead of stdout")
    conv = sub.add_parser("convert", help="rewrite a test file's structure into another framework")
    conv.add_argument("test_file", help="Python, JS/TS or Java test file")
    conv.add_argument("--to", required=True, choices=CONVERT_TARGETS, help="target framework")
    conv.add_argument("--output", "-o", help="write the converted file here instead of stdout")
    for p in (gen, qual, ph, fix, conv):
        p.add_argument("--format", choices=["text", "json"], default="text", help="output format")
    cov.add_argument("--format", choices=["text", "json", "markdown"], default="text",
                     help="output format (markdown: paste-ready report)")
    args = parser.parse_args()
    handler = {"coverage": cmd_coverage, "generate": cmd_generate, "quality": cmd_quality,
               "phase": cmd_phase, "fixtures": cmd_fixtures, "convert": cmd_convert}[args.command]
    sys.exit(handler(args))


if __name__ == "__main__":
    main()
