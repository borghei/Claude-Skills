# Memory

## Use pnpm, not npm
**Recurrence**: 4
**Confidence**: high
**Root cause**: the lockfile is pnpm-lock.yaml and npm install rewrites it

## Show the migration diff before applying
**Recurrence**: 2
**Confidence**: medium
**Correct approach**: print the schema diff and wait for a yes

## Rename the exporter module
**Recurrence**: 1
**Confidence**: low

## Pin the node version in CI
**Confidence**: medium
