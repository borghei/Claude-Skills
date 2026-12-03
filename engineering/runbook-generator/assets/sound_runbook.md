# Deployment Runbook: orders-api

**Stack**: fastapi + postgresql + kubernetes (CI: github-actions)
**Owner**: Payments Platform
**Last verified**: 2026-11-20
**Estimated total time**: 20-30 minutes
**Dashboard**: https://grafana.example.com/d/orders-api

---

## Dependencies

- redis
- stripe-api
- sendgrid

## Staleness Check

If any file below changed after Last verified, re-check the steps that use it.

| Config file | Last modified |
|-------------|---------------|
| `k8s/deployment.yaml` | `git log -1 --format=%ci -- k8s/deployment.yaml` |
| `.github/workflows/deploy.yml` | `git log -1 --format=%ci -- .github/workflows/deploy.yml` |
| `alembic.ini` | `git log -1 --format=%ci -- alembic.ini` |

## Pre-Deployment Checklist

- [ ] Change merged to main and CI green
- [ ] Migrations dry-run in staging
- [ ] Previous release id noted for rollback
- [ ] On-call engineer aware of the deploy window

## Step 1: Confirm CI status (2 min)

```bash
gh run list --branch main --limit 3
```

VERIFY: The latest main run is green. If not, stop.

## Step 2: Apply migrations in staging (5 min)

```bash
DATABASE_URL="$STAGING_DB_URL" alembic upgrade head
```

VERIFY: Command exits 0 and staging still serves traffic.

## Step 3: Apply migrations in production (5 min)

```bash
DATABASE_URL="$PROD_DB_URL" alembic upgrade head
```

VERIFY: Command exits 0. If it fails, stop and use Rollback; do not retry blindly.

## Step 4: Deploy (5 min)

```bash
kubectl apply -f k8s/deployment.yaml
kubectl rollout status deployment/$APP_NAME --timeout=5m
```

VERIFY: The new version is live on every instance.

## Step 5: Smoke test (5 min)

```bash
curl -fsS https://orders.example.com/health
curl -fsS https://orders.example.com/api/v1/orders?limit=1
```

VERIFY: Every endpoint returns 2xx; error rate stays under 1% for 10 minutes.

## Rollback

```bash
kubectl rollout undo deployment/$APP_NAME
kubectl rollout status deployment/$APP_NAME
```

VERIFY: The previous version serves traffic; re-run Step 5. Schema changes need their own down migration.

## Escalation

| Level | Who | When | Contact |
|-------|-----|------|---------|
| L1 | Payments on-call | First responder | PagerDuty: payments-primary |
| L2 | Payments lead | No mitigation in 15 min | #payments-oncall |
| L3 | Head of Platform | Production down > 30 min | phone tree in the on-call wiki |

