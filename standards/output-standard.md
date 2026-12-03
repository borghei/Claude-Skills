# Output Standard

What every skill script and every agent answer in this library must deliver. A skill earns its place
only if its output is clearly better than asking the model with no skill at all: specific to the
user's input, checkable, and ready to use. `scripts/skill_contract_check.py` enforces the parts a
machine can check; reviewers check the rest.

## The contract

1. **A verdict and a matching exit code.**
   `0` clean or done, `1` findings the user must act on, `2` unusable input (missing, unreadable,
   empty, wrong shape). Never a traceback. Generators (scaffolders, renderers) exit `0` on success and
   `2` on bad input. Text output starts or ends with one verdict line (`PASS`, `FIX 3 issues`,
   `BLOCKED: <reason>`).

2. **The user's input, never canned data.**
   Every command-line tool reads input: a file, stdin, or arguments that change the result.
   Different input gives different output. A demo is allowed only behind an explicit `--demo` flag
   and is labelled `DEMO DATA` in the output. No "edit the script to add your data" placeholders,
   no hardcoded example numbers presented as the user's.

3. **Say what was read.**
   Report what the tool parsed (rows, pages, words, pairs) and what it could not parse. Missing data
   is reported as missing, never scored as zero or filled with a default.

4. **Grounded findings.**
   Each finding quotes the offending value or line from the input, names the rule, and gives the
   threshold. An external benchmark carries its source and year ("Gmail bulk-sender rules, 2024");
   an internal heuristic says so.

5. **A fix for every finding.**
   Rewritten copy, a corrected value, the exact setting to change, or the command to run. Generic
   advice ("maintain a consistent voice", "double down on what works") is not a fix.

6. **At most three next actions, ranked by impact.**

7. **A paste-ready artifact when the job produces one.**
   The draft email, the meta tags, the calendar rows, the PRD table: in markdown in text mode, and the
   same content under `--format json`.

8. **Scores must discriminate.**
   Show a score only if a known-good sample scores clearly higher than a known-bad one and nonsense
   input does not pass. Otherwise drop the score and report findings. Never round a weak signal up
   into a letter grade.

9. **Samples and a contract.**
   A skill with scripts ships samples in `assets/`: a sound input (exit `0`), a flawed one (exit `1`)
   and a malformed one (exit `2`) for each tool where those outcomes exist, plus `assets/contract.json`
   declaring the runs (format below). SKILL.md shows one real command and an excerpt of its real
   output.

10. **A consistent command line.**
    `--help` exits `0`. Input is positional or `--input`. `--format text|json` (text by default; a
    legacy `--json` may stay as an alias). Nothing is written outside the current directory except to
    `--output`, `--out-dir` or `--dir`; sample generators require one of those or print to stdout.
    Standard library only, no network unless the skill is explicitly a network adapter.

## Agents

Agents follow the same contract in their final answer: a verdict, findings grounded in the user's
files or a script run, a fix per finding, at most three next actions, and the artifact. Every number
traces to a script run or to data the user supplied; anything else is labelled an estimate. An agent
that lacks the input it needs says what is missing and stops instead of inventing it. See
`agents/CLAUDE.md` for the agent template.

## `assets/contract.json`

```json
{
  "schema": 1,
  "library": ["scripts/helpers.py"],
  "runs": [
    {"tool": "scripts/cta_analyzer.py", "args": ["assets/sample_landing_page.html"], "exit": 0},
    {"tool": "scripts/cta_analyzer.py", "args": ["assets/flawed_landing_page.html"], "exit": 1},
    {"tool": "scripts/cta_analyzer.py", "args": ["assets/malformed_landing_page.html"], "exit": 2},
    {"tool": "scripts/cta_analyzer.py", "args": ["assets/flawed_landing_page.html", "--format", "json"],
     "exit": 1, "json": true}
  ]
}
```

- `tool` and `args` are relative to the skill folder; runs happen in a throwaway copy of it, so tools
  may write files.
- `exit` is the expected exit code. `json: true` means stdout must parse as JSON.
- Optional `stdin` (a path to a file fed on standard input) and `timeout` (seconds, default 60).
- `library` lists modules that are imported by other scripts and are not commands themselves.
- Every other script in `scripts/` that runs as a command must appear in at least one run.

The checker also fails a run that prints a traceback, a sound/flawed pair whose outputs are identical
(the tool is not reading its input), and any command-line script that reads no input at all.
