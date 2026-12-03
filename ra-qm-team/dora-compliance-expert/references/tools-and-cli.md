# DORA Tools — Usage & CLI Reference

Full command examples, feature lists, and flag-by-flag reference for the two Python scripts (`dora_readiness_checker.py`, `dora_incident_classifier.py`). Read this when running an assessment, classifying an incident, or scripting the tools into automation.

---

## DORA Readiness Checker

Assesses organizational readiness against all 5 DORA pillars with per-pillar scoring.

```bash
# Generate assessment template
python3 scripts/dora_readiness_checker.py --template > assessment.json

# Run full readiness assessment (positional input; --config is an equivalent alias)
python3 scripts/dora_readiness_checker.py assets/sound_assessment.json

# Assess specific pillars only, JSON output
python3 scripts/dora_readiness_checker.py assets/sound_assessment.json --pillars 1 3 4 --format json

# Write the report to a file
python3 scripts/dora_readiness_checker.py assets/sound_assessment.json --format json --output readiness_report.json
```

**Features:**
- Assessment against all 5 DORA pillars
- Per-pillar readiness scoring (0-100) and overall score
- Gap analysis with prioritized remediation recommendations

---

## DORA Incident Classifier

Classifies ICT incidents per DORA Art. 18 / RTS 2024/1772 criteria and determines reporting obligations. Criteria are enums, not yes/no.

```bash
# Classify from flags
python3 scripts/dora_incident_classifier.py --clients-affected 5000 --duration-hours 4 --data-loss integrity --services-critical critical --economic-impact 500000

# Classify from JSON input
python3 scripts/dora_incident_classifier.py assets/flawed_incident.json --format json

# Generate incident notification templates
python3 scripts/dora_incident_classifier.py assets/flawed_incident.json --generate-template --output notification.json
```

**Features:**
- Per-criterion evaluation against Art. 18 thresholds; major / not major / undetermined verdict
- Reporting deadline calculation (4h initial, 72h intermediate, final report one month after the intermediate report, approximated as 30 days in the output)
- Notification templates; entity LEI and contact fields are left null for the entity to fill

---

## Tool Reference

### dora_readiness_checker.py

Assesses organizational readiness against all 5 DORA pillars with per-pillar scoring and gap analysis.

| Flag | Required | Description |
|------|----------|-------------|
| `input` / `--config <file>` | Yes (unless `--template`) | Path to JSON assessment file (positional or flag) |
| `--template` | No | Generate blank assessment template to stdout |
| `--pillars <nums>` | No | Assess specific pillars only (e.g., `--pillars 1 3 4`) |
| `--format text\|json` | No | Output format (`--json` is an alias) |
| `--output <file>` | No | Export report to specified file path |

**Output:** Overall readiness score (0-100), per-pillar readiness scores, ICT risk management framework validation, incident management readiness, third-party risk assessment, resilience testing evaluation, and prioritized remediation recommendations.

### dora_incident_classifier.py

Classifies ICT incidents per DORA Article 18 criteria and determines reporting obligations.

| Flag | Required | Description |
|------|----------|-------------|
| `input` / `--config <file>` | No | Path to JSON incident file |
| `--template` | No | Generate blank incident input template to stdout |
| `--clients-affected <num>` | No | Number of clients/financial counterparts affected |
| `--duration-hours <num>` | No | Duration of the incident in hours |
| `--data-loss <none\|availability\|authenticity\|integrity\|confidentiality\|multiple>` | No | Type of data loss |
| `--services-critical <non_critical\|important\|critical\|multiple_critical>` | No | Criticality of affected services |
| `--economic-impact <num>` | No | Estimated economic impact in EUR |
| `--format text\|json` | No | Output format (`--json` is an alias) |
| `--generate-template` | No | Generate incident notification template for competent authority |
| `--output <file>` | No | Export report or template to specified file path |

**Output:** Per-criterion Article 18 evaluation, major incident determination, reporting deadlines (initial 4h, intermediate 72h, final one month after intermediate, approximated as 30 days), and notification template generation.
