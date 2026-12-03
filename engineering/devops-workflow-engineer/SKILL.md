---
name: devops-workflow-engineer
description: >
  Generate GitHub Actions workflows, audit existing workflow files, and plan blue-green, canary or
  rolling rollouts. Use when you must write a CI/CD workflow, check a .github/workflows file for
  missing timeouts, caching, permissions or hard-coded secrets, or produce a multi-environment
  deployment plan with health checks and rollback steps.
license: MIT + Commons Clause
metadata:
  version: 1.2.0
  author: borghei
  category: engineering
  domain: devops
  updated: 2026-11-08
  tags: [github-actions, ci-cd, deployment, workflows]
  python-tools: workflow_generator.py, pipeline_analyzer.py, deployment_planner.py
  tech-stack: python, github-actions, yaml, ci-cd
---
# DevOps Workflow Engineer

Generate GitHub Actions workflow YAML, analyze existing pipelines for optimization opportunities, and create deployment plans with strategy selection, health checks, and rollback procedures.

## Core Capabilities

- **CI pipeline design** — fail-fast job ordering (lint → unit → build → integration → security) with matrix testing and CI time/flake/cache targets.
- **CD & multi-environment** — dev/staging/prod promotion flows, build-once-deploy-everywhere, environment protection rules, and rollback at every stage.
- **Pipeline optimization** — detect missing caching, missing timeouts, serial chains, deprecated actions, leaked secrets, and oversized runners; apply path filtering and concurrency cancellation.
- **Deployment strategies** — choose blue-green, canary, or rolling via decision tree; canary traffic-split schedule with promotion gates.
- **GitHub Actions patterns** — reusable workflows, OIDC auth, secrets hierarchy, and runner cost estimation.

## When to Use

- Designing a new CI or CD workflow from scratch.
- Planning a multi-environment (dev/staging/prod) deployment.
- Optimizing an existing pipeline's cost or runtime.
- Implementing a blue-green, canary, or rolling deployment strategy.

## Clarify First

Before generating the workflow, settle the inputs below. When one is missing or vague and would change the result, ask about it; when it wouldn't, use a sensible default and say which one you used.

- **Workflow type:** CI, CD, release, or security-scan (sets `workflow_generator.py --type`).
- **Stack:** language and test framework (e.g. python/pytest) (drives the generated YAML steps via `--language`/`--test-framework`).
- **Deployment strategy & environments:** blue-green, canary, or rolling, and which of dev/staging/prod (drives the `deployment_planner.py` plan).

Ask about the two or three inputs that matter most for this request, not the whole list. If the user wants a result straight away, produce it and state your assumptions at the top.

## Workflow

1. **Decide what CI is for.** Many teams run the test suite locally before pushing and let CI only lint, build and deploy; others gate merges on CI tests. Ask, and generate with `--no-tests` for the first case.
2. **Generate** the workflow with `workflow_generator.py` (CI, CD, release, security-scan or docs-check) and adapt the install, lint and deploy commands to the repository.
3. **Harden** it: least-privilege `permissions:`, OIDC instead of long-lived cloud keys, `timeout-minutes` on every job, concurrency cancellation, and third-party actions pinned to a full commit SHA (tools such as Dependabot or pinact keep SHA pins current). The generator emits major-version tags (for example `actions/checkout@v7`) for readability; in production, pin each one to its full commit SHA with the tag as a comment.
4. **Analyze** the result and any existing workflows with `pipeline_analyzer.py`; fix every critical finding.
5. **Plan the rollout** with `deployment_planner.py` (blue-green, canary or rolling) and wire its health checks and rollback steps into the CD job.
6. **Verify** on a branch: the workflow runs green, a deliberately failing step fails the run, and a rollback has been rehearsed.

## Quick Start

```bash
python3 scripts/workflow_generator.py --type ci --language python --test-framework pytest
python3 scripts/workflow_generator.py --type ci --language node --no-tests --branches main
python3 scripts/pipeline_analyzer.py assets/sample_flawed_workflow.yml       # hard-coded key, v2 actions, no timeouts (exit 1)
python3 scripts/pipeline_analyzer.py assets/sample_generated_ci.yml          # info only (exit 0)
python3 scripts/deployment_planner.py --type webapp --environments dev,staging,prod --strategy canary
```

Real output of the flawed-workflow command (excerpt):

```
  [CRITICAL] Possible hardcoded secret
    Category: security
    Found (line 9): api_key: "fake****"
    Recommendation: Use GitHub Secrets (${{ secrets.SECRET_NAME }}) instead of hardcoded values.
  ...
  Next actions (highest impact first):
    1. Possible hardcoded secret: Use GitHub Secrets (${{ secrets.SECRET_NAME }}) instead of hardcoded values.
    2. No concurrency group: Add: concurrency: group: ${{ github.workflow }}-${{ github.ref }} ...
    3. No timeout on job 'build': Add 'timeout-minutes: 15' (or appropriate limit) to the 'build' job.

  FIX 8 issues (1 critical, 7 warning)
```

## Exit Codes

| Tool | 0 | 1 | 2 |
|------|---|---|---|
| `pipeline_analyzer.py` | no critical or warning finding (info only) | at least one critical or warning finding | path missing, not .yml/.yaml, unreadable, or not a workflow (no top-level `on:` and `jobs:`) |
| `deployment_planner.py` | plan written | not used | invalid or duplicate environment name, strategy that does not fit the project type |
| `workflow_generator.py` | workflow written | not used | unsupported language, test framework or deploy target, invalid `--branches` |

Every error is one line on stderr, never a traceback. Samples with their expected exit codes are declared in `assets/contract.json` (`python3 scripts/skill_contract_check.py --skill engineering/devops-workflow-engineer` from the repo root).

## Tools Overview

| Tool | What it does | Key flags |
|------|--------------|-----------|
| `workflow_generator.py` | GitHub Actions YAML for ci, cd, release, security-scan, docs-check in python, node, go or rust; CD targets kubernetes, docker-compose, aws-ecs, static | `--type`, `--language`, `--test-framework`, `--deploy-target`, `--branches`, `--no-tests`, `--format yaml\|json`, `--output` |
| `pipeline_analyzer.py` | Quotes the offending line for each finding: missing caching/timeouts/permissions, serial chains, outdated actions, possible hard-coded secrets (value masked), plus a heuristic cost estimate | `<file-or-dir>`, `--format text\|json` (`--json` alias), `--output` |
| `deployment_planner.py` | Strategy phases, environment matrix, health checks and rollback steps. Replicas, retention, endpoints and rollback thresholds are template defaults (heuristics); custom environments show `not set` instead of invented values | `--type`, `--environments`, `--strategy`, `--format text\|json`, `--output` |

The analyzer's savings percentages and cost figures are internal heuristics (step count x 1.5 min, or 50% of `timeout-minutes`; per-minute list prices from GitHub's published 2023 table). They rank work; they are not measurements.

Generated versions as of November 2026: Python 3.11-3.15 (default 3.14), Node 22, 24 and 26 LTS (default 24), Go `oldstable`/`stable` aliases, Rust `stable`/`beta`; GitHub actions `checkout@v7`, `setup-python@v7`, `setup-node@v7`, `setup-go@v7`, `cache@v6`, `upload-artifact@v7`, `download-artifact@v8`. Action versions were checked against each repository's latest GitHub release on 2026-12-03 (`gh api repos/actions/<name>/releases/latest`); runtime versions come from the vendors' support schedules. Re-check both before relying on them.

## Anti-Patterns

**Mistake:** Pinning actions to a tag such as `@v7` in production.
**Why it happens:** Tags read well and update automatically.
**Instead:** Tags can be moved to malicious commits. Pin to a full SHA with a comment naming the version, and let a bot bump it.

**Mistake:** Storing cloud credentials as repository secrets for deploys.
**Why it happens:** It is the quickest way to get a deploy working.
**Instead:** Use OIDC federation to the cloud provider with a role scoped to the environment.

**Mistake:** Running the full suite in CI when the team already runs it locally, and calling the duplicate "safety".
**Why it happens:** CI templates include a test job by default.
**Instead:** Decide where tests run. If locally, generate `--no-tests` and keep CI for lint, build, deploy and environment-only checks such as migration rehearsal.

## Files

- `scripts/workflow_generator.py`, `scripts/pipeline_analyzer.py`, `scripts/deployment_planner.py` — the tools above.
- `assets/ci-template.yml`, `assets/cd-template.yml` — reference workflows; `assets/sample_generated_ci.yml` (sound, exit 0), `assets/sample_flawed_workflow.yml` (flawed, exit 1, fake placeholder key), `assets/malformed_workflow.yml` (exit 2); `assets/contract.json` — declared runs.

## Reference Documentation

Load the reference that matches the task — keep this file lean and pull detail on demand:

- **[references/workflows-and-optimization.md](references/workflows-and-optimization.md)** — the CI / CD / optimization workflows with full YAML, deployment-strategy decision tree and canary schedule, GitHub Actions patterns, runner cost table, anti-patterns, and troubleshooting. Read when building or tuning a pipeline.
- **[references/github-actions-patterns.md](references/github-actions-patterns.md)** — deep GitHub Actions pattern library. Read when authoring advanced workflow YAML.
- **[references/deployment-strategies.md](references/deployment-strategies.md)** — deep deployment strategy guide (blue-green, canary, rolling). Read when planning a release rollout.
- **[references/agentic-workflows-guide.md](references/agentic-workflows-guide.md)** — agentic/automated workflow patterns. Read when wiring up AI-driven or autonomous pipeline steps.

## Scope & Limitations

**In Scope:**
- Generating GitHub Actions YAML with `workflow_generator.py` for CI, CD, release, security-scan and docs-check workflows in Python, Node, Go or Rust, with CD targets for Kubernetes, Docker Compose, AWS ECS or static hosting
- Analyzing existing workflow files with `pipeline_analyzer.py` for missing caching and timeouts, serial job chains, deprecated actions, possible leaked secrets and oversized runners, with severity ratings and cost estimates
- Deployment plans from `deployment_planner.py` for blue-green, canary or rolling releases, with health checks and rollback steps per environment
- Patterns for reusable workflows, OIDC authentication, secrets hierarchy and multi-environment promotion from the references

**Out of Scope:**
- CI systems other than GitHub Actions, such as GitLab CI, CircleCI and Buildkite (see `engineering/ci-cd-pipeline-builder/`)
- Provisioning infrastructure (see `engineering/terraform-patterns/` and `engineering/senior-devops/`)
- Versioning, changelogs and release coordination (see `engineering/release-orchestrator/`)
- Helm chart authoring and review (see `engineering/helm-chart-builder/`)
- Running deployments or watching live rollouts; the tools produce files and plans only

**Important Caveats:**
- Generated workflows are templates. Secrets, environment names, deploy commands and action versions need review before the workflow runs.
- The analyzer parses YAML with a minimal built-in parser and pattern checks. Complex anchors, expressions and reusable-workflow calls can be misread, and it does not run the workflow.
- Runner cost estimates are heuristics using a fixed per-minute table for GitHub-hosted runners (2023 list prices). Pricing changes, so treat the numbers as rough.
- Action versions and deprecations go stale quickly. Check pinned actions against their current releases.

## Integration Points

| Skill | Integration |
|-------|-------------|
| `release-orchestrator` | Release workflows align with versioning and changelog |
| `senior-devops` | Deployment strategies complement infra automation |
| `senior-secops` | Security scanning steps feed SecOps dashboards |
| `senior-qa` | CI quality gates map to QA acceptance criteria |
| `incident-commander` | Rollback procedures connect to incident playbooks |
