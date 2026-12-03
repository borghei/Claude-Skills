# Tool Reference

Per-tool usage for the code-reviewer scripts. All run with `python3`, standard library only, no network.
Every tool takes `--format text|json` (`--json` is an alias) and exits 0 clean, 1 findings, 2 unusable input.
Samples that exercise each tool live in `assets/` and are listed in `assets/contract.json`.

## pr_analyzer.py

Scans the **added lines** of a unified diff. Input is a diff file, `-` for stdin, or a git repository
(it then diffs `--base...--head`, default `main...HEAD`).

```bash
python3 scripts/pr_analyzer.py assets/flawed_change.diff
git diff main...HEAD | python3 scripts/pr_analyzer.py -
python3 scripts/pr_analyzer.py . --base main --head HEAD --format json
```

Rules are scoped by file extension (a rule never fires on a file type it does not apply to):

| Rule | Severity | Applies to |
|---|---|---|
| `hardcoded_secret` (value masked in output; placeholders such as `<...>`, `${...}`, `changeme` ignored) | critical | everything except `.md .rst .txt .lock` |
| `sql_concatenation` (SQL statement on a line that also concatenates or interpolates) | critical | code files only (py, js, ts, go, java, kt, swift, rb, php, cs, rs, scala) |
| `debugger` | high | js, jsx, ts, tsx, mjs, cjs |
| `python_breakpoint` (`breakpoint()`, `pdb.set_trace()`, `import pdb`) | high | py |
| `console_log`, `disable_eslint` | medium | js/ts family |
| `any_type` (`: any`, `as any`, `<any>`) | medium | ts, tsx |
| `todo_fixme` | low | everything except docs and lock files |

Each finding carries `file`, `line` (new-file line number), `quote`, `message` and `fix`. The JSON has
`risks.{critical,high,medium,low}[]`, `files[]` (category, additions, deletions), `review_order`,
`next_actions` (at most three), `commit_issues` (repository input only: conventional-commit format and
72-character subject, advisory, not counted in the exit code) and `summary.complexity_score`.

`complexity_score` (1-10) is a review-effort heuristic from file count, changed lines and critical/high
findings; it estimates how long the review will take, not how buggy the change is. Exit 2 when the input
is empty, is not a unified diff, or is a directory that is not a git repository.

## code_quality_checker.py

```bash
python3 scripts/code_quality_checker.py ./src
python3 scripts/code_quality_checker.py ./src --language typescript --format json
```

Python is parsed with `ast`; TypeScript, JavaScript, Go, Swift and Kotlin use regex and brace matching on
source with comments and strings blanked out.

| Finding | Rule | Source of threshold |
|---|---|---|
| `high_complexity` | cyclomatic complexity over 10 (high above 20) | McCabe, 1976 |
| `long_function` | over 50 lines | internal heuristic |
| `too_many_parameters` | over 5 (self/cls excluded) | internal heuristic |
| `deep_nesting` (Python) | control flow nested over 4 deep | internal heuristic |
| `god_class` | over 20 methods | internal heuristic |
| `bare_except`, `swallowed_exception`, `unused_import` (Python) | ast | n/a |
| `magic_number` | literal of 3+ digits outside constant definitions, test files and common HTTP/size values | internal heuristic |
| `commented_code` | comment that is a statement, not prose | internal heuristic |
| `solid_ocp` / `solid_isp` / `solid_dip` | more than 2 type checks / 3+ "not implemented" stubs / over 15 imports | internal heuristic, judgement calls |

There is no numeric quality score or letter grade: a smell tally cannot rank two different codebases.
Exit 2 for a missing path, an empty or unsupported file, a Python syntax error, text with no recognisable
code, or a directory with nothing parseable. Directories skip `node_modules`, `.git`, `venv`, `dist`,
`build` and similar.

## review_report_generator.py

```bash
python3 scripts/review_report_generator.py --pr-analysis pr.json --quality-analysis quality.json
python3 scripts/review_report_generator.py path/to/repo --base main --format markdown --output review.md
```

Takes the `--format json` output of the two tools, or a path (it runs whichever analysis is missing).
Verdict by counts: any critical gives `block`; any high gives `request_changes`; any medium or low gives
`approve_with_suggestions`; otherwise `approve` (exit 0). An analysis that failed or was empty is listed
under `analyses_not_run` and the report says `PARTIAL`. If neither analysis ran, exit 2.

## review_scope.py

```bash
python3 scripts/review_scope.py --repo . --base main
python3 scripts/review_scope.py --diff change.diff --spec docs/specs/export.md --format json
```

Pins the base (or reads a diff file when git is not available), lists commits and files, finds issue
references, spec candidates and repo standards files, and prints the two reviewer briefs. Exit 2 for a bad
ref, a non-repository, or an empty or non-diff file.

## Troubleshooting

| Problem | Cause | Fix |
|---|---|---|
| `neither a diff file nor a git repository` | the path is a directory without git | pass a `.diff` file or run inside the repository |
| `no changed files found` | empty diff, or text that is not a unified diff | produce it with `git diff base...head` |
| `cannot diff main...HEAD` | the base ref does not exist locally | pass `--base <existing ref>` |
| Secret flagged in a fixture | pattern matches `name = "literal"` | replace with an obvious placeholder (`<token>`) or move to an environment variable |
| Python file skipped | syntax error (reported under `read.skipped`) | fix the syntax first; the file cannot be analysed |
