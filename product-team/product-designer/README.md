# Product Designer

Journey maps, SUS and task scoring, heuristic critique and wireframe flow critique. See SKILL.md.

```bash
python3 scripts/flow_critique.py assets/sample_flow_flawed.json
python3 scripts/design_critique.py --answers assets/sample_critique_answers_flawed.json
python3 scripts/journey_mapper.py --stages assets/sample_journey.json
python3 scripts/usability_scorer.py --sus-responses assets/sample_sus.csv --task-data assets/sample_tasks.csv
```
