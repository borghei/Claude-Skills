# Case Study Writer

Build a customer case-study scaffold from interview notes and a metrics file, then check a draft so
every number traces to evidence. Two command-line tools, Python standard library only. The full guide is
[SKILL.md](SKILL.md).

**What it does not do:** it does not write the story, fetch data or verify that your metrics are true.
Nothing is invented: a missing baseline, period, source, quote or approval is reported as missing.

## Quick start

From this folder, on the bundled samples:

```bash
python3 scripts/case_study_scaffold.py assets/sample_notes.md --metrics assets/sample_metrics.json
python3 scripts/case_study_scaffold.py assets/flawed_notes.md --metrics assets/flawed_metrics.json
python3 scripts/proof_checker.py assets/sample_draft.md --metrics assets/sample_metrics.json --notes assets/sample_notes.md
python3 scripts/proof_checker.py assets/flawed_draft.md --metrics assets/sample_metrics.json --format json
```

Swap in your own files in the same shape ([references/input-formats.md](references/input-formats.md)).

## What you get

| Tool | You hand it | You get |
|---|---|---|
| `case_study_scaffold.py` | Interview notes (markdown) and metrics (JSON: metric, before, after, unit, period, source) | Snapshot, challenge, approach, results table and quotes from your files; `MISSING` where they are silent; unbacked numbers tagged |
| `proof_checker.py` | A draft, the metrics file, optionally the notes | Numbers that trace to no metric, results without baseline or timeframe, quotes without name, role, company or approval, superlatives without evidence |

## Exit codes

`0` clean, `1` findings to act on, `2` unusable input (one line on stderr, never a traceback). Both tools
take `--format json` and `--help`. `assets/contract.json` lists the runs CI checks.

Rules marked "internal heuristic" are working rules of this skill, not law. See
[references/proof-rules.md](references/proof-rules.md) and check current FTC endorsement and
substantiation guidance before publishing.
