# Deployment notes

We deploy from main after the migration rehearsal passes.
The compaction job runs nightly and rotates the audit log.

## Rollback

Rollback means redeploying the previous tag. Never edit the database by hand.
