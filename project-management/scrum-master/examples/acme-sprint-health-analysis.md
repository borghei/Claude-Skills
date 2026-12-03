# Example: Sprint Health Analysis on the Flawed Sample Data

> Every output block below is copied from a real run of the tools against `assets/flawed_sprint_data.json`, a deliberately flawed fixture (6 sprints, planned 30-32 points, completed 9-26). It is sample data, not a real team. Run the commands from the skill folder.

## Scenario

A Scrum Master suspects the team over-commits, scope changes mid-sprint and retro actions are not landing. She runs the three analysers, then the capacity calculator, and turns the findings into a sprint plan. All tools exit 1 here because the data has findings; that is the expected result for this fixture.

## Step 1: velocity and forecast

```bash
python3 scripts/velocity_analyzer.py assets/flawed_sprint_data.json
```

Excerpt (exit 1):

```
SPRINT VELOCITY ANALYSIS REPORT
Average Velocity: 17.8 points
Coefficient of Variation: 34.09%
Trend Direction: Strong Decline
FORECAST (next 6 sprints, seed 42)
  85%: 92 points
PASTE-READY COMMITMENT
- Next sprint commitment: 11 points (85% chance to deliver at least this many points).
FINDINGS
1. [velocity-declining] S1=26, S2=20, S3=14, S4=22, S5=9, S6=16; slope -2.1 points per sprint (-12% of average)
2. [velocity-volatile] ... CV 34% (sd 6.1 on mean 17.8)
3. [over-planning] average delivered/planned = 59% ...
FIX 3 issues
```

The planned figure (30-32 points) is far above the 85%-confidence commitment (11 points). The model is a heuristic normal fit on the last 6 velocities.

## Step 2: health scorecard

```bash
python3 scripts/sprint_health_scorer.py assets/flawed_sprint_data.json
```

Excerpt (exit 1):

```
Health Score: 39.6/100 (Poor) over 100% of the weight that had data
Commitment Reliability (weight 25%): 47/100
Scope Stability (weight 20%): 28/100  Average scope change: 42.1%
Blocker Resolution (weight 15%): 32/100  Average resolution: 9.6 days
Ceremony Engagement (weight 15%): 45/100
Story Completion Distribution (weight 15%): 42/100
Velocity Predictability (weight 10%): 46/100
NEXT ACTIONS (top 3)
1. Freeze the sprint backlog after planning: new work goes to the next sprint unless the PO swaps out an equal number of points.
2. Escalate any blocker open more than 2 working days at the next stand-up and name an owner for each.
3. Cap work in progress at the team size minus one and finish started stories before pulling new ones.
```

Scale and weights are heuristics, not a benchmark. With under 50% of the weight scoreable the tool prints "not scored" instead of a number.

## Step 3: retrospectives

```bash
python3 scripts/retrospective_analyzer.py assets/flawed_sprint_data.json
```

Excerpt (exit 1):

```
Total: 15; from earlier retros: 14
Completion rate: 0% (0 done, 0 cancelled excluded)
Overdue: 12
1. [action-items-not-landing] 0 of 14 action items from retros before sprint 6 are done (0%) ...
8. [recurring-problem] theme 'process' in to_improve in 6 of 6 retros (100%) ...
   Fix: Spend the next retro on one 5-whys for 'process' using those lines, and attach one owned experiment instead of a new generic action.
```

## Step 4: capacity for the next sprint

The capacity calculator reads a roster, not sprint history:

```bash
python3 scripts/sprint_capacity_calculator.py assets/flawed_team_data.json
```

Excerpt (exit 1):

```
Gross 102.0h, ceremonies 24.8h, net 84.8h
- Sprint capacity: 14 points (68 focus-adjusted hours).
1. [commitment-over-capacity] proposed commitment 40 points vs realistic estimate 13.6 points ...
```

## Step 5: what to commit

| Source | Signal | Action |
|--------|--------|--------|
| Velocity | 85% commitment is 11 points; planned was 30-32 | Plan to the forecast, not the wish |
| Health | Scope Stability 28/100, Blocker Resolution 32/100 | Freeze the backlog after planning; name an owner per blocker |
| Retros | 0 of 14 earlier actions done | Open the next retro by closing or dropping them; write at most 3 new actions |
| Capacity | 14 points for the flawed roster | Use the lower of velocity and capacity figures |

Re-run the three analysers after two sprints and compare the scores and findings.

## Related

- Retro formats: `references/retro-formats.md`.
- Forecasting detail: `references/velocity-forecasting-guide.md`.
