# Memory

## Staging deploys run from the release branch
**Recurrence**: 1
**Confidence**: medium
**Root cause**: the staging workflow only triggers on release/* tags

## Prefer snapshot tests for the CSV exporter
**Recurrence**: 1
**Confidence**: high
**Correct approach**: assert on a stored snapshot of the exported file instead of single cells
