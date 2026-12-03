---
name: performance-profiler
description: >
  Finds slow endpoints, N+1 queries, memory leaks, disk-fill trends and benchmark regressions from
  request logs, resource samples and benchmark JSON, plus Node/Python/Go profiling, bundle and k6
  load-testing guides. Use when diagnosing slow endpoints, memory growth, a benchmark regression
  or a pre-release latency check.
license: MIT + Commons Clause
metadata:
  version: 1.2.0
  author: borghei
  category: engineering
  domain: performance-engineering
  tier: POWERFUL
  updated: 2026-11-08
  frameworks: clinic, py-spy, pprof, k6, webpack-bundle-analyzer
  tags:
    - performance
    - profiling
    - flamegraphs
    - memory-leaks
    - load-testing
---
# Performance Profiler

Systematic performance profiling for Node.js, Python, and Go applications. Identifies CPU bottlenecks with flamegraphs, detects memory leaks with heap snapshots, analyzes bundle sizes, optimizes database queries, detects N+1 patterns, and runs load tests with k6 and Artillery. Enforces a measure-first methodology: establish baseline, identify bottleneck, fix, and verify improvement.

**Golden Rule — Measure First:** Profile → Confirm bottleneck → Fix → Measure again → Verify improvement. Every optimization needs baseline metrics, profiler evidence, the fix, post-fix metrics, and a delta. Full rule in `references/cpu-and-memory-profiling.md`.

## Core Capabilities

- **CPU profiling** — Clinic.js/V8 flamegraphs (Node), py-spy/cProfile/scalene (Python), pprof (Go), Chrome DevTools (browser).
- **Memory profiling** — heap snapshots and before/after comparison, GC pressure analysis, leak detection, retained object graphs.
- **Database optimization** — EXPLAIN ANALYZE plan reading, N+1 detection and batching, slow query logs, missing-index identification, connection pool sizing.
- **Bundle analysis** — webpack/Next.js analyzers, tree-shaking, dynamic imports, heavy dependency identification.
- **Load testing** — k6 ramp-up scripts, SLA threshold enforcement in CI, P50/P95/P99 latency tracking, concurrent user simulation.

## When to Use

- App is slow and you do not know where the bottleneck is.
- P99 latency exceeds SLA before a release.
- Memory usage grows over time (suspected leak).
- Bundle size increased after adding dependencies.
- Preparing for a traffic spike (load test before launch).
- Database queries taking >100ms, or verifying no regressions after a dependency upgrade.

## Clarify First

Before profiling, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Runtime & symptom:** Node / Python / Go and CPU / memory / bundle / query / load-spike (selects the profiler and toolchain).
- **Baseline + SLA target:** current numbers and the P95/P99 (or size) threshold to beat (measure-first needs both to verify a delta).
- **Environment:** local / staging / prod determines the safe profiling method and whether load testing is allowed.

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Tools Overview

All three read a file (or `-` for stdin), report what they parsed and skipped, and put a verdict line last.
Every finding quotes the input, names the rule and threshold (defaults are heuristics, tunable by flag),
and gives a fix; at most three ranked next actions follow.

| Tool | Input (JSON) | Key flags |
|------|--------------|-----------|
| `scripts/benchmark_reporter.py` | `{"baseline": [...], "current": [...]}`; entries need `name` and `mean_ms`; optional `p95_ms`, `ops_per_sec`, `memory_mb` | `--regression-threshold 5`, `--improvement-threshold 5` |
| `scripts/bottleneck_detector.py` | Array or JSONL of requests: `endpoint`, `duration_ms`, optional `queries` (`template`, `duration_ms`) and `spans` (`name`, `type`, `duration_ms`) | `--latency-threshold 200`, `--query-threshold 10`, `--span-threshold 100`, `--cv-threshold 1.5` |
| `scripts/resource_analyzer.py` | Array or JSONL of snapshots (at least 3): `timestamp` plus `cpu`, `memory`, `disk` (number or `{"percent": n}`) | `--cpu-threshold 80`, `--memory-threshold 85`, `--disk-threshold 90` |

Common flags: `--format text|json` (`--json` is an alias), `--input FILE`. `scripts/perf_common.py` is a shared helper, not a command.

```bash
# from engineering/performance-profiler/
python3 scripts/benchmark_reporter.py assets/flawed_benchmarks.json      # exit 1: parse_invoice +50%
python3 scripts/bottleneck_detector.py assets/flawed_request_log.json    # exit 1: slow GET /orders, N+1
python3 scripts/resource_analyzer.py assets/flawed_resources.json        # exit 1: memory leak
python3 scripts/bottleneck_detector.py assets/sound_request_log.json     # exit 0: PASS
```

Real output of the second command (trimmed):

```text
Read 30 entries: 30 usable across 2 endpoints

[CRITICAL] slow_endpoint: GET /orders
  Found: GET /orders: p95 978ms, p99 984ms, max 985ms over 10 requests
  Rule:  p95 > 200ms (--latency-threshold, heuristic default)
  Fix:   Optimize span http:payments-api: it averages 420ms per request (46% of the endpoint's total time). Re-run after the change.

[WARNING] n_plus_one: GET /orders
...

FIX 3 issues
```

## Exit Codes

| Code | Meaning |
|------|---------|
| 0 | No findings (`PASS`) |
| 1 | Findings or a regression (`FIX n issues`); benchmark regressions always exit 1, so CI can gate on it directly |
| 2 | Unusable input: missing, empty, not JSON, wrong shape, or no usable entries (`BLOCKED: <reason>`) |

Entries missing a required field are skipped and counted in the "Read" line, never scored as zero.

## Reference Documentation

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/cpu-and-memory-profiling.md](references/cpu-and-memory-profiling.md)** — the full Measure-First rule, Node.js CPU profiling (Clinic.js flamegraphs, V8 CPU profiles), and memory leak detection (Node heap snapshots, Python memray/tracemalloc). Read when chasing CPU or memory issues.
- **[references/database-and-bundle.md](references/database-and-bundle.md)** — EXPLAIN ANALYZE workflow, N+1 detection patterns and middleware script, Next.js bundle analyzer setup, quick size checks, and the common-bundle-wins table. Read when optimizing queries or bundle size.
- **[references/load-testing-and-methodology.md](references/load-testing-and-methodology.md)** — full k6 load-test script, the before/after measurement template, quick-win optimization checklist, common pitfalls, best practices, troubleshooting table, and success criteria. Read when load testing or documenting a win.

## Anti-Patterns

**Mistake:** Optimizing before measuring.
**Why it matters:** Intuition picks the wrong hotspot most of the time, and the change adds risk without moving the number users feel.
**Instead:** Profile or trace first, fix the top finding, and re-measure against the same baseline.

**Mistake:** Comparing benchmarks run on different machines or loads.
**Why it matters:** Noise from hardware and contention looks like regressions or wins.
**Instead:** Run baseline and current on the same environment, with enough iterations, and gate CI on the benchmark exit code only on stable runners.

**Mistake:** Treating averages as the user experience.
**Why it matters:** A good mean hides a slow tail, and the tail is what times out.
**Instead:** Track p95 and p99 per endpoint, and look at variance as well as the median.

## Files

| File | Purpose |
|------|---------|
| `scripts/benchmark_reporter.py`, `scripts/bottleneck_detector.py`, `scripts/resource_analyzer.py` | Stdlib CLIs |
| `scripts/perf_common.py` | Shared input parsing helpers |
| `assets/sound_*.json` | Clean inputs for each tool (exit 0) |
| `assets/flawed_*.json` | Regression, N+1 plus slow span, memory leak (exit 1) |
| `assets/malformed_*.json` | Unusable inputs (exit 2) |
| `assets/contract.json` | Contract runs checked by `scripts/skill_contract_check.py` |

## Scope & Limitations

**This skill covers:**
- CPU and memory profiling for Node.js, Python, and Go applications using flamegraphs and heap snapshots
- Database query optimization including EXPLAIN ANALYZE interpretation, N+1 detection, and index recommendations
- Frontend bundle analysis and size reduction strategies for webpack and Next.js projects
- Load testing methodology with k6 including ramp-up patterns, threshold enforcement, and CI integration

**This skill does NOT cover:**
- Application Performance Monitoring (APM) platform setup and configuration (Datadog, New Relic, Grafana) — see `engineering/observability-designer`
- Infrastructure-level performance tuning (kernel parameters, network stack, container resource limits) — see `engineering/senior-devops`
- Security-focused performance concerns such as DDoS mitigation or rate limiting — see `engineering/senior-security`
- Mobile application profiling (iOS Instruments, Android Profiler) — see `engineering/senior-mobile`
