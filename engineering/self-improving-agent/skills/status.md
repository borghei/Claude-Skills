# Sub-Skill: Status

**Parent:** self-improving-agent
**Trigger:** "memory status", "learning progress", "how am I improving", "show improvement metrics"

## Purpose

Display the current state of the self-improvement system: memory size, rule counts, learning velocity, and improvement trends. Provides a dashboard view of agent learning progress.

## Workflow

### Step 1: Gather Metrics

Collect data from all improvement system components:

**Memory metrics:**
- Total entries in MEMORY.md
- Entries per topic file
- Line counts vs limits
- Oldest and newest entries

**Rule metrics:**
- Total promoted rules
- Rules by category
- Rules by age (fresh / aging / stale)
- Rules with/without "why" annotations

**Learning velocity:**
- Entries added in last 7 days
- Entries promoted in last 30 days
- Entries pruned in last 30 days
- Net growth rate

### Step 2: Run the scripts that produce the numbers

No composite "improvement score" is computed: a weighted blend of these inputs cannot be checked against anything. Report the measured values instead.

```bash
python3 scripts/memory_health_checker.py --memory ./MEMORY.md   # entries, lines vs limit, findings
python3 scripts/feedback_analyzer.py trends --input feedback.jsonl                         # first-attempt success over time
python3 scripts/rule_manager.py --db rules_kb.json list --status promoted                  # promoted rules
```

### Step 3: Display Dashboard

Fill every line from a script run; write "not measured" where no input was supplied.

```
Self-Improvement Status
========================
Memory:    47 entries (187/200 lines)         <- memory_health_checker.py
Rules:     12 promoted                        <- rule_manager.py list
Trend:     DEGRADING: first-attempt success -8.6%   <- feedback_analyzer.py trends
Next:      1. fix the broken pointer on line 5  2. promote "Use pnpm"  3. re-run trends after 5 sessions
```

## Inputs

| Input | Required | Description |
|-------|----------|-------------|
| Memory path | Yes | Path to MEMORY.md (no default; the tools exit 2 if it is missing) |
| Feedback log | No | Path to feedback data for trend analysis |

## Outputs

- Dashboard with current metrics
- Trend direction (improving / stable / degrading)
- Recommended next actions
